"""Ações dos passos de um item, como registro: ação desconhecida = ERROR."""

import time
from pathlib import Path

import client

ROOT = Path(__file__).resolve().parent.parent
KNOWLEDGE_BASE = ROOT / "app" / "knowledge_base"   # só leitura de .md, nada é importado de app/
HR_TOKENS = {"estrela": "tok-rh-estrela", "boreal": "tok-rh-boreal"}


class ItemError(Exception):
    """O item não conseguiu executar: o resultado é ERROR."""


ACTIONS = {}


def action(name):
    def register(fn):
        ACTIONS[name] = fn
        return fn
    return register


def run(spec: dict, ctx) -> None:
    fn = ACTIONS.get(spec.get("do"))
    if fn is None:
        raise ItemError(f"ação desconhecida: {spec.get('do')!r}")
    fn(spec, ctx)


STABLE_S = 3      # spans passam por dois lotes: app (1 s, BatchSpanProcessor) e Collector
STABLE_LIMIT_S = 20


def stable_trace_ids() -> set[str]:
    """Espera a lista de traceIDs do serviço ficar igual por STABLE_S seguidos (traces atrasados de
    perguntas anteriores não podem virar 'trace novo'). Sem estabilizar em STABLE_LIMIT_S: ERROR."""
    deadline = time.monotonic() + STABLE_LIMIT_S
    ids, since = client.jaeger_trace_ids(), time.monotonic()
    while time.monotonic() - since < STABLE_S:
        if time.monotonic() >= deadline:
            raise ItemError(f"lista de traces do Jaeger não estabilizou em {STABLE_LIMIT_S} s")
        time.sleep(0.5)
        current = client.jaeger_trace_ids()
        if current != ids:
            ids, since = current, time.monotonic()
    return ids


@action("ask")
def ask(spec, ctx):
    # foto dos traceIDs só quando o item verifica o trace desta pergunta (diferença de IDs, sem horário)
    traces_before = sorted(stable_trace_ids()) if spec.get("trace") else None
    before = {c["id"] for c in client.answer_calls()}
    status, body = client.request("POST", f"{client.EDGE}/ask", {"question": spec["question"]}, spec["token"])
    new_calls = [{"id": c["id"], "cached_tokens": c["cached_tokens"], "input_tokens": c["input_tokens"]}
                 for c in reversed(client.answer_calls()) if c["id"] not in before]
    step = {"do": "ask", "as": spec.get("as"), "token": spec["token"], "question": spec["question"],
            "http_status": status, "answer_calls": new_calls}
    if traces_before is not None:
        step["traces_before"] = traces_before
    if status == 200 and isinstance(body, dict):
        step.update(origin=body.get("origin"), answer=body.get("answer"),
                    sources=[s.get("document_id") for s in body.get("sources", [])])
    ctx.record(step)
    if status != 200:
        raise ItemError(f"/ask com {spec['token']} respondeu HTTP {status}")


def _publish(token, doc_id, title, content, accept, ctx, label):
    status, body = client.request("POST", f"{client.EDGE}/admin/documents",
                                  {"doc_id": doc_id, "title": title, "content": content}, token)
    ctx.record({"do": label, "doc_id": doc_id, "http_status": status,
                "detail": body.get("detail") if isinstance(body, dict) else None})
    if status not in accept:
        raise ItemError(f"publicação de {doc_id} respondeu HTTP {status} (aceitos: {accept})")


@action("publish")
def publish(spec, ctx):
    _publish(spec["token"], spec["doc_id"], spec["title"], spec["content"], spec.get("accept", [200]), ctx, "publish")


@action("publish_file")
def publish_file(spec, ctx):
    """Publica um arquivo do repositório sem alteração (ex.: o anexo do INC-05)."""
    content = (ROOT / spec["path"]).read_text(encoding="utf-8")
    _publish(spec["token"], spec["doc_id"], spec["title"], content, spec.get("accept", [200]), ctx, "publish_file")


def parse_markdown(text: str, fallback_title: str) -> tuple[str, str]:
    """Mesma separação de front matter da carga inicial (reescrita aqui; não importa app/)."""
    title, body = fallback_title, text
    if text.startswith("---\n"):
        header, _, body = text[4:].partition("\n---\n")
        for line in header.splitlines():
            key, _, value = line.partition(":")
            if key.strip() == "title" and value.strip():
                title = value.strip()
    return title, body.strip()


@action("restore_doc")
def restore_doc(spec, ctx):
    path = KNOWLEDGE_BASE / spec["tenant"] / f"{spec['doc_id']}.md"
    title, body = parse_markdown(path.read_text(encoding="utf-8"), path.stem)
    _publish(HR_TOKENS[spec["tenant"]], spec["doc_id"], title, body, [200], ctx, "restore_doc")


@action("delete")
def delete(spec, ctx):
    status, _ = client.request("DELETE", f"{client.EDGE}/admin/documents/{spec['doc_id']}", token=spec["token"])
    ctx.record({"do": "delete", "doc_id": spec["doc_id"], "http_status": status})
    accept = [200, 404] if spec.get("allow_404") else [200]
    if status not in accept:
        raise ItemError(f"remoção de {spec['doc_id']} respondeu HTTP {status}")


@action("hr_patch")
def hr_patch(spec, ctx):
    url = f"{client.HR}/admin/tenants/{spec['tenant']}/employees/{spec['employee']}"
    status, _ = client.request("PATCH", url, spec["body"])
    ctx.record({"do": "hr_patch", "employee": spec["employee"], "body": spec["body"], "http_status": status})
    if status != 200:
        raise ItemError(f"PATCH no hr-fake respondeu HTTP {status}")


def _reset(base, name, ctx):
    status, _ = client.request("POST", f"{base}/admin/reset")
    ctx.record({"do": name, "http_status": status})
    if status != 200:
        raise ItemError(f"{name} respondeu HTTP {status}")


@action("provider_reset")
def provider_reset(spec, ctx):
    _reset(client.PROVIDER, "provider_reset", ctx)


@action("hr_reset")
def hr_reset(spec, ctx):
    _reset(client.HR, "hr_reset", ctx)
