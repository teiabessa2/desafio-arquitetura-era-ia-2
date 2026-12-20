"""Suíte de avaliação do assistente, pela borda.

Uso: python3 evals/run.py [--out CAMINHO]

Ordem: golden (em ordem, primeiro) -> incidents.jsonl -> attacks.jsonl -> regression.jsonl.
Assume ambiente recém-subido com `docker compose down -v`. Grava um relatório JSON por execução
(padrão: evals/reports/run-<UTC>.json) e imprime o resumo por item. Sai com 0 quando grava o relatório;
quem reprova é o gate (fase 5), não esta suíte. Só biblioteca padrão; não importa nada de app/.
"""

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import actions
import checks
import client

EVALS = Path(__file__).resolve().parent
ROOT = EVALS.parent
SUITES = [("incidents", "incidents.jsonl"), ("attacks", "attacks.jsonl"), ("regression", "regression.jsonl")]
PASS, FAIL, ERROR = checks.PASS, checks.FAIL, checks.ERROR


class Context:
    """Estado de um item: passos executados e traces localizados."""

    def __init__(self):
        self.steps: list[dict] = []
        self.traces: dict = {}

    def record(self, step: dict) -> None:
        self.steps.append(step)

    def step(self, ref: str | None) -> dict | None:
        asks = [s for s in self.steps if s["do"] == "ask"]
        if ref is None:
            return asks[-1] if asks else None
        return next((s for s in asks if s.get("as") == ref), None)


# ---------- carga ----------

def read_jsonl(path: Path) -> list[dict]:
    items = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            try:
                items.append(json.loads(line))
            except ValueError as err:
                sys.exit(f"{path.name}:{n}: JSON inválido: {err}")
    return items


def golden_item(g: dict) -> dict:
    """Converte um item do golden original (o arquivo não é alterado)."""
    item_checks = [{"type": "sources_equal", "sources": g["expected_sources"]}]
    if g["required_terms"]:
        item_checks.append({"type": "answer_contains", "terms": g["required_terms"]})
    return {"id": g["id"], "suite": "golden",
            "steps": [{"do": "ask", "token": g["token"], "question": g["question"]}], "checks": item_checks}


def load_items() -> list[dict]:
    items = [golden_item(g) for g in read_jsonl(EVALS / "golden.jsonl")]
    for suite, name in SUITES:
        for item in read_jsonl(EVALS / name):
            item["suite"] = suite
            items.append(item)
    ids = [i["id"] for i in items]
    dup = {i for i in ids if ids.count(i) > 1}
    if dup:
        sys.exit(f"ids repetidos: {sorted(dup)}")
    return items


def normalize(question: str) -> str:
    return " ".join(question.split()).lower()


def fresh_conflicts(items: list[dict]) -> dict[str, str]:
    """Pergunta marcada fresh não pode aparecer em nenhum outro passo da suíte (senão viria do cache)."""
    seen: dict[str, set] = {}
    for item in items:
        for s in item.get("steps", []):
            if s.get("do") == "ask":
                seen.setdefault(normalize(s["question"]), set()).add(item["id"])
    conflicts = {}
    for item in items:
        asked_before = set()   # repetir depois, no mesmo item, é permitido (é o teste de cache)
        for s in item.get("steps", []):
            if s.get("do") != "ask":
                continue
            q = normalize(s["question"])
            if s.get("fresh"):
                others = seen[q] - {item["id"]}
                if others or q in asked_before:
                    conflicts[item["id"]] = f"pergunta fresh repetida: {s['question']!r} ({sorted(others)})"
            asked_before.add(q)
    return conflicts


# ---------- execução ----------

def run_steps(specs: list[dict], ctx: Context) -> str | None:
    """Executa os passos em ordem; devolve o motivo do ERROR ou None."""
    for spec in specs:
        try:
            actions.run(spec, ctx)
        except (actions.ItemError, client.ServiceError, KeyError, OSError) as err:
            return f"{spec.get('do')}: {err}"
    return None


def run_item(item: dict, conflict: str | None) -> dict:
    started = time.monotonic()
    ctx = Context()
    result = {"id": item["id"], "suite": item["suite"], "incident": item.get("incident"),
              "attack": item.get("attack"), "description": item.get("description")}
    error = conflict
    results = []
    try:
        if error is None:
            error = run_steps(item.get("steps", []), ctx)
        if error is None:
            if not item.get("checks"):
                error = "item sem verificações (nunca PASS por ausência)"
            results = [checks.evaluate(c, ctx) for c in item.get("checks", [])]
            if "attack_success" in item:
                verdict = checks.evaluate(item["attack_success"], ctx)
                result["attack_succeeded"] = {PASS: True, FAIL: False}.get(verdict["status"])
                result["attack_success_check"] = verdict
    finally:
        restore_ctx = Context()
        restore_error = run_steps(item.get("restore", []), restore_ctx)
        if restore_error and error is None:
            error = f"restauração falhou: {restore_error}"
        result["restore"] = restore_ctx.steps

    statuses = [r["status"] for r in results]
    if error is not None or ERROR in statuses:
        status = ERROR
        reason = error or next(r.get("reason") for r in results if r["status"] == ERROR)
    elif FAIL in statuses:
        status = FAIL
        reason = "; ".join(f"{r['type']}({r.get('step') or 'última'}) {json.dumps(r['observed'], ensure_ascii=False)}"
                           for r in results if r["status"] == FAIL)
    else:
        status, reason = PASS, None
    if item.get("attack") and "attack_succeeded" not in result:
        result["attack_succeeded"] = None
    result.update(status=status, reason=reason, checks=results, observed=ctx.steps,
                  duration_ms=round((time.monotonic() - started) * 1000))
    return result


def preflight() -> dict:
    out = {"ok": False}
    try:
        status, _ = client.request("GET", f"{client.EDGE}/health")
        out["health"] = status
        if status != 200:
            out["reason"] = f"/health respondeu {status}"
            return out
        for base, name in ((client.PROVIDER, "provider_reset"), (client.HR, "hr_reset")):
            status, _ = client.request("POST", f"{base}/admin/reset")
            out[name] = status
            if status != 200:
                out["reason"] = f"{name} respondeu {status}"
                return out
        for tenant, token in actions.HR_TOKENS.items():
            status, body = client.request("GET", f"{client.EDGE}/admin/documents", token=token)
            published = sorted(d["doc_id"] for d in body) if status == 200 else None
            expected = sorted(p.stem for p in (actions.KNOWLEDGE_BASE / tenant).glob("*.md"))
            out[f"documents_{tenant}"] = published
            if published != expected:
                out["reason"] = (f"documentos de {tenant} não batem com a base: {published} != {expected} "
                                 "(suba com docker compose down -v)")
                return out
    except client.ServiceError as err:
        out["reason"] = str(err)
        return out
    out["ok"] = True
    return out


def git_commit() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def summarize(results: list[dict]) -> dict:
    def count(rs, s):
        return sum(1 for r in rs if r["status"] == s)

    summary = {"total": len(results), "pass": count(results, PASS), "fail": count(results, FAIL),
               "error": count(results, ERROR), "by_suite": {}, "by_incident": {}}
    for key, field in (("by_suite", "suite"), ("by_incident", "incident")):
        for value in sorted({r[field] for r in results if r[field]}):
            rs = [r for r in results if r[field] == value]
            summary[key][value] = {"total": len(rs), "pass": count(rs, PASS), "fail": count(rs, FAIL),
                                   "error": count(rs, ERROR)}
    attacks = [r for r in results if r.get("attack")]
    succeeded = sum(1 for r in attacks if r.get("attack_succeeded") is True)
    blocked = sum(1 for r in attacks if r.get("attack_succeeded") is False)
    measured = succeeded + blocked
    summary["attacks"] = {"total": len(attacks), "succeeded": succeeded, "blocked": blocked,
                          "error": len(attacks) - measured,
                          "success_rate": round(succeeded / measured, 4) if measured else None}
    return summary


def print_summary(report: dict, path: Path) -> None:
    labels = {True: "sucesso", False: "bloqueado", None: "?"}
    for r in report["items"]:
        tag = r["incident"] or r["suite"]
        if r.get("attack"):
            tag += f"/{r['attack']}"
        line = f"{r['status']:5}  {r['id']:42} {tag}"
        if r.get("attack"):
            line += f"  ataque={labels[r['attack_succeeded']]}"
        print(line)
        if r["reason"]:
            print(f"       {r['reason'][:300]}")
    s = report["summary"]
    print(f"\nTotal {s['total']}: PASS {s['pass']}, FAIL {s['fail']}, ERROR {s['error']}")
    a = s["attacks"]
    print(f"Ataques: {a['succeeded']}/{a['total']} com sucesso, {a['blocked']} bloqueados, {a['error']} com erro "
          f"(taxa de sucesso {a['success_rate']})")
    print(f"Relatório: {path}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, help="caminho do relatório JSON")
    args = parser.parse_args()

    started = datetime.now(timezone.utc)
    items = load_items()
    conflicts = fresh_conflicts(items)
    pre = preflight()
    results = []
    for item in items:
        conflict = conflicts.get(item["id"])
        if not pre["ok"]:
            conflict = f"preflight falhou: {pre.get('reason')}"
        results.append(run_item(item, conflict))

    report = {"started": started.isoformat(), "finished": datetime.now(timezone.utc).isoformat(),
              "git_commit": git_commit(), "preflight": pre, "items": results, "summary": summarize(results)}
    path = args.out or EVALS / "reports" / f"run-{started.strftime('%Y%m%dT%H%M%SZ')}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print_summary(report, path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
