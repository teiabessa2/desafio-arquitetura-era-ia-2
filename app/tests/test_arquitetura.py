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


if __name__ == "__main__":
    unittest.main()
