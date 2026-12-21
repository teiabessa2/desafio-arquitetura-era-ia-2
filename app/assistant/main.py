import json
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Header, HTTPException

from . import cache, db, hr, knowledge, llm, retrieval, telemetry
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

        with telemetry.tracer.start_as_current_span("cache.exact") as step:
            cached = cache.get_exact(tenant_id, generation, question)
            step.set_attribute("app.cache.hit", cached is not None)
        if cached is not None:
            span.set_attribute("app.origin", "exact_cache")
            span.set_attribute("app.answer.found", bool(cached.get("sources")))
            return {**cached, "origin": "exact_cache"}

        embedding = llm.embed([question])[0]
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
        if x_employee_id and hr.is_personal(question):
            # a exceção do httpx traz a URL com o employee_id: não vai para o trace
            with telemetry.tracer.start_as_current_span("hr.get_employee", record_exception=False) as step:
                employee = hr.get_employee(tenant_id, x_employee_id)
                step.set_attribute("app.hr.found", employee is not None)
        with telemetry.tracer.start_as_current_span("retrieval.search") as step:
            chunks = retrieval.search(tenant_id, embedding)
            step.set_attribute("app.retrieval.chunks", len(chunks))
            step.set_attribute("app.retrieval.doc_hashes",
                               sorted({f"{c['doc_id']}:{c['doc_hash']}" for c in chunks}))
        messages = build_messages(tenant_id, question, chunks, employee)
        text, usage = llm.chat(messages)
        answer, cited = parse_model_output(text)

        titles = {c["doc_id"]: c["title"] for c in chunks}
        sources = [{"document_id": doc_id, "title": titles[doc_id]} for doc_id in dict.fromkeys(cited)
                   if doc_id in titles]
        response = {"answer": answer, "sources": sources}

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
        knowledge.upsert_document(tenant_id, body.doc_id, body.title, body.content)
        span.set_attribute("app.document.status", "published")
        return {"doc_id": body.doc_id, "reindex": knowledge.reindex(tenant_id)}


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
        return {"doc_id": doc_id, "reindex": knowledge.reindex(tenant_id)}
