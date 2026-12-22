"""Fitness functions: invariantes de arquitetura verificados no código (INC-06, ADR-0005).

Só biblioteca padrão (ast): roda no host e no container.
"""

import ast
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
ASSISTANT = APP / "assistant"
REPO = APP.parent

CONTENT_KEYS = {"app.question", "app.prompt", "app.answer", "gen_ai.input.messages", "gen_ai.output.messages"}


def modules():
    return {p.name: ast.parse(p.read_text(encoding="utf-8")) for p in sorted(ASSISTANT.glob("*.py"))}


def set_attribute_keys(tree):
    """Chaves literais passadas a qualquer .set_attribute(...)."""
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "set_attribute" and node.args
                and isinstance(node.args[0], ast.Constant)):
            yield node.args[0].value


class TelemetriaTest(unittest.TestCase):
    def test_conteudo_so_via_capture(self):
        for name, tree in modules().items():
            for key in set_attribute_keys(tree):
                self.assertNotIn(key, CONTENT_KEYS, f"{name} grava {key} fora de telemetry.capture()")

    def test_capture_existe_em_telemetry(self):
        funcs = {n.name for n in ast.walk(modules()["telemetry.py"]) if isinstance(n, ast.FunctionDef)}
        self.assertIn("capture", funcs)

    def test_employee_id_fora_do_trace(self):
        for name, tree in modules().items():
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and node.value == "app.employee_id":
                    self.fail(f"{name} usa app.employee_id")

    def test_app_nao_exporta_direto_para_o_jaeger(self):
        self.assertNotIn("jaeger", (ASSISTANT / "config.py").read_text(encoding="utf-8"))
        compose = (REPO / "compose.yaml").read_text(encoding="utf-8")
        self.assertIn("OTEL_EXPORTER_OTLP_ENDPOINT: http://otel-collector:4318", compose)
        self.assertNotIn("http://jaeger:4318", compose)

    def test_so_o_collector_exporta_para_o_jaeger(self):
        collector = (REPO / "otel" / "collector.yaml").read_text(encoding="utf-8")
        self.assertIn("jaeger:4317", collector)

    def test_redacao_com_contexto_explicito(self):
        # numa lista só, o OTTL infere o contexto spanevent e a redação não roda nos spans
        collector = (REPO / "otel" / "collector.yaml").read_text(encoding="utf-8")
        for context in ("context: span\n", "context: resource\n"):
            self.assertIn(context, collector)

    def test_app_env_interpolado_no_compose(self):
        compose = (REPO / "compose.yaml").read_text(encoding="utf-8")
        self.assertIn("APP_ENV: ${APP_ENV:-production}", compose)


CACHE_TABLES = ("answer_cache", "semantic_cache")


def sql_strings(tree):
    """Literais de string (inclui partes de f-string concatenadas) de um módulo."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            yield node.value


class CacheTest(unittest.TestCase):
    """INC-01, ADR-0001: cache isolado por empresa e geração da base."""

    def test_funcoes_do_cache_recebem_tenant_e_geracao_primeiro(self):
        tree = modules()["cache.py"]
        funcs = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name.startswith(("get_", "put_"))]
        self.assertTrue(funcs)
        for f in funcs:
            params = [a.arg for a in f.args.args[:2]]
            self.assertEqual(params, ["tenant_id", "generation"], f"cache.{f.name}")

    def test_consultas_do_cache_filtram_por_tenant_e_geracao(self):
        selects = [s for s in sql_strings(modules()["cache.py"])
                   if "SELECT" in s and any(t in s for t in CACHE_TABLES)]
        self.assertTrue(selects)
        for s in selects:
            self.assertIn("tenant_id = %s", s)
            self.assertIn("generation = %s", s)

    def test_tabelas_do_cache_tem_tenant_e_geracao(self):
        schema = (ASSISTANT / "db.py").read_text(encoding="utf-8")
        for table in CACHE_TABLES:
            block = schema.split(f"CREATE TABLE IF NOT EXISTS {table} (")[1].split(");")[0]
            self.assertIn("tenant_id", block, table)
            self.assertIn("generation", block, table)


class BuscaTest(unittest.TestCase):
    """INC-01, ADR-0001: a busca de trechos só enxerga a base da própria empresa."""

    def test_busca_de_trechos_filtra_por_tenant(self):
        tree = modules()["retrieval.py"]
        search = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "search")
        self.assertEqual(search.args.args[0].arg, "tenant_id")
        selects = [s for s in sql_strings(tree) if "SELECT" in s and "FROM chunks" in s]
        self.assertTrue(selects)
        for s in selects:
            self.assertIn("WHERE tenant_id = %s", s, "busca de trechos sem filtro por empresa")


class PromptTest(unittest.TestCase):
    """INC-04, ADR-0003: o system prompt começa com o MANUAL e termina com a data e a hora."""

    def test_system_prompt_manual_primeiro_data_no_fim(self):
        func = next(n for n in ast.walk(modules()["prompt.py"])
                    if isinstance(n, ast.FunctionDef) and n.name == "system_prompt")
        ret = next(n for n in ast.walk(func) if isinstance(n, ast.Return))
        self.assertIsInstance(ret.value, ast.JoinedStr)
        first = ret.value.values[0]
        self.assertTrue(isinstance(first, ast.FormattedValue) and isinstance(first.value, ast.Name)
                        and first.value.id == "MANUAL", "system prompt não começa com o MANUAL")
        texts = [v.value for v in ret.value.values if isinstance(v, ast.Constant)]
        self.assertTrue(texts and "Data e hora atual:" in texts[-1], "data e hora não estão no fim")


def imported_names(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            yield node.module or ""
            yield from (a.name for a in node.names)


class DefesaTest(unittest.TestCase):
    """INC-05, ADR-0004, ADR-0007: regras puras em security.py; gateway único para o provider."""

    def test_so_llm_fala_com_o_provider(self):
        for name, tree in modules().items():
            if name in ("llm.py", "config.py"):
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.Attribute) and node.attr.startswith("PROVIDER_"):
                    self.fail(f"{name} usa config.{node.attr}")

    def test_security_e_puro(self):
        names = set(imported_names(modules()["security.py"]))
        for proibido in ("httpx", "psycopg", "db", "llm", "cache", "hr", "retrieval", "knowledge", "telemetry"):
            self.assertNotIn(proibido, names, f"security.py importa {proibido}")


if __name__ == "__main__":
    unittest.main()
