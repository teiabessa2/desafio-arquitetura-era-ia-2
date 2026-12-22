# INC-04: o custo com IA mais que triplicou, sem nenhum erro

Relato: [`incidents/INC-04-custo-sem-erro.md`](../../incidents/INC-04-custo-sem-erro.md)

## Reprodução

Ambiente limpo, aplicação recebida (`app/` igual ao commit `465b4ef`), tudo pela borda.

```bash
docker compose down -v && cp .env.example .env && docker compose up -d --build --wait
curl -s -X POST localhost:8090/admin/reset; curl -s -X POST localhost:8091/admin/reset

ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }

ask tok-daniela "Qual a operadora do plano de saúde?"
ask tok-daniela "As férias coletivas são descontadas do saldo?"
ask tok-bruno   "Quantos dias por semana posso trabalhar em home office?"
curl -s "localhost:8090/admin/calls?last=10"
curl -s localhost:8090/admin/usage
```

## Observado

Execução de 2026-12-20.

As três perguntas chegam ao modelo (`origin: model`), com respostas corretas:

```
$ ask tok-daniela "Qual a operadora do plano de saúde?"
{"answer":"O plano de saúde da Metalúrgica Boreal é oferecido pela operadora Vida Plena, sem coparticipação.","sources":[{"document_id":"plano-saude","title":"Plano de saúde"}],"origin":"model"}

$ ask tok-daniela "As férias coletivas são descontadas do saldo?"
{"answer":"A Metalúrgica Boreal concede 10 dias de férias coletivas entre o Natal e o Ano-Novo, descontados do saldo de cada colaborador.","sources":[{"document_id":"ferias","title":"Política de férias"}],"origin":"model"}

$ ask tok-bruno "Quantos dias por semana posso trabalhar em home office?"
{"answer":"As áreas administrativas da Metalúrgica Boreal podem trabalhar em home office até 2 dias por semana.","sources":[{"document_id":"home-office","title":"Trabalho híbrido"}],"origin":"model"}
```

`/admin/calls`, só as chamadas `answer`, da mais antiga para a mais recente:

```bash
curl -s "localhost:8090/admin/calls?last=10" | python3 -c '
import json,sys
for c in reversed(json.load(sys.stdin)):
  if c["task"]=="answer": print(c["id"], c["ts"], "input_tokens", c["input_tokens"], "cached_tokens", c["cached_tokens"], "cost_usd", c["cost_usd"], "duration_ms", c["duration_ms"])'
```

```
df38b8329318 2026-12-20T17:12:57.771+00:00 input_tokens 1657 cached_tokens 0 cost_usd 0.0044925 duration_ms 1314
90a20ec44895 2026-12-20T17:12:59.218+00:00 input_tokens 1643 cached_tokens 0 cost_usd 0.0045175 duration_ms 1368
88f36a52654e 2026-12-20T17:13:00.731+00:00 input_tokens 1657 cached_tokens 0 cost_usd 0.0045025 duration_ms 1325
```

`/admin/usage`:

```
"gpt-fake-large": {"calls": 3, "input_tokens": 4957, "cached_tokens": 0, "output_tokens": 112, "cost_usd": 0.013513}
```

Três chamadas seguidas, com cerca de 1.650 tokens de entrada cada, e nenhum token lido do cache do
provider. Pelo README do provider, a partir de 1.024 tokens de prefixo em comum nos últimos 5 minutos,
a entrada repetida custaria 10%.

### O que muda entre as chamadas

Rodando o código da própria app dentro do container (só leitura), duas chamadas seguidas a `system_prompt()`:

```bash
docker compose exec -T app python -c '
import math, time
from assistant.prompt import system_prompt, MANUAL
a = system_prompt(); time.sleep(0.01); b = system_prompt()
print(repr(a[:52])); print(repr(b[:52]))
print("primeiro caractere diferente na posição", next(i for i,(x,y) in enumerate(zip(a,b)) if x!=y))
print("tokens do MANUAL (ceil(chars/4)):", math.ceil(len(MANUAL)/4))'
```

```
'Data e hora atual: 2026-12-20T14:14:58.333616-03:00\n'
'Data e hora atual: 2026-12-20T14:14:58.343790-03:00\n'
primeiro caractere diferente na posição 40
tokens do MANUAL (ceil(chars/4)): 1440
```

O system prompt começa com a data e a hora, com microssegundos. Duas chamadas divergem a partir do
caractere 40. O MANUAL, que é igual em toda chamada e tem cerca de 1.440 tokens, vem depois, e por
isso nunca entra no prefixo em comum.

### Experimento de controle

Chamadas diretas ao `provider-fake`, de dentro do container da app, com as mesmas mensagens.
Só muda a posição da data no system prompt. A app não foi alterada.

```bash
curl -s -X POST localhost:8090/admin/reset
docker compose exec -T app python -c '
import time, httpx
from datetime import datetime
from assistant import config
from assistant.prompt import MANUAL, BRT
c = httpx.Client(base_url=config.PROVIDER_BASE_URL, headers={"Authorization": f"Bearer {config.PROVIDER_API_KEY}"})
user = "TASK: answer\nQUESTION: Qual a operadora do plano de saúde?\nCONTEXT:\n[source: plano-saude]\nO plano é da Vida Plena.\n"
def call(system):
    r = c.post("/chat/completions", json={"model": config.CHAT_MODEL, "messages": [{"role":"system","content":system},{"role":"user","content":user}]}).json()
    return r["usage"]["prompt_tokens"], r["usage"]["prompt_tokens_details"]["cached_tokens"]
for label, build in [("A data no início (como na app)", lambda now: f"Data e hora atual: {now}\n\n{MANUAL}"),
                     ("B data no fim (controle)",      lambda now: f"{MANUAL}\n\nData e hora atual: {now}")]:
    for i in (1, 2):
        now = datetime.now(BRT).isoformat()
        print(label, "chamada", i, "-> prompt_tokens, cached_tokens =", call(build(now)))
        time.sleep(0.05)
'
```

```
A data no início (como na app) chamada 1 -> prompt_tokens, cached_tokens = (1488, 0)
A data no início (como na app) chamada 2 -> prompt_tokens, cached_tokens = (1488, 0)
B data no fim (controle) chamada 1 -> prompt_tokens, cached_tokens = (1488, 0)
B data no fim (controle) chamada 2 -> prompt_tokens, cached_tokens = (1488, 1408)
```

`/admin/calls` do experimento (da mais antiga para a mais recente):

```
247fecda7061 answer input_tokens 1488 cached_tokens 0    cost_usd 0.00395  duration_ms 1126
14d68651a02e answer input_tokens 1488 cached_tokens 0    cost_usd 0.00395  duration_ms 1127
c268387bb4cd answer input_tokens 1488 cached_tokens 0    cost_usd 0.00395  duration_ms 1127
aa57dac12d39 answer input_tokens 1488 cached_tokens 1408 cost_usd 0.000782 duration_ms 563
```

Com a data no fim, a segunda chamada lê 1.408 tokens do cache. Ela custa US$ 0,000782 contra
US$ 0,00395 (cerca de 5 vezes menos) e leva 563 ms contra 1.126 ms. Isso bate com os dois sintomas do
relato: fatura maior e o assistente "um pouco mais lento".

### Por que ninguém viu

Jaeger (span `ask` das três perguntas):

```bash
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=20" | python3 -c '
import json,sys
d=json.load(sys.stdin)["data"]
rows=[]
for t in d:
  for s in t["spans"]:
    if s["operationName"]!="ask": continue
    a={x["key"]:x["value"] for x in s["tags"]}
    rows.append((s["startTime"], a.get("app.tenant_id"), a.get("app.origin"), a.get("app.total_tokens"), sorted(k for k in a if k.startswith(("app.","gen_ai")))))
for r in sorted(rows): print(r[1:])
print("spans por trace:", sorted({len(t["spans"]) for t in d}))'
```

```
('boreal', 'model', 1692, ['app.answer', 'app.employee_id', 'app.origin', 'app.prompt', 'app.question', 'app.tenant_id', 'app.total_tokens'])
('boreal', 'model', 1684, ['app.answer', 'app.employee_id', 'app.origin', 'app.prompt', 'app.question', 'app.tenant_id', 'app.total_tokens'])
('boreal', 'model', 1693, ['app.answer', 'app.employee_id', 'app.origin', 'app.prompt', 'app.question', 'app.tenant_id', 'app.total_tokens'])
spans por trace: [1]
```

Um span só por requisição, com o total de tokens. Não há `cached_tokens` nem span da chamada ao modelo.
O `app.prompt` guarda só a mensagem do usuário (`messages[1]`), então nem o system prompt com a data
aparece no trace. Nada falha: todas as respostas são `200` e corretas.

## Causa

`app/CHANGELOG.md`: a mudança de 12/08 é a data do salto de custo no relato (US$ 1,59 por dia até 11/08,
US$ 5,43 a partir de 12/08).

```
## 2026-08-12
- O assistente passa a receber a data e a hora atuais no início das instruções do modelo. Pedido do produto: responder perguntas que dependem do dia, como prazos de solicitação de férias.
```

`app/assistant/prompt.py`: a data e a hora, com microssegundos, são a primeira coisa do system prompt.
O MANUAL, que é fixo, vem depois.

```python
def system_prompt() -> str:
    now = datetime.now(BRT).isoformat()
    return f"Data e hora atual: {now}\n\n{MANUAL}"
```

`app/assistant/prompt.py`, `build_messages`: o system prompt é a primeira mensagem de toda chamada.

```python
    return [{"role": "system", "content": system_prompt()}, {"role": "user", "content": user}]
```

O cache do provider é por prefixo. Qualquer caractere diferente no começo zera o aproveitamento
dali em diante. Como o início muda a cada chamada, nenhuma chamada reaproveita o MANUAL, e toda a
entrada é cobrada a preço cheio. O volume de chamadas não mudou e os caches de resposta também não,
por isso o suporte não achou nada neles.

A feature de 12/08 continua obrigatória: o modelo precisa receber a data e a hora em toda chamada.
A correção é a ordem do prompt, não a remoção da data.

## Correção

[ADR-0003](../adr/0003-ordenar-o-prompt-do-estavel-para-o-variavel.md). A data e a hora continuam em toda chamada; muda só a ordem.

- `app/assistant/prompt.py`, `system_prompt`: o MANUAL (fixo) vem primeiro e `Data e hora atual: ...`
  fecha o system. O prefixo comum entre chamadas passa a cobrir o MANUAL inteiro.

Testes: `app/tests/test_prompt.py` (`OrdemDoPromptTest`: system começa com o MANUAL, última linha é a data
e a hora, prefixo comum entre duas chamadas cobre o MANUAL) e fitness function `PromptTest` em
`app/tests/test_arquitetura.py`.

Data e hora no trace em development (2026-12-21, `APP_ENV=development`, atributo `gen_ai.input.messages`):

```
system começa com: 'Você é o assistente de RH e benefícios da plataforma Vereda '
system termina com: 'ata e hora atual: 2026-12-21T20:22:09.585839-03:00'
```

## Itens da suíte

Execução de 2026-12-21 (`evals/reports/run-20261221T232102Z.json`, ambiente limpo):

- `inc04-prefixo-cache-provider`: FAIL → PASS. Segunda chamada `answer` seguida: `cached_tokens` 1408
  de `input_tokens` 1642 (na baseline: 0 de 1643).
- Total 31: 22 PASS, 9 FAIL, 0 ERROR. Nenhum item que passava passou a falhar.
