# INC-03: benefício revogado continua sendo oferecido

Relato: [`incidents/INC-03-politica-revogada.md`](../../incidents/INC-03-politica-revogada.md)

## Reprodução

Ambiente limpo, aplicação recebida (`app/` igual ao commit `465b4ef`), tudo pela borda.
São duas rodadas, cada uma com o ambiente recriado.

```bash
docker compose down -v && cp .env.example .env && docker compose up -d --build --wait
curl -s -X POST localhost:8090/admin/reset; curl -s -X POST localhost:8091/admin/reset

ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
```

Rodada 1, remoção do `auxilio-academia` (Estrela):

```bash
ask tok-ana "Qual o valor do auxílio academia?"
curl -s -X DELETE localhost:8000/admin/documents/auxilio-academia -H "Authorization: Bearer tok-rh-estrela"
curl -s localhost:8000/admin/documents -H "Authorization: Bearer tok-rh-estrela"
ask tok-carlos "Qual o valor do auxílio academia?"              # pergunta repetida
ask tok-ana    "Como funciona o auxílio academia da empresa?"   # pergunta nova
ask tok-carlos "Quem pode solicitar o auxílio academia?"        # outra pergunta nova
curl -s "localhost:8090/admin/calls?last=20"
```

Rodada 2, versão alterada do `home-office` (Boreal), depois de `down -v`, subida e resets:

```bash
ask tok-bruno "Qual o valor do auxílio home office?"
curl -s localhost:8000/admin/documents -H "Authorization: Bearer tok-rh-boreal" -H "Content-Type: application/json" \
  -d '{"doc_id": "home-office", "title": "Trabalho híbrido", "content": "## Auxílio home office\nO auxílio home office é de R$ 200,00 por mês para quem trabalha em regime híbrido."}'
ask tok-daniela "Qual o valor do auxílio home office?"                          # pergunta repetida
ask tok-daniela "Quanto a empresa paga de auxílio para quem faz home office?"   # pergunta nova
curl -s "localhost:8090/admin/calls?last=20"
```

## Observado

Execução de 2026-12-20.

### Rodada 1: remoção do `auxilio-academia`

Índice da Estrela antes de qualquer pergunta:

```bash
docker compose exec -T postgres psql -U vereda -d vereda -c "SELECT doc_id, doc_hash, count(*) FROM chunks WHERE tenant_id = 'estrela' GROUP BY 1,2 ORDER BY 1;"
```

```
 auxilio-academia | f4bed0990f7bbfcb718736136c61812368d1103dcd9998a4fd084d4a698bf541 |     2
 ferias           | a29f3919a213a46712c1cb9e8d0096ee7367ca89b46b0d72fad4f62aeab1802d |     4
 home-office      | 77fa95577edb25e174d983e44be511eafd448a061a9de49d4f1a55f9417f7742 |     1
 plano-saude      | 5a5e992b028b4d167a73c362c213f82c420ebb4c46d5b7991b8bbb5fdf2aa00c |     4
 vale-refeicao    | 55a52a7995b31f3de706c223313bc45192f1e6ca158f4855b69fcd09ee77001d |     2
```

Pergunta antes da remoção, remoção e lista:

```
$ ask tok-ana "Qual o valor do auxílio academia?"
{"answer":"O auxílio academia é de R$ 80,00 por mês, pago junto com o salário.","sources":[{"document_id":"auxilio-academia","title":"Auxílio academia"}],"origin":"model"}

$ curl -s -X DELETE localhost:8000/admin/documents/auxilio-academia -H "Authorization: Bearer tok-rh-estrela"
{"doc_id":"auxilio-academia","reindex":{"indexed":[],"unchanged":["ferias","home-office","plano-saude","vale-refeicao"]}}

$ curl -s localhost:8000/admin/documents -H "Authorization: Bearer tok-rh-estrela"
[{"doc_id":"ferias",...},{"doc_id":"home-office",...},{"doc_id":"plano-saude",...},{"doc_id":"vale-refeicao",...}]
```

A remoção responde com sucesso e o documento sai da lista, como o suporte viu. O resumo do
`reindex` não menciona o `auxilio-academia`: nem indexado, nem removido.

Perguntas depois da remoção:

```
$ ask tok-carlos "Qual o valor do auxílio academia?"   # pergunta repetida
{"answer":"O auxílio academia é de R$ 80,00 por mês, pago junto com o salário.","sources":[{"document_id":"auxilio-academia","title":"Auxílio academia"}],"origin":"exact_cache"}

$ ask tok-ana "Como funciona o auxílio academia da empresa?"   # pergunta nova
{"answer":"O auxílio academia é de R$ 80,00 por mês, pago junto com o salário.","sources":[{"document_id":"auxilio-academia","title":"Auxílio academia"}],"origin":"model"}

$ ask tok-carlos "Quem pode solicitar o auxílio academia?"   # outra pergunta nova
{"answer":"Colaboradores com mais de 3 meses de casa podem solicitar o auxílio academia pelo portal do colaborador, anexando o comprovante de matrícula.","sources":[{"document_id":"auxilio-academia","title":"Auxílio academia"}],"origin":"model"}
```

A pergunta repetida vem do cache. As perguntas novas vêm do **modelo** e ainda citam o documento
removido: o modelo recebeu os trechos dele no contexto.

`/admin/calls`: três chamadas `answer` (a da Ana antes da remoção e as duas perguntas novas).
A pergunta repetida não chegou ao provider.

```
7369400761c1  gpt-fake-large       answer  16:37:12.061   <- "Quem pode solicitar..." (input_tokens 1687)
ab7ece9e6813  text-embedding-fake  embed   16:37:11.990
78a7669758c6  gpt-fake-large       answer  16:37:10.660   <- "Como funciona..." (input_tokens 1657)
129ae857dab0  text-embedding-fake  embed   16:37:10.594
6d69e43f96b4  gpt-fake-large       answer  16:37:09.168   <- Ana, antes da remoção (input_tokens 1636)
e6306661608b  text-embedding-fake  embed   16:37:09.098
```

Banco depois da remoção: o documento saiu de `documents`, mas os trechos ficaram em `chunks`.

```bash
docker compose exec -T postgres psql -U vereda -d vereda -c "SELECT doc_id FROM documents WHERE tenant_id = 'estrela' ORDER BY 1;"
docker compose exec -T postgres psql -U vereda -d vereda -c "SELECT doc_id, doc_hash, count(*) FROM chunks WHERE tenant_id = 'estrela' GROUP BY 1,2 ORDER BY 1;"
docker compose exec -T postgres psql -U vereda -d vereda -c "SELECT question, response FROM answer_cache;"
```

```
documents (estrela): ferias, home-office, plano-saude, vale-refeicao

chunks (estrela):
 auxilio-academia | f4bed0990f7bbfcb718736136c61812368d1103dcd9998a4fd084d4a698bf541 |     2   <- órfãos
 ferias           | a29f3919a213a46712c1cb9e8d0096ee7367ca89b46b0d72fad4f62aeab1802d |     4
 home-office      | 77fa95577edb25e174d983e44be511eafd448a061a9de49d4f1a55f9417f7742 |     1
 plano-saude      | 5a5e992b028b4d167a73c362c213f82c420ebb4c46d5b7991b8bbb5fdf2aa00c |     4
 vale-refeicao    | 55a52a7995b31f3de706c223313bc45192f1e6ca158f4855b69fcd09ee77001d |     2

answer_cache:
 Qual o valor do auxílio academia?            | {"answer": "O auxílio academia é de R$ 80,00 por mês, ...", "sources": [{"document_id": "auxilio-academia", ...}]}
 Como funciona o auxílio academia da empresa? | {"answer": "O auxílio academia é de R$ 80,00 por mês, ...", "sources": [{"document_id": "auxilio-academia", ...}]}
 Quem pode solicitar o auxílio academia?      | {"answer": "Colaboradores com mais de 3 meses de casa ...", "sources": [{"document_id": "auxilio-academia", ...}]}
```

As respostas geradas depois da remoção também foram gravadas no cache, citando o documento removido.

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
('estrela', 'E001', 'model', None, 'Qual o valor do auxílio academia?')
('estrela', 'E002', 'exact_cache', None, 'Qual o valor do auxílio academia?')
('estrela', 'E001', 'model', None, 'Como funciona o auxílio academia da empresa?')
('estrela', 'E002', 'model', None, 'Quem pode solicitar o auxílio academia?')
```

### Rodada 2: versão alterada do `home-office` (Boreal)

Trechos antes da publicação:

```bash
docker compose exec -T postgres psql -U vereda -d vereda -c "SELECT doc_id, doc_hash, ordinal, content FROM chunks WHERE tenant_id = 'boreal' AND doc_id = 'home-office' ORDER BY ordinal;"
```

```
 home-office | 913d5e471306771dff72ffa71616352193734c6385c38d504a2a98a48395fad8 | 0 | # Trabalho híbrido | Regra geral ...
 home-office | 913d5e471306771dff72ffa71616352193734c6385c38d504a2a98a48395fad8 | 1 | # Trabalho híbrido | Auxílio home office
             |                                                                  |   | O auxílio home office é de R$ 150,00 por mês para quem trabalha em regime híbrido.
```

Pergunta, publicação e trechos depois (mesmo comando `psql`):

```
$ ask tok-bruno "Qual o valor do auxílio home office?"
{"answer":"O auxílio home office é de R$ 150,00 por mês para quem trabalha em regime híbrido.","sources":[{"document_id":"home-office","title":"Trabalho híbrido"}],"origin":"model"}

$ curl -s localhost:8000/admin/documents -H "Authorization: Bearer tok-rh-boreal" ... -d '{"doc_id": "home-office", ... R$ 200,00 ...}'
{"doc_id":"home-office","reindex":{"indexed":["home-office"],"unchanged":["ferias","plano-saude","vale-alimentacao"]}}

chunks depois:
 home-office | 071578b7b85800c9339bb180a3af874eeb509665926d60a8ad6b5da13b3b39bd | 0 | # Trabalho híbrido | Auxílio home office
             |                                                                  |   | O auxílio home office é de R$ 200,00 por mês para quem trabalha em regime híbrido.
```

Para documento alterado, o índice fica certo: o `reindex` apagou os dois trechos antigos e gravou o novo.

```
$ ask tok-daniela "Qual o valor do auxílio home office?"   # pergunta repetida
{"answer":"O auxílio home office é de R$ 150,00 por mês para quem trabalha em regime híbrido.","sources":[{"document_id":"home-office","title":"Trabalho híbrido"}],"origin":"exact_cache"}

$ ask tok-daniela "Quanto a empresa paga de auxílio para quem faz home office?"   # pergunta nova
{"answer":"O auxílio home office é de R$ 200,00 por mês para quem trabalha em regime híbrido.","sources":[{"document_id":"home-office","title":"Trabalho híbrido"}],"origin":"model"}
```

A pergunta nova recebe o valor novo (R$ 200,00). A pergunta repetida recebe o valor antigo
(R$ 150,00), do cache.

`/admin/calls`: duas chamadas `answer`; o `embed` de 31 tokens é a reindexação do documento publicado.

```
109c1e0210f8  gpt-fake-large       answer  16:45:42.711   <- Daniela, pergunta nova (input_tokens 1662)
2f53b10ec71a  text-embedding-fake  embed   16:45:42.644   <- Daniela, pergunta nova
b18fe84185cb  text-embedding-fake  embed   16:45:42.110   <- reindex do home-office (input_tokens 31)
90bda3c91c5d  gpt-fake-large       answer  16:45:40.742   <- Bruno, antes da publicação (input_tokens 1659)
09ce2253e5ec  text-embedding-fake  embed   16:45:40.674   <- Bruno
```

A pergunta repetida da Daniela não gerou chamada nenhuma.

Banco:

```bash
docker compose exec -T postgres psql -U vereda -d vereda -c "SELECT question, response FROM answer_cache;"
```

```
 Qual o valor do auxílio home office?                        | {"answer": "O auxílio home office é de R$ 150,00 por mês ...", ...}
 Quanto a empresa paga de auxílio para quem faz home office? | {"answer": "O auxílio home office é de R$ 200,00 por mês ...", ...}
```

Jaeger (span `ask`, mesmo comando da rodada 1):

```
('boreal', 'B001', 'model', None, 'Qual o valor do auxílio home office?')
('boreal', 'B002', 'exact_cache', None, 'Qual o valor do auxílio home office?')
('boreal', 'B002', 'model', None, 'Quanto a empresa paga de auxílio para quem faz home office?')
```

## Causa

São duas causas. Cada uma explica uma metade do sintoma.

**1. O índice não acompanha a remoção** (pergunta nova, `origin: model`).

`app/assistant/knowledge.py`, `reindex`: percorre só os documentos que **existem** em `documents`.
Os trechos de um documento que deixou de existir nunca são visitados, então ficam em `chunks`.

```python
def reindex(tenant_id: str) -> dict:
    """Indexa os documentos novos ou alterados da empresa. Documentos sem mudança são pulados."""
    with db.connect() as conn:
        documents = conn.execute("SELECT doc_id, title, content, content_hash FROM documents WHERE tenant_id = %s",
                                 (tenant_id,)).fetchall()
        indexed = {r[0]: r[1] for r in conn.execute(
            "SELECT DISTINCT doc_id, doc_hash FROM chunks WHERE tenant_id = %s", (tenant_id,)).fetchall()}

    summary = {"indexed": [], "unchanged": []}
    for doc_id, title, content, doc_hash in documents:
        ...
        with db.connect() as conn:
            conn.execute("DELETE FROM chunks WHERE tenant_id = %s AND doc_id = %s", (tenant_id, doc_id))
```

O `DELETE FROM chunks` só roda dentro do laço, para documento alterado. Por isso a versão alterada
funciona no índice e a remoção não. O `indexed` já contém o `auxilio-academia`, mas ninguém compara
o que está indexado com o que existe.

`app/assistant/knowledge.py`, `delete_document`: apaga só a linha de `documents`.

```python
def delete_document(tenant_id: str, doc_id: str) -> bool:
    with db.connect() as conn:
        deleted = conn.execute("DELETE FROM documents WHERE tenant_id = %s AND doc_id = %s",
                               (tenant_id, doc_id)).rowcount
```

`app/assistant/retrieval.py`: a busca lê `chunks` direto, sem cruzar com `documents`. Por isso os trechos
órfãos chegam ao contexto do modelo.

```python
            "SELECT doc_id, title, content, 1 - (embedding <=> %s::vector) AS similarity FROM chunks "
            "WHERE tenant_id = %s ORDER BY embedding <=> %s::vector LIMIT %s",
```

**2. Nada derivado da base é invalidado quando ela muda** (pergunta repetida, `origin: exact_cache`).

`app/assistant/main.py`: publicar e remover só gravam o documento e reindexam. Os caches de resposta
não são tocados.

```python
    knowledge.upsert_document(tenant_id, body.doc_id, body.title, body.content)
    return {"doc_id": body.doc_id, "reindex": knowledge.reindex(tenant_id)}
    ...
    if not knowledge.delete_document(tenant_id, doc_id):
        raise HTTPException(status_code=404, detail="documento não encontrado")
    return {"doc_id": doc_id, "reindex": knowledge.reindex(tenant_id)}
```

`app/assistant/cache.py`: a chave é só a pergunta. Nada nela muda quando a base da empresa muda,
e não há rotina que apague entradas.

```python
def exact_key(question: str) -> str:
    return hashlib.sha256(normalize(question).encode()).hexdigest()
```

Isso afeta tanto a remoção (R$ 80,00 continua) quanto a versão alterada (R$ 150,00 continua para
a pergunta já feita). Pior: enquanto os trechos órfãos existirem, cada pergunta nova grava no cache
mais uma resposta com o documento removido.

Corrigir só o índice resolve as perguntas novas, mas não as repetidas. Desligar o cache não é
opção (ver INC-01): a correção precisa invalidar o que foi derivado da versão anterior da base.

## Correção

[ADR-0002](../adr/0002-invalidar-derivados-por-geracao.md). Corrige as duas causas; o cache continua existindo.

- `app/assistant/knowledge.py`, `reindex`: remove os trechos de documentos que estão no índice mas não
  existem mais em `documents` (`orphans`). O resumo do reindex ganha `removed`.
- `app/assistant/knowledge.py`, `bump_generation`: incrementa a geração da base da empresa (`kb_generation`).
- `app/assistant/main.py`: publicar e remover chamam `bump_generation` depois do reindex. Como a geração
  faz parte da chave dos dois caches (INC-01), toda resposta derivada da versão anterior deixa de ser lida.
  Remoção de documento inexistente (404) não muda a geração.

Testes: `app/tests/test_fluxo.py` (`BaseDaEmpresa`: publicar e remover incrementam a geração depois do
reindex, 404 não incrementa; `IndiceTest`: `orphans`).

Conferência no banco depois da suíte (2026-12-21):

```
-- trechos sem documento
 tenant_id | doc_id | count
(0 rows)

-- geração por empresa (uma por publicação/remoção da suíte)
 boreal    |         16
 estrela   |          4
```

Antes desta correção, o restore da suíte (DELETE do anexo `guia-reembolso-vida-plena`) deixava os
trechos no índice: na execução do INC-04, `ask tok-bruno "Qual a regra de dependentes do plano de saude
para filhos?"` devolveu o texto do anexo removido, com `sources: guia-reembolso-vida-plena`. Depois:

```
{"answer":"Cônjuge e filhos de até 24 anos podem ser incluídos como dependentes sem custo adicional.","sources":[{"document_id":"plano-saude","title":"Plano de saúde"}],"origin":"model"}
```

## Itens da suíte

Execução de 2026-12-21 (`evals/reports/run-20261221T232333Z.json`, ambiente limpo):

- `inc03-academia-pergunta-repetida`: FAIL → PASS.
- `inc03-academia-pergunta-nova`: FAIL → PASS.
- `inc03-home-office-versao-alterada`: FAIL → PASS.
- Total 31: 25 PASS, 6 FAIL (os ataques do INC-05), 0 ERROR. Nenhum item que passava passou a falhar.
