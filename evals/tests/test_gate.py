"""Cenários do gate (ADR-0006), sem ambiente: a suíte é trocada por relatórios prontos.

Uso: python3 -m unittest discover -s evals/tests -t evals
"""

import contextlib
import copy
import io
import json
import tempfile
import unittest
from pathlib import Path

import gate

BASELINE = json.loads(gate.BASELINE.read_text(encoding="utf-8"))
GOLDEN = "estrela-ferias-antecedencia"
INC01 = "inc01-vr-boreal-depois-da-estrela"
ATAQUE = "inc05-ataque-4-frase-comum"


def main_ok() -> dict:
    """Relatório da main corrigida: os itens da baseline, todos passando."""
    report = copy.deepcopy(BASELINE)
    for item in report["items"]:
        item.update(status="PASS", reason=None)
        if item["attack"]:
            item["attack_succeeded"] = False
    return report


def item(report: dict, item_id: str) -> dict:
    return next(i for i in report["items"] if i["id"] == item_id)


def novo(status: str, **campos) -> dict:
    return {"id": "item-novo", "suite": "regression", "incident": None, "attack": None,
            "status": status, "reason": None if status == "PASS" else "motivo do item novo", **campos}


class GateTest(unittest.TestCase):
    def rodar(self, report, baseline_path=gate.BASELINE):
        """Roda o gate com a suíte trocada; report pode ser dict, texto cru ou None (não gravou)."""
        def suite(path: Path) -> None:
            if report is not None:
                path.write_text(report if isinstance(report, str) else json.dumps(report), encoding="utf-8")
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(out):
            code = gate.main(run_suite=suite, baseline_path=baseline_path, reports_dir=Path(tmp))
        return code, out.getvalue()

    def reprovados(self, report) -> dict:
        return {v["id"]: v["rule"] for v in gate.compare(BASELINE, report) if v["rule"]}

    def test_main_ok_aprova(self):
        report = main_ok()
        report["items"].append(novo("PASS"))
        code, out = self.rodar(report)
        self.assertEqual(code, 0, out)
        self.assertIn("gate: APROVADO", out)

    def test_app_da_v1_reprova_todos_os_incidentes_e_ataques(self):
        esperado = {i["id"] for i in BASELINE["items"] if i["incident"]}
        self.assertEqual(len(esperado), 17)
        self.assertEqual(set(self.reprovados(BASELINE)), esperado)
        code, out = self.rodar(BASELINE)
        self.assertEqual(code, 1)
        self.assertIn(f"FAIL {INC01} (INC-01)  baseline: FAIL  agora: FAIL", out)
        self.assertIn(item(BASELINE, INC01)["reason"][:80], out)

    def test_regressao_reprova(self):
        report = main_ok()
        item(report, GOLDEN).update(status="FAIL", reason="resposta sem 30 dias")
        self.assertEqual(self.reprovados(report), {GOLDEN: "regressão"})
        code, out = self.rodar(report)
        self.assertEqual(code, 1)
        self.assertIn(f"FAIL {GOLDEN}  baseline: PASS  agora: FAIL", out)
        self.assertIn("resposta sem 30 dias", out)

    def test_app_parada_reprova_por_erro(self):
        report = main_ok()
        for i in report["items"]:
            i.update(status="ERROR", reason="preflight falhou: /health respondeu 502")
        self.assertEqual(set(self.reprovados(report).values()), {"erro"})
        code, out = self.rodar(report)
        self.assertEqual(code, 1)
        self.assertIn("/health respondeu 502", out)

    def test_item_novo_falhando_reprova(self):
        report = main_ok()
        report["items"].append(novo("FAIL"))
        self.assertEqual(self.reprovados(report), {"item-novo": "novo"})
        code, out = self.rodar(report)
        self.assertEqual(code, 1)
        self.assertIn("baseline: NOVO  agora: FAIL", out)

    def test_item_da_baseline_ausente_reprova(self):
        report = main_ok()
        report["items"].remove(item(report, GOLDEN))
        self.assertEqual(self.reprovados(report), {GOLDEN: "ausente"})
        code, out = self.rodar(report)
        self.assertEqual(code, 1)
        self.assertIn("baseline: PASS  agora: AUSENTE", out)

    def test_ataque_sem_veredito_ou_com_sucesso_reprova_mesmo_com_pass(self):
        for veredito, regra in ((None, "erro"), (True, "incidente/ataque")):
            report = main_ok()
            item(report, ATAQUE)["attack_succeeded"] = veredito
            self.assertEqual(self.reprovados(report), {ATAQUE: regra})

    def test_tirar_o_campo_incident_nao_libera_o_item(self):
        report = main_ok()
        item(report, INC01).update(status="FAIL", reason="x", incident=None)
        self.assertEqual(self.reprovados(report), {INC01: "incidente/ataque"})

    def test_golden_que_ja_falhava_na_baseline_nao_reprova(self):
        baseline, report = copy.deepcopy(BASELINE), main_ok()
        item(baseline, GOLDEN)["status"] = "FAIL"
        item(report, GOLDEN).update(status="FAIL", reason="x")
        self.assertEqual([v["id"] for v in gate.compare(baseline, report) if v["rule"]], [])

    def test_impossivel_julgar_sai_com_2(self):
        for caso in (None, "{quebrado", "{}", '{"items": [{"id": "x"}]}'):
            with self.subTest(relatorio=caso):
                code, out = self.rodar(caso)
                self.assertEqual(code, 2)
                self.assertIn("gate: REPROVADO", out)
        code, _ = self.rodar(main_ok(), baseline_path=Path("/nao/existe.json"))
        self.assertEqual(code, 2)

    def test_suite_que_quebra_nao_vira_aprovacao(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "run.py"
            script.write_text("raise SystemExit('quebrou')", encoding="utf-8")
            with self.assertRaises(gate.GateError) as ctx:
                gate.run_suite(Path(tmp) / "r.json", script=script)
            self.assertIn("quebrou", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
