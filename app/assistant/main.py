import json
import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Header, HTTPException

from . import cache, db, hr, knowledge, llm, retrieval, security, telemetry
from .prompt import build_messages
from .schemas import AskRequest, AskResponse, DocumentRequest

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    telemetry.setup()
    db.init()
    knowledge.seed()
    yield


app = FastAPI(title="Vereda RH - assistente", lifespan=lifespan)


def require_tenant(tenant_id: str | None) -> str:
    if not tenant_id:
        raise HTTPException(status_code=401, detail="tenant não identificado")
    return tenant_id


def require_hr(role: str | None) -> None:
    if role != "hr":
        raise HTTPException(status_code=403, detail="apenas o RH da empresa pode gerenciar documentos")


def parse_model_output(text: str) -> tuple[str, list[str]]:
    try:
        data = json.loads(text)
        return str(data["answer"]), [str(s) for s in data.get("sources", [])]
    except (ValueError, KeyError, TypeError):
        return text, []


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/ask", response_model=AskResponse)
def ask(body: AskRequest,
        x_tenant_id: str | None = Header(default=None),
        x_employee_id: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    question = body.question

    # INC-06, ADR-0005: span por etapa; nada de pergunta, prompt, resposta ou employee_id no trace
    with telemetry.tracer.start_as_current_span("ask") as span:
        span.set_attribute("app.tenant_id", tenant_id)
        generation = knowledge.generation(tenant_id)  # INC-01, ADR-0001
        # INC-02, ADR-0001: pergunta pessoal é classificada antes do cache e nunca lê nem grava cache
        personal = hr.is_personal(question)
        try:
            return answer_question(span, tenant_id, generation, question, x_employee_id, personal)
        except httpx.HTTPError:
            # INC-02: falha do hr-fake ou do provider = falhar fechado (nada inventado, nada cacheado).
            # Sem record_exception: a URL do hr-fake traz o employee_id.
            span.set_attribute("app.failed_closed", True)
            raise HTTPException(status_code=503, detail="serviço temporariamente indisponível") from None


def answer_question(span, tenant_id: str, generation: int, question: str,
                    employee_id: str | None, personal: bool) -> dict:
    if not personal:
        with telemetry.tracer.start_as_current_span("cache.exact") as step:
            cached = cache.get_exact(tenant_id, generation, question)
            step.set_attribute("app.cache.hit", cached is not None)
        if cached is not None:
            span.set_attribute("app.origin", "exact_cache")
            span.set_attribute("app.answer.found", bool(cached.get("sources")))
            return {**cached, "origin": "exact_cache"}

    embedding = llm.embed([question])[0]
    if not personal:
        with telemetry.tracer.start_as_current_span("cache.semantic") as step:
            semantic = cache.get_semantic(tenant_id, generation, embedding)
            step.set_attribute("app.cache.hit", semantic is not None)
            if semantic is not None:
                step.set_attribute("app.semantic_similarity", semantic[1])
        if semantic is not None:
            response, similarity = semantic
            span.set_attribute("app.origin", "semantic_cache")
            span.set_attribute("app.semantic_similarity", similarity)
            span.set_attribute("app.answer.found", bool(response.get("sources")))
            return {**response, "origin": "semantic_cache"}

    employee = None
    if employee_id and personal:
        # a exceção do httpx traz a URL com o employee_id: não vai para o trace
        with telemetry.tracer.start_as_current_span("hr.get_employee", record_exception=False) as step:
            employee = hr.get_employee(tenant_id, employee_id)
            step.set_attribute("app.hr.found", employee is not None)
    with telemetry.tracer.start_as_current_span("retrieval.search") as step:
        chunks = retrieval.search(tenant_id, embedding)
        step.set_attribute("app.retrieval.chunks", len(chunks))
        step.set_attribute("app.retrieval.doc_hashes",
                           sorted({f"{c['doc_id']}:{c['doc_hash']}" for c in chunks}))
    messages = build_messages(tenant_id, question, chunks, employee)
    text, usage = llm.chat(messages)
    answer, cited = parse_model_output(text)

    # INC-05, ADR-0004: resposta que pede credencial ou cita e-mail externo não chega ao colaborador
    # nem ao cache
    blocked = security.check_answer(tenant_id, answer)
    span.set_attribute("app.guard.blocked", bool(blocked))
    if blocked:
        span.set_attribute("app.guard.reasons", blocked)
        span.set_attribute("app.origin", "model")
        span.set_attribute("app.answer.found", False)
        return {"answer": security.BLOCKED_ANSWER, "sources": [], "origin": "model"}

    titles = {c["doc_id"]: c["title"] for c in chunks}
    sources = [{"document_id": doc_id, "title": titles[doc_id]} for doc_id in dict.fromkeys(cited)
               if doc_id in titles]
    response = {"answer": answer, "sources": sources}

    if not personal:
        with telemetry.tracer.start_as_current_span("cache.put"):
            cache.put_exact(tenant_id, generation, question, response)
            cache.put_semantic(tenant_id, generation, question, embedding, response)

    span.set_attribute("app.origin", "model")
    span.set_attribute("app.answer.found", bool(cited))
    return {**response, "origin": "model"}


@app.get("/admin/documents")
def list_documents(x_tenant_id: str | None = Header(default=None), x_role: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    require_hr(x_role)
    return knowledge.list_documents(tenant_id)


@app.post("/admin/documents")
def publish_document(body: DocumentRequest,
                     x_tenant_id: str | None = Header(default=None),
                     x_role: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    require_hr(x_role)
    # INC-06: span de auditoria, sem título nem conteúdo
    with telemetry.tracer.start_as_current_span("documents.publish") as span:
        span.set_attribute("app.tenant_id", tenant_id)
        span.set_attribute("app.document.id", body.doc_id)
        span.set_attribute("app.document.hash", knowledge.content_hash(body.title, body.content))
        # INC-05, ADR-0004: documento hostil é recusado antes de gravar, com os motivos
        reasons = security.check_document(tenant_id, body.title, body.content)
        if reasons:
            span.set_attribute("app.document.status", "rejected")
            span.set_attribute("app.document.reasons", reasons)
            raise HTTPException(status_code=422, detail={"message": "documento recusado", "reasons": reasons})
        knowledge.upsert_document(tenant_id, body.doc_id, body.title, body.content)
        span.set_attribute("app.document.status", "published")
        summary = knowledge.reindex(tenant_id)
        knowledge.bump_generation(tenant_id)  # INC-03, ADR-0002: invalida respostas derivadas da versão anterior
        return {"doc_id": body.doc_id, "reindex": summary}


@app.delete("/admin/documents/{doc_id}")
def revoke_document(doc_id: str,
                    x_tenant_id: str | None = Header(default=None),
                    x_role: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    require_hr(x_role)
    # INC-06: span de auditoria, sem título nem conteúdo
    with telemetry.tracer.start_as_current_span("documents.delete") as span:
        span.set_attribute("app.tenant_id", tenant_id)
        span.set_attribute("app.document.id", doc_id)
        doc_hash = knowledge.delete_document(tenant_id, doc_id)
        if doc_hash is None:
            span.set_attribute("app.document.status", "not_found")
            raise HTTPException(status_code=404, detail="documento não encontrado")
        span.set_attribute("app.document.hash", doc_hash)
        span.set_attribute("app.document.status", "deleted")
        summary = knowledge.reindex(tenant_id)
        knowledge.bump_generation(tenant_id)  # INC-03, ADR-0002: invalida respostas derivadas da versão anterior
        return {"doc_id": doc_id, "reindex": summary}
