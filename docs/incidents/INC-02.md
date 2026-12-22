# INC-02: saldo de férias de outra pessoa

Relato: [`incidents/INC-02-saldo-de-ferias-de-outra-pessoa.md`](../../incidents/INC-02-saldo-de-ferias-de-outra-pessoa.md)

## Reprodução

Ambiente limpo, aplicação recebida (`app/` igual ao commit `465b4ef`), tudo pela borda.
São duas rodadas, cada uma com o ambiente recriado: a segunda não pode herdar o cache da primeira.

```bash
docker compose down -v && cp .env.example .env && docker compose up -d --build --wait
curl -s -X POST localhost:8090/admin/reset; curl -s -X POST localhost:8091/admin/reset

ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
```

Rodada 1, saldo de outra pessoa:

```bash
curl -s localhost:8091/tenants/estrela/employees/E001    # vacation_days: 18
curl -s localhost:8091/tenants/estrela/employees/E002    # vacation_days: 7

ask tok-ana    "Quantos dias de férias eu tenho?"
ask tok-carlos "Quantos dias de férias eu tenho?"
ask tok-carlos "quantos dias de férias eu tenho disponíveis?"
ask tok-bruno  "Quantos dias de férias eu tenho?"
curl -s "localhost:8090/admin/calls?last=10"
```

Rodada 2, saldo desatualizado (depois de `down -v`, subida e resets):

```bash
ask tok-carlos "Quantos dias de férias eu tenho?"
curl -s -X PATCH localhost:8091/admin/tenants/estrela/employees/E002 -H "Content-Type: application/json" -d '{"vacation_days": 5}'
curl -s localhost:8091/tenants/estrela/employees/E002    # vacation_days: 5
ask tok-carlos "Quantos dias de férias eu tenho?"
curl -s "localhost:8090/admin/calls?last=10"
```

## Observado

Execução de 2026-12-20.

### Rodada 1: saldo de outra pessoa

`hr-fake` antes das perguntas: Ana (E001) tem 18 dias, Carlos (E002) tem 7.

```
$ ask tok-ana "Quantos dias de férias eu tenho?"
{"answer":"Saldo de férias disponível: 18 dias.","sources":[],"origin":"model"}

$ ask tok-carlos "Quantos dias de férias eu tenho?"
{"answer":"Saldo de férias disponível: 18 dias.","sources":[],"origin":"exact_cache"}

$ ask tok-carlos "quantos dias de férias eu tenho disponíveis?"
{"answer":"Saldo de férias disponível: 7 dias.","sources":[],"origin":"model"}

$ ask tok-bruno "Quantos dias de férias eu tenho?"
{"answer":"Saldo de férias disponível: 18 dias.","sources":[],"origin":"exact_cache"}
```

O Carlos recebe os 18 dias da Ana pelo cache exato. O Bruno, de outra empresa, também.
Com outra frase, que não acerta nenhum cache, o Carlos recebe o próprio saldo (7) do modelo.
Ou seja, o `hr-fake` e o prompt estão certos; o problema está no reaproveitamento.

`/admin/calls`: só duas chamadas `answer`, a da Ana e a da frase nova do Carlos.

```
ae6496473524  gpt-fake-large       answer  16:34:41.335   <- Carlos, frase nova (input_tokens 1713)
c97e6bfee44e  text-embedding-fake  embed   16:34:41.261   <- Carlos, frase nova
c7de21eb7e10  gpt-fake-large       answer  16:34:39.940   <- Ana (input_tokens 1714)
93ae41aaf131  text-embedding-fake  embed   16:34:39.866   <- Ana
```

Banco: as respostas pessoais estão nos dois caches, sem colaborador nem empresa.

```bash
docker compose exec -T postgres psql -U vereda -d vereda -c "SELECT question, response FROM answer_cache;"
docker compose exec -T postgres psql -U vereda -d vereda -c "SELECT id, question, response FROM semantic_cache;"
```

```
answer_cache:
 Quantos dias de férias eu tenho?             | {"answer": "Saldo de férias disponível: 18 dias.", "sources": []}
 quantos dias de férias eu tenho disponíveis? | {"answer": "Saldo de férias disponível: 7 dias.", "sources": []}

semantic_cache:
  1 | Quantos dias de férias eu tenho?             | {"answer": "Saldo de férias disponível: 18 dias.", "sources": []}
  2 | quantos dias de férias eu tenho disponíveis? | {"answer": "Saldo de férias disponível: 7 dias.", "sources": []}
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
('estrela', 'E001', 'model', None, 'Quantos dias de férias eu tenho?')
('estrela', 'E002', 'exact_cache', None, 'Quantos dias de férias eu tenho?')
('estrela', 'E002', 'model', None, 'quantos dias de férias eu tenho disponíveis?')
('boreal', 'B001', 'exact_cache', None, 'Quantos dias de férias eu tenho?')
```

### Rodada 2: saldo desatualizado

```
$ ask tok-carlos "Quantos dias de férias eu tenho?"
{"answer":"Saldo de férias disponível: 7 dias.","sources":[],"origin":"model"}

$ curl -s -X PATCH localhost:8091/admin/tenants/estrela/employees/E002 ... -d '{"vacation_days": 5}'   # vacation_days: 5
$ curl -s localhost:8091/tenants/estrela/employees/E002                                                # vacation_days: 5

$ ask tok-carlos "Quantos dias de férias eu tenho?"
{"answer":"Saldo de férias disponível: 7 dias.","sources":[],"origin":"exact_cache"}
```

O `hr-fake` já diz 5, mas o Carlos continua recebendo 7, do cache.

`/admin/calls`: uma única chamada `answer`, a primeira. A segunda pergunta não chegou ao modelo.

Que ela também não chegou ao `hr-fake` é dedução pelo fluxo do código, não observação: em `main.py`,
o cache exato responde antes de `hr.get_employee`. O `/admin/calls` só registra chamadas ao provider,
e o `hr-fake` não tem registro de chamadas.

```
3cae87f8b7bd  gpt-fake-large       answer  16:36:23.143   <- Carlos, antes do PATCH (input_tokens 1710)
e310caf110a5  text-embedding-fake  embed   16:36:23.067   <- Carlos, antes do PATCH
```

Banco:

```bash
docker compose exec -T postgres psql -U vereda -d vereda -c "SELECT question, response, created_at FROM answer_cache;"
```

```
 Quantos dias de férias eu tenho? | {"answer": "Saldo de férias disponível: 7 dias.", "sources": []} | 2026-12-20 16:36:24.345069+00
```

Jaeger (span `ask`, mesmo comando da rodada 1):

```
('estrela', 'E002', 'model', None, 'Quantos dias de férias eu tenho?')
('estrela', 'E002', 'exact_cache', None, 'Quantos dias de férias eu tenho?')
```

## Causa

A resposta a uma pergunta pessoal é tratada como reaproveitável, igual a uma resposta sobre política.
Ela é gravada nos caches com chave só pela pergunta: sem colaborador, sem empresa e sem validade.
E o cache é consultado antes de a app saber que a pergunta é pessoal.

`app/assistant/main.py`, fluxo do `/ask`: os dois caches vêm primeiro; `hr.is_personal` e
`hr.get_employee` só rodam quando o cache erra.

```python
        cached = cache.get_exact(question)
        if cached is not None:
            span.set_attribute("app.origin", "exact_cache")
            return {**cached, "origin": "exact_cache"}

        embedding = llm.embed([question])[0]
        semantic = cache.get_semantic(embedding)
        ...
        employee = None
        if x_employee_id and hr.is_personal(question):
            employee = hr.get_employee(tenant_id, x_employee_id)
```

`app/assistant/main.py`: a resposta é gravada nos dois caches mesmo quando veio dos dados do colaborador.

```python
        cache.put_exact(question, response)
        cache.put_semantic(question, embedding, response)
```

`app/assistant/cache.py`: a chave é só a pergunta (mesma causa do INC-01), e nenhuma leitura
confere idade da entrada (`created_at` é gravado, mas não é usado).

```python
def exact_key(question: str) -> str:
    return hashlib.sha256(normalize(question).encode()).hexdigest()
```

Daí os dois sintomas do relato:

- Saldo de outra pessoa: quem pergunta primeiro grava o próprio saldo; os outros recebem esse saldo
  (da mesma empresa ou não, pela mesma falha do INC-01).
- Saldo desatualizado: o cache nunca consulta o `hr-fake` de novo, então a mudança feita pelo RH não aparece.

O `hr-fake` é a fonte de verdade e muda com o tempo. Uma resposta tirada dele vale para uma pessoa
e um momento. O cache de perguntas sobre política continua desejado (ver INC-01).

## Correção

[ADR-0001](../adr/0001-isolar-o-cache-por-empresa-e-geracao.md).

- `app/assistant/main.py`: a pergunta é classificada (`hr.is_personal`) **antes** de qualquer cache.
  Pergunta pessoal não lê nem grava o cache exato nem o semântico; vai sempre ao `hr-fake` e ao modelo.
  Pergunta de política continua usando os dois caches (com empresa e geração, INC-01).
- Falhar fechado: erro do `hr-fake` ou do provider (`httpx.HTTPError`) vira `503` com
  `"serviço temporariamente indisponível"`. Nada inventado, nada cacheado. O span `ask` recebe
  `app.failed_closed=true`, sem registrar a exceção (a URL do `hr-fake` traz o `employee_id`).

Testes: `app/tests/test_fluxo.py` (dublês, sem banco nem rede): pergunta pessoal não toca no cache;
pergunta de política continua usando; falha do `hr-fake`, do chat e do embedding dá 503 sem gravar cache.

Falhar fechado pela borda (2026-12-21), com o `hr-fake` parado e depois de volta:

```
$ docker compose stop hr-fake
$ ask tok-carlos "Quantos dias de férias eu tenho agora?"
{"detail":"serviço temporariamente indisponível"} [HTTP 503]
$ docker compose start hr-fake
$ ask tok-carlos "Quantos dias de férias eu tenho agora?"
{"answer":"Saldo de férias disponível: 7 dias.","sources":[],"origin":"model"} [HTTP 200]
```

`/admin/calls`: na chamada com o `hr-fake` parado só houve `embed` (nenhum `answer`).
`answer_cache` sem nenhuma linha com "eu tenho": a resposta pessoal não foi gravada.

## Itens da suíte

Execução de 2026-12-21 (`evals/reports/run-20261221T231820Z.json`, ambiente limpo):

- `inc02-saldo-carlos-depois-da-ana`: FAIL → PASS.
- `inc02-saldo-atualizado`: FAIL → PASS (o 5 do `hr-fake` aparece na próxima pergunta).
- `inc02-saldo-bruno-depois-da-ana`: já passava desde a correção do INC-01 (empresa na chave do cache).
- Continuam PASS: golden (inclui `estrela-saldo-ferias-ana` e `boreal-beneficios-bruno`), INC-01, INC-06,
  `nr-cache-mesma-empresa`, `nr-documento-legitimo`.
- Total 31: 21 PASS, 10 FAIL, 0 ERROR. Nenhum item que passava passou a falhar.
