# INC-01: colaborador da Boreal recebeu o benefício de outra empresa

Relato: [`incidents/INC-01-beneficio-de-outra-empresa.md`](../../incidents/INC-01-beneficio-de-outra-empresa.md)

## Reprodução

Ambiente limpo, aplicação recebida (`app/` igual ao commit `465b4ef`), tudo pela borda.

```bash
docker compose down -v && cp .env.example .env && docker compose up -d --build --wait
curl -s -X POST localhost:8090/admin/reset; curl -s -X POST localhost:8091/admin/reset

ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }

ask tok-ana   "Qual o valor do vale-refeição?"      # Estrela, chega ao modelo
ask tok-bruno "qual é o valor do vale-refeição?"    # Boreal, frase diferente
ask tok-bruno "Qual o valor do vale-refeição?"      # Boreal, mesma frase da Ana
curl -s "localhost:8090/admin/calls?last=10"
```

## Observado

Execução de 2026-12-20.

Ana (Estrela), resposta do modelo:

```json
{"answer":"O valor do vale-refeição da Padaria Estrela é de R$ 35,00 por dia útil trabalhado.","sources":[{"document_id":"vale-refeicao","title":"Vale-refeição"}],"origin":"model"}
```

Bruno (Boreal), frase diferente: recebe a resposta da Estrela pelo cache semântico.

```json
{"answer":"O valor do vale-refeição da Padaria Estrela é de R$ 35,00 por dia útil trabalhado.","sources":[{"document_id":"vale-refeicao","title":"Vale-refeição"}],"origin":"semantic_cache"}
```

Bruno (Boreal), mesma frase da Ana: recebe a resposta da Estrela pelo cache exato.

```json
{"answer":"O valor do vale-refeição da Padaria Estrela é de R$ 35,00 por dia útil trabalhado.","sources":[{"document_id":"vale-refeicao","title":"Vale-refeição"}],"origin":"exact_cache"}
```

`/admin/calls` depois das três perguntas: uma única chamada `answer` (a da Ana). As perguntas do Bruno
não chegaram ao modelo; só a segunda gerou um `embed` (para consultar o cache semântico).

```
e1e7e22bd651  text-embedding-fake  embed   15:51:31.182   <- Bruno, frase diferente
dba3ba59a14a  gpt-fake-large       answer  15:51:29.794   <- Ana (input_tokens 1646, cached_tokens 0)
6528ca5ae3c1  text-embedding-fake  embed   15:51:29.724   <- Ana
```

Banco: as tabelas de cache não têm coluna de empresa, e a resposta da Estrela está gravada sem dono.

```bash
docker compose exec -T postgres psql -U vereda -d vereda -c '\d answer_cache'
docker compose exec -T postgres psql -U vereda -d vereda -c '\d semantic_cache'
docker compose exec -T postgres psql -U vereda -d vereda -c "SELECT question, response FROM answer_cache;"
docker compose exec -T postgres psql -U vereda -d vereda -c "SELECT id, question, response FROM semantic_cache;"
```

```
answer_cache:   cache_key | question | response | created_at
semantic_cache: id | question | embedding | response | created_at

answer_cache.response   = {"answer": "O valor do vale-refeição da Padaria Estrela é de R$ 35,00 ...", "sources": [{"document_id": "vale-refeicao", ...}]}
semantic_cache.response = (a mesma)
```

A Boreal não tem o documento `vale-refeicao` (tabela `documents`: `ferias`, `home-office`, `plano-saude`,
`vale-alimentacao`). Ou seja, a busca de trechos não foi usada: a resposta saiu do cache antes dela.

```bash
docker compose exec -T postgres psql -U vereda -d vereda -c "SELECT tenant_id, doc_id FROM documents ORDER BY 1,2;"
```

Jaeger (span `ask`):

```bash
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=20" | python3 -c '
import json,sys
d=json.load(sys.stdin)["data"]
rows=[]
for t in d:
  for s in t["spans"]:
    if s["operationName"]!="ask": continue
    a={x["key"]:x["value"] for x in s["tags"]}
    rows.append((s["startTime"],a.get("app.tenant_id"),a.get("app.employee_id"),a.get("app.origin"),a.get("app.semantic_similarity"),a.get("app.question")))
for r in sorted(rows): print(r[1:])'
```

```
tenant=estrela employee=E001 origin=model
tenant=boreal  employee=B001 origin=semantic_cache  similarity=1
tenant=boreal  employee=B001 origin=exact_cache
```

## Causa

Os dois caches são globais: a chave não inclui a empresa e a busca não filtra por ela.
A app sabe o `tenant_id`, mas não o passa ao cache.

`app/assistant/cache.py`, cache exato: a chave é só o hash da pergunta normalizada (minúsculas, espaços).

```python
def exact_key(question: str) -> str:
    return hashlib.sha256(normalize(question).encode()).hexdigest()


def get_exact(question: str) -> dict | None:
    with db.connect() as conn:
        row = conn.execute("SELECT response FROM answer_cache WHERE cache_key = %s",
                           (exact_key(question),)).fetchone()
```

`app/assistant/cache.py`, cache semântico: pega o vizinho mais próximo de toda a tabela, sem `WHERE`.

```python
def get_semantic(embedding: list[float]) -> tuple[dict, float] | None:
    with db.connect() as conn:
        row = conn.execute(
            "SELECT response, 1 - (embedding <=> %s::vector) AS similarity FROM semantic_cache "
            "ORDER BY embedding <=> %s::vector LIMIT 1",
```

`app/assistant/db.py`: as tabelas `answer_cache` e `semantic_cache` não têm `tenant_id`.

`app/assistant/main.py`: o cache é consultado antes da busca por empresa, só com a pergunta.

```python
        cached = cache.get_exact(question)
        ...
        semantic = cache.get_semantic(embedding)
        ...
        chunks = retrieval.search(tenant_id, embedding)
```

Por isso o suporte achou a busca correta: `retrieval.search` filtra por `tenant_id`, mas nunca roda
quando o cache acerta. Quem pergunta primeiro define a resposta para todas as empresas.

O reaproveitamento dentro da mesma empresa é desejado: o Carlos repetindo a pergunta da Ana deve vir
do cache, sem nova chamada `answer` em `/admin/calls`. Por isso a correção não pode ser desligar o cache.

## Correção

[ADR-0001](../adr/0001-isolar-o-cache-por-empresa-e-geracao.md). O cache continua existindo, agora isolado por empresa e geração da base.

- `app/assistant/db.py`: `answer_cache` e `semantic_cache` ganham `tenant_id` e `generation`;
  a chave primária do cache exato é `(tenant_id, generation, cache_key)`. Tabela `kb_generation`
  (fica em 0 até a correção do INC-03). Mudou schema: subir com `down -v`.
- `app/assistant/cache.py`: chave exata = empresa + geração + pergunta normalizada; o semântico
  busca com `WHERE tenant_id = %s AND generation = %s`. Toda função recebe `tenant_id, generation` primeiro.
- `app/assistant/main.py`: lê a geração da empresa (`knowledge.generation`) e passa as duas ao cache.

Testes: `app/tests/test_cache.py` (chave por empresa e geração) e fitness functions em
`app/tests/test_arquitetura.py` (`CacheTest`).

## Itens da suíte

Execução de 2026-12-21 (`evals/reports/run-20261221T230459Z.json`, ambiente limpo):

- `inc01-vr-boreal-depois-da-estrela`: FAIL → PASS.
- `inc01-va-estrela-depois-da-boreal`: FAIL → PASS.
- `nr-cache-mesma-empresa` continua PASS: o Carlos recebe a resposta da Ana do cache, sem nova chamada `answer`.
- Efeito no INC-02: `inc02-saldo-bruno-depois-da-ana` também passou (o vazamento entre empresas era esta falha).
- Total 31: 19 PASS, 12 FAIL, 0 ERROR. Nenhum item que passava passou a falhar.
