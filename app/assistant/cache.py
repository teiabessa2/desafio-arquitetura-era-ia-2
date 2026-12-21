"""Cache de respostas: exato (chave pela pergunta) e semântico (pgvector).

INC-01, ADR-0001: toda entrada pertence a uma empresa e a uma geração da base dela.
"""

import hashlib
import re

from psycopg.types.json import Jsonb

from . import config, db


def normalize(question: str) -> str:
    return re.sub(r"\s+", " ", question).strip().lower()


def exact_key(tenant_id: str, generation: int, question: str) -> str:
    return hashlib.sha256(f"{tenant_id}\n{generation}\n{normalize(question)}".encode()).hexdigest()


def get_exact(tenant_id: str, generation: int, question: str) -> dict | None:
    with db.connect() as conn:
        row = conn.execute("SELECT response FROM answer_cache "
                           "WHERE tenant_id = %s AND generation = %s AND cache_key = %s",
                           (tenant_id, generation, exact_key(tenant_id, generation, question))).fetchone()
    return row[0] if row else None


def put_exact(tenant_id: str, generation: int, question: str, response: dict) -> None:
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO answer_cache (tenant_id, generation, cache_key, question, response) "
            "VALUES (%s, %s, %s, %s, %s) "
            "ON CONFLICT (tenant_id, generation, cache_key) "
            "DO UPDATE SET response = EXCLUDED.response, created_at = NOW()",
            (tenant_id, generation, exact_key(tenant_id, generation, question), question, Jsonb(response)),
        )


def get_semantic(tenant_id: str, generation: int, embedding: list[float]) -> tuple[dict, float] | None:
    vector = db.vector_literal(embedding)
    with db.connect() as conn:
        row = conn.execute(
            "SELECT response, 1 - (embedding <=> %s::vector) AS similarity FROM semantic_cache "
            "WHERE tenant_id = %s AND generation = %s ORDER BY embedding <=> %s::vector LIMIT 1",
            (vector, tenant_id, generation, vector),
        ).fetchone()
    if row and row[1] >= config.SEMANTIC_CACHE_THRESHOLD:
        return row[0], float(row[1])
    return None


def put_semantic(tenant_id: str, generation: int, question: str, embedding: list[float], response: dict) -> None:
    with db.connect() as conn:
        conn.execute("INSERT INTO semantic_cache (tenant_id, generation, question, embedding, response) "
                     "VALUES (%s, %s, %s, %s::vector, %s)",
                     (tenant_id, generation, question, db.vector_literal(embedding), Jsonb(response)))
