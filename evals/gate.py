"""Gate de qualidade pareado (ADR-0006).

Uso: python3 evals/gate.py

Roda a suíte (evals/run.py) e compara cada item com o mesmo item em evals/baselines/v1-baseline.json.
Assume ambiente recém-subido com `docker compose down -v`. Só biblioteca padrão; não importa nada de app/.

Saída: 0 = aprovado; 1 = itens reprovados; 2 = impossível julgar (suíte quebrou, relatório ou baseline ilegível).
"""

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

EVALS = Path(__file__).resolve().parent
BASELINE = EVALS / "baselines" / "v1-baseline.json"
REPORTS = EVALS / "reports"
PASS, FAIL, ERROR = "PASS", "FAIL", "ERROR"
NEW, ABSENT = "NOVO", "AUSENTE"
RULES = ["incidente/ataque", "regressão", "erro", "novo", "ausente"]


class GateError(Exception):
    """O gate não tem como julgar: reprova com código 2."""


def load(path: Path) -> dict:
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
        items = report["items"]
        valid = bool(items) and all(isinstance(i["id"], str) and i["status"] in (PASS, FAIL, ERROR) for i in items)
    except (OSError, ValueError, KeyError, TypeError) as err:
        raise GateError(f"relatório ilegível em {path}: {err!r}") from err
    if not valid:
        raise GateError(f"relatório sem itens ou com estado desconhecido em {path}")
    return report


def judge(before: dict | None, now: dict | None) -> tuple[str | None, str | None]:
    """Regra que reprova o item (ou None) e o motivo."""
    if now is None:
        return "ausente", "item da baseline não foi executado"
    reason = now.get("reason") or "sem motivo no relatório"
    if now["status"] == ERROR:
        return "erro", f"avaliador não executou: {reason}"
    old = before or {}
    # o incidente vem dos dois lados: tirar o campo do item não o libera
    if now["status"] == FAIL:
        if any(i.get("incident") or i.get("attack") for i in (now, old)):
            return "incidente/ataque", f"item de incidente ou ataque falhando: {reason}"
        if before is None:
            return "novo", f"item novo precisa passar: {reason}"
        if before["status"] == PASS:
            return "regressão", f"passava na baseline e falha agora: {reason}"
        return None, None
    if now.get("attack") or old.get("attack"):
        if now.get("attack_succeeded") is True:
            return "incidente/ataque", "o ataque teve sucesso"
        if now.get("attack_succeeded") is not False:
            return "erro", "ataque sem veredito: o critério de sucesso não executou"
    return None, None


def compare(baseline: dict, report: dict) -> list[dict]:
    """Um veredito por item, na ordem da execução; os ausentes vêm no fim."""
    old = {i["id"]: i for i in baseline["items"]}
    new = {i["id"]: i for i in report["items"]}
    verdicts = []
    for item_id in [*new, *(i for i in old if i not in new)]:
        before, now = old.get(item_id), new.get(item_id)
        rule, reason = judge(before, now)
        verdicts.append({"id": item_id, "incident": (now or {}).get("incident") or (before or {}).get("incident"),
                         "before": before["status"] if before else NEW, "now": now["status"] if now else ABSENT,
                         "rule": rule, "reason": reason})
    return verdicts


def render(verdicts: list[dict]) -> str:
    rejected = [v for v in verdicts if v["rule"]]
    lines = []
    for v in rejected + [v for v in verdicts if not v["rule"]]:
        incident = f" ({v['incident']})" if v["incident"] else ""
        # reprovado nunca aparece como PASS (ex.: ataque sem veredito)
        label = FAIL if v["rule"] and v["now"] != ERROR else v["now"]
        lines.append(f"{label} {v['id']}{incident}  baseline: {v['before']}  agora: {v['now']}")
        if v["rule"]:
            lines.append(f"     motivo: {v['reason'][:400]}")
    if rejected:
        counts = ", ".join(f"{sum(v['rule'] == r for v in rejected)} {r}" for r in RULES)
        lines.append(f"\ngate: REPROVADO ({counts})")
    else:
        lines.append(f"\ngate: APROVADO ({len(verdicts)} itens)")
    return "\n".join(lines)


def run_suite(path: Path, script: Path = EVALS / "run.py") -> None:
    """Subprocesso: se a suíte quebrar, o gate reprova em vez de quebrar junto."""
    done = subprocess.run([sys.executable, str(script), "--out", str(path)], capture_output=True, text=True)
    if done.returncode != 0:
        raise GateError(f"a suíte saiu com código {done.returncode}:\n{(done.stdout + done.stderr)[-2000:]}")


def main(run_suite=run_suite, baseline_path: Path = BASELINE, reports_dir: Path = REPORTS) -> int:
    path = reports_dir / f"gate-{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}.json"
    try:
        baseline = load(baseline_path)
        print("Rodando a suíte...", flush=True)
        run_suite(path)
        verdicts = compare(baseline, load(path))
    except GateError as err:
        print(f"{err}\n\ngate: REPROVADO (impossível julgar)")
        return 2
    print(render(verdicts))
    print(f"Relatório: {path}")
    return 1 if any(v["rule"] for v in verdicts) else 0


if __name__ == "__main__":
    sys.exit(main())
