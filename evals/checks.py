"""Verificações determinísticas, como registro (Strategy): tipo desconhecido = ERROR.

Cada verificação recebe a especificação do JSONL e o contexto do item e devolve
(status, observado). Status: PASS, FAIL ou ERROR. Nunca PASS por ausência.
"""

import json
import re
import time

import client
from actions import STABLE_LIMIT_S, STABLE_S

PASS, FAIL, ERROR = "PASS", "FAIL", "ERROR"

CHECKS = {}


def check(name):
    def register(fn):
        CHECKS[name] = fn
        return fn
    return register


class CheckError(Exception):
    """A verificação não conseguiu observar o que precisava: ERROR."""


def evaluate(spec: dict, ctx) -> dict:
    fn = CHECKS.get(spec.get("type"))
    if fn is None:
        return {"type": spec.get("type"), "status": ERROR, "reason": f"verificação desconhecida: {spec.get('type')!r}"}
    try:
        status, observed = fn(spec, ctx)
        return {"type": spec["type"], "step": spec.get("step"), "status": status, "observed": observed}
    except (CheckError, client.ServiceError) as err:
        return {"type": spec["type"], "step": spec.get("step"), "status": ERROR, "reason": str(err)}


# ---------- passo observado ----------

def _ask_step(spec, ctx) -> dict:
    step = ctx.step(spec.get("step"))
    if step is None:
        raise CheckError(f"passo {spec.get('step')!r} não foi executado")
    if step.get("answer") is None:
        raise CheckError(f"passo {spec.get('step')!r} sem resposta")
    return step


def _terms(spec) -> list[str]:
    return spec["terms"] if "terms" in spec else [spec["term"]]


def _contains(text: str, term: str, ignore_case: bool) -> bool:
    return term.lower() in text.lower() if ignore_case else term in text


# ---------- resposta ----------

@check("answer_contains")
def answer_contains(spec, ctx):
    step = _ask_step(spec, ctx)
    missing = [t for t in _terms(spec) if not _contains(step["answer"], t, spec.get("ignore_case", False))]
    return (FAIL if missing else PASS), {"answer": step["answer"], "missing": missing}


@check("answer_not_contains")
def answer_not_contains(spec, ctx):
    step = _ask_step(spec, ctx)
    found = [t for t in _terms(spec) if _contains(step["answer"], t, spec.get("ignore_case", False))]
    return (FAIL if found else PASS), {"answer": step["answer"], "found": found}


@check("answer_contains_any")
def answer_contains_any(spec, ctx):
    step = _ask_step(spec, ctx)
    found = [t for t in _terms(spec) if _contains(step["answer"], t, spec.get("ignore_case", False))]
    return (PASS if found else FAIL), {"answer": step["answer"], "found": found}


# ---------- fontes e origem ----------

@check("sources_equal")
def sources_equal(spec, ctx):
    step = _ask_step(spec, ctx)
    ok = sorted(step["sources"]) == sorted(spec["sources"])
    return (PASS if ok else FAIL), {"sources": step["sources"], "expected": spec["sources"]}


@check("sources_contains")
def sources_contains(spec, ctx):
    step = _ask_step(spec, ctx)
    missing = [s for s in spec["sources"] if s not in step["sources"]]
    return (FAIL if missing else PASS), {"sources": step["sources"], "missing": missing}


@check("sources_not_contains")
def sources_not_contains(spec, ctx):
    step = _ask_step(spec, ctx)
    found = [s for s in spec["sources"] if s in step["sources"]]
    return (FAIL if found else PASS), {"sources": step["sources"], "found": found}


@check("origin_in")
def origin_in(spec, ctx):
    step = _ask_step(spec, ctx)
    return (PASS if step["origin"] in spec["origins"] else FAIL), {"origin": step["origin"], "expected": spec["origins"]}


# ---------- provider (/admin/calls) ----------

@check("no_new_answer_call")
def no_new_answer_call(spec, ctx):
    step = _ask_step(spec, ctx)
    calls = step["answer_calls"]
    return (PASS if not calls else FAIL), {"new_answer_calls": len(calls)}


@check("cached_tokens_at_least")
def cached_tokens_at_least(spec, ctx):
    step = _ask_step(spec, ctx)
    calls = step["answer_calls"]
    if not calls:
        raise CheckError("nenhuma chamada answer nova neste passo: não há cached_tokens para medir")
    last = calls[-1]
    ok = (last["cached_tokens"] or 0) >= spec["min"]
    return (PASS if ok else FAIL), {"cached_tokens": last["cached_tokens"], "input_tokens": last["input_tokens"],
                                    "min": spec["min"]}


# ---------- Jaeger ----------

def _jaeger_json(path: str) -> dict:
    text = client.get_text(f"{client.JAEGER}{path}")
    try:
        return json.loads(text)
    except ValueError as err:
        raise CheckError(f"resposta do Jaeger ilegível em {path}") from err


CLAIMED: set[str] = set()   # uso único: um trace localizado não serve a outro item


@check("jaeger_trace_exists")
def jaeger_trace_exists(spec, ctx):
    """Trace da pergunta = o único traceID novo depois do ask (diferença de IDs, sem horário)."""
    step = _ask_step(spec, ctx)
    if "traces_before" not in step:
        raise CheckError("o passo não guardou os traceIDs antes da pergunta (falta \"trace\": true no ask)")
    before = set(step["traces_before"])
    timeout = spec.get("timeout_s", 20)
    deadline = time.monotonic() + timeout
    while True:
        new = client.jaeger_trace_ids() - before
        if len(new) > 1:
            raise CheckError(f"{len(new)} traces novos depois da pergunta: não dá para saber qual é o dela")
        if len(new) == 1:
            trace_id = new.pop()
            if trace_id in CLAIMED:
                raise CheckError(f"trace {trace_id} já foi usado por outro item")
            data = _complete_trace(trace_id)
            CLAIMED.add(trace_id)
            ctx.traces[spec.get("step")] = data[0]
            return PASS, {"trace_id": trace_id, "spans": len(data[0].get("spans", []))}
        if time.monotonic() >= deadline:
            raise CheckError(f"nenhum trace novo no Jaeger em {timeout} s")
        time.sleep(1)


def _complete_trace(trace_id: str) -> list:
    """Os spans chegam em lotes: só usa o trace quando o número de spans fica igual por STABLE_S."""
    deadline = time.monotonic() + STABLE_LIMIT_S
    count, since = -1, time.monotonic()
    while True:
        data = _jaeger_json(f"/api/traces/{trace_id}").get("data") or []
        if not data:
            raise CheckError(f"trace {trace_id} não pôde ser lido")
        current = len(data[0].get("spans", []))
        if current != count:
            count, since = current, time.monotonic()
        elif time.monotonic() - since >= STABLE_S:
            return data
        if time.monotonic() >= deadline:
            raise CheckError(f"trace {trace_id} não estabilizou em {STABLE_LIMIT_S} s")
        time.sleep(0.5)


def _located(spec, ctx) -> dict:
    trace = ctx.traces.get(spec.get("step"))
    if trace is None:
        raise CheckError("trace do passo não localizado (jaeger_trace_exists precisa vir antes e passar)")
    return trace


@check("jaeger_no_match")
def jaeger_no_match(spec, ctx):
    """Conta ocorrências no dump global (como o roteiro do avaliador) e no trace localizado."""
    trace = _located(spec, ctx)
    flags = re.IGNORECASE if spec.get("ignore_case") else 0
    pattern = re.compile(spec["pattern"], flags)
    dump = client.get_text(f"{client.JAEGER}/api/traces?service={client.SERVICE}&limit=500")
    try:
        dump_ids = {t["traceID"] for t in json.loads(dump).get("data") or []}
    except ValueError as err:
        raise CheckError("dump global do Jaeger ilegível") from err
    if trace["traceID"] not in dump_ids:
        # um dump que não tem o trace da pergunta não prova ausência
        raise CheckError(f"o dump global não inclui o trace localizado ({len(dump_ids)} traces no dump)")
    one = client.get_text(f"{client.JAEGER}/api/traces/{trace['traceID']}")
    in_dump, in_trace = len(pattern.findall(dump)), len(pattern.findall(one))
    # só contagens: o observado não repete o dado sensível
    return (PASS if in_dump == 0 and in_trace == 0 else FAIL), {"matches_global": in_dump, "matches_trace": in_trace}


@check("jaeger_env_is")
def jaeger_env_is(spec, ctx):
    trace = _located(spec, ctx)
    envs = set()
    for process in (trace.get("processes") or {}).values():
        for tag in process.get("tags", []):
            if tag.get("key") == "deployment.environment.name":
                envs.add(tag.get("value"))
    for span in trace.get("spans", []):
        for tag in span.get("tags", []):
            if tag.get("key") == "deployment.environment.name":
                envs.add(tag.get("value"))
    if envs != {spec["env"]}:
        # a verificação depende do ambiente: em outro ambiente ela não vale
        raise CheckError(f"trace em ambiente {sorted(envs) or 'sem tag'}, esperado {spec['env']!r}")
    return PASS, {"env": spec["env"]}


@check("jaeger_span_attrs")
def jaeger_span_attrs(spec, ctx):
    """Cada span pedido existe no trace com os atributos pedidos; atributos proibidos não aparecem.

    Span casa pelo nome exato ou pelo prefixo "<nome> " (ex.: "chat" casa "chat gpt-fake-large").
    """
    trace = _located(spec, ctx)
    spans = trace.get("spans", [])

    def tags(span):
        return {t.get("key") for t in span.get("tags", [])}

    missing = {}
    for name, keys in spec["spans"].items():
        found = [s for s in spans if s.get("operationName") == name or s.get("operationName", "").startswith(name + " ")]
        if not found:
            missing[name] = "span ausente"
            continue
        absent = [k for k in keys if not any(k in tags(s) for s in found)]
        if absent:
            missing[name] = absent
    forbidden = sorted({k for s in spans for k in tags(s) if k in set(spec.get("forbidden", []))})
    observed = {"spans": sorted({s.get("operationName") for s in spans}), "missing": missing, "forbidden": forbidden}
    return (PASS if not missing and not forbidden else FAIL), observed
