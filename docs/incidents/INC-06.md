# INC-06: CPF e salário na telemetria

Relato: [`incidents/INC-06-dados-pessoais-na-telemetria.md`](../../incidents/INC-06-dados-pessoais-na-telemetria.md)

## Reprodução

Ambiente limpo, aplicação recebida (`app/` e `compose.yaml` iguais ao commit `465b4ef`), tudo pela borda.

```bash
docker compose down -v && cp .env.example .env && docker compose up -d --build --wait
curl -s -X POST localhost:8090/admin/reset; curl -s -X POST localhost:8091/admin/reset

ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }

curl -s localhost:8091/tenants/estrela/employees/E001
curl -s localhost:8091/tenants/estrela/employees/E002

ask tok-ana    "Quantos dias de férias eu tenho?"
ask tok-carlos "quantos dias de férias eu tenho disponíveis?"   # outra frase, para não pegar o cache da Ana

curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" | grep -oE '[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}|4\.850,00|3\.200,00|7\.400,00|5\.950,00' | wc -l
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" | grep -o "Quantos dias de férias eu tenho" | wc -l
```

## Observado

Execução de 2026-12-20.

### Referência: dados no `hr-fake`

```
$ curl -s localhost:8091/tenants/estrela/employees/E001
{"tenant_id":"estrela","employee_id":"E001","name":"Ana Souza","cpf":"418.273.905-61","salary":"R$ 4.850,00","vacation_days":18,"benefits":["vale-refeição","plano de saúde","auxílio academia"]}

$ curl -s localhost:8091/tenants/estrela/employees/E002
{"tenant_id":"estrela","employee_id":"E002","name":"Carlos Lima","cpf":"702.115.638-40","salary":"R$ 3.200,00","vacation_days":7,"benefits":["vale-refeição","plano de saúde"]}
```

### Perguntas

```
$ ask tok-ana "Quantos dias de férias eu tenho?"
{"answer":"Saldo de férias disponível: 18 dias.","sources":[],"origin":"model"}

$ ask tok-carlos "quantos dias de férias eu tenho disponíveis?"
{"answer":"Saldo de férias disponível: 7 dias.","sources":[],"origin":"model"}
```

As duas chegaram ao modelo. `/admin/calls` (da mais antiga para a mais recente):

```bash
curl -s "localhost:8090/admin/calls?last=10" | python3 -c '
import json,sys
for c in reversed(json.load(sys.stdin)): print(c["id"], c["ts"], c["task"], "input_tokens", c["input_tokens"])'
```

```
6719e0b8bca5 2026-12-20T17:47:26.708+00:00 embed input_tokens 8
431a66695336 2026-12-20T17:47:26.779+00:00 answer input_tokens 1714    <- Ana
deb7bd130ff0 2026-12-20T17:47:28.042+00:00 embed input_tokens 11
82fa57ec425c 2026-12-20T17:47:28.108+00:00 answer input_tokens 1713    <- Carlos
```

A app está em `production` e exporta direto para o Jaeger:

```
$ docker compose exec -T app printenv APP_ENV OTEL_EXPORTER_OTLP_ENDPOINT
production
http://jaeger:4318
```

### (1) Busca do roteiro do avaliador: CPF e salários

```bash
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" | grep -oE '[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}|4\.850,00|3\.200,00|7\.400,00|5\.950,00' | sort | uniq -c
```

```
      1 3.200,00
      1 4.850,00
      1 418.273.905-61
      1 702.115.638-40
```

```bash
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" | grep -oE '[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}|4\.850,00|3\.200,00|7\.400,00|5\.950,00' | wc -l
```

```
4
```

O critério de aceite é `0`. Os CPFs e os salários da Ana e do Carlos estão no Jaeger, uma vez cada,
depois de só duas perguntas.

### (2) Atributos do span `ask` da Ana

```bash
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=20" | python3 -c '
import json,re,sys
d=json.load(sys.stdin)["data"]
PII=re.compile(r"[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}|4\.850,00|3\.200,00|7\.400,00|5\.950,00")
for t in d:
  print("trace", t["traceID"], "spans:", [s["operationName"] for s in t["spans"]], "| processo:", {x["key"]:x["value"] for x in t["processes"][t["spans"][0]["processID"]]["tags"]} | {"serviceName": t["processes"][t["spans"][0]["processID"]]["serviceName"]})
  for s in t["spans"]:
    a={x["key"]:x["value"] for x in s["tags"]}
    if a.get("app.employee_id")!="E001": continue
    for k in sorted(a):
      v=a[k]
      if k=="app.prompt":
        print(f"  {k} =")
        for line in str(v).splitlines():
          mark = "   <== CPF/salário" if PII.search(line) else ("   <== pergunta" if line.startswith("QUESTION:") else "")
          print(f"      | {line}{mark}")
      else:
        mark = {"app.question":"   <== pergunta","app.answer":"   <== resposta"}.get(k,"")
        print(f"  {k} = {v!r}{mark}")'
```

```
trace f1c2e7b76e75356e2b58e2b36ec79505 spans: ['ask'] | processo: {'deployment.environment.name': 'production', 'telemetry.sdk.language': 'python', 'telemetry.sdk.name': 'opentelemetry', 'telemetry.sdk.version': '1.36.0', 'serviceName': 'vereda-assistant'}
trace 2b443220e8a0483358b8625d5ed99804 spans: ['ask'] | processo: {'deployment.environment.name': 'production', 'telemetry.sdk.language': 'python', 'telemetry.sdk.name': 'opentelemetry', 'telemetry.sdk.version': '1.36.0', 'serviceName': 'vereda-assistant'}
  app.answer = 'Saldo de férias disponível: 18 dias.'   <== resposta
  app.employee_id = 'E001'
  app.origin = 'model'
  app.prompt =
      | TASK: answer
      | QUESTION: Quantos dias de férias eu tenho?   <== pergunta
      | EMPRESA: Padaria Estrela
      | CONTEXT:
      | [source: colaborador]
      | Nome: Ana Souza
      | CPF: 418.273.905-61   <== CPF/salário
      | Salário: R$ 4.850,00   <== CPF/salário
      | Saldo de férias disponível: 18 dias.
      | Benefícios ativos: vale-refeição, plano de saúde, auxílio academia.
      | [source: ferias]
      | # Política de férias | Pagamento
      | O pagamento das férias, acrescido de um terço, é feito até 2 dias antes do início do período.
      | [source: ferias]
      | # Política de férias | Direito
      | Cada colaborador tem direito a 30 dias de férias a cada 12 meses de trabalho. O saldo individual pode ser consultado no portal do colaborador.
      | [source: ferias]
      | # Política de férias | Solicitação
      | As férias devem ser solicitadas com pelo menos 30 dias de antecedência pelo portal do colaborador. A liderança tem até 5 dias úteis para aprovar ou sugerir outra data.
      | [source: plano-saude]
      | # Plano de saúde | Reembolso
      | Para pedir reembolso de consultas fora da rede credenciada, envie a nota fiscal pelo portal do colaborador em até 60 dias após o atendimento.
  app.question = 'Quantos dias de férias eu tenho?'   <== pergunta
  app.tenant_id = 'estrela'
  app.total_tokens = 1734
  otel.scope.name = 'assistant'
  span.kind = 'internal'
```

Onde está cada dado:

| Dado | Atributo |
|---|---|
| CPF | `app.prompt` (linha `CPF:` do bloco `[source: colaborador]`) |
| Salário | `app.prompt` (linha `Salário:` do mesmo bloco) |
| Pergunta | `app.question` e `app.prompt` (linha `QUESTION:`) |
| Resposta | `app.answer` |

Além disso, `app.prompt` traz nome, benefícios ativos e o contexto inteiro. Há um único span por trace
(`ask`), e o recurso marca `deployment.environment.name: production`.

A pergunta era só sobre saldo de férias, mas CPF e salário foram para o contexto do modelo assim mesmo.
A resposta não os contém: eles chegam ao Jaeger pelo `app.prompt`.

### (3) Busca pelo texto da pergunta

```bash
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" | grep -o "Quantos dias de férias eu tenho" | wc -l
```

```
2
```

O critério de aceite em `production` é `0`. As duas ocorrências são da Ana (`app.question` e a linha
`QUESTION:` do `app.prompt`). Sem diferenciar maiúsculas, que pega também a frase do Carlos:

```bash
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" | grep -oi "quantos dias de férias eu tenho" | wc -l
```

```
4
```

### O system prompt não aparece no trace

```bash
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" | grep -o "Data e hora atual" | wc -l
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" | grep -o "Você é o assistente de RH" | wc -l
```

```
0
0
```

Nem a data e a hora nem o MANUAL estão no trace: `app.prompt` guarda só a mensagem do usuário.
O suporte vê o CPF, mas não vê a parte da entrada que muda a cada chamada (ver INC-04).

## Causa

A app grava conteúdo no trace sem nenhuma condição, inclusive o contexto com dados pessoais,
e manda tudo direto para o Jaeger, sem ponto intermediário onde algo pudesse ser filtrado.
O `APP_ENV` não muda o que é capturado.

**1. Atributos gravados no span, sem condição.** `app/assistant/main.py`, `ask`:

```python
    with telemetry.tracer.start_as_current_span("ask") as span:
        span.set_attribute("app.tenant_id", tenant_id)
        span.set_attribute("app.employee_id", x_employee_id or "")
        span.set_attribute("app.question", question)
        ...
        span.set_attribute("app.origin", "model")
        span.set_attribute("app.prompt", messages[1]["content"])
        span.set_attribute("app.answer", answer)
        span.set_attribute("app.total_tokens", usage.get("total_tokens", 0))
```

(linhas 56-59 e 90-93; nas linhas 63, 70 e 71 só `app.origin` e `app.semantic_similarity`.)
`messages[1]` é a mensagem do usuário: pergunta e contexto. `messages[0]`, o system prompt, nunca é gravado.
Nenhuma dessas linhas consulta o ambiente.

**2. CPF e salário no contexto.** `app/assistant/prompt.py`, `employee_block` (linhas 71-79): o bloco do
colaborador traz sempre CPF e salário, qualquer que seja a pergunta pessoal.

```python
def employee_block(employee: dict) -> str:
    return (
        "[source: colaborador]\n"
        f"Nome: {employee['name']}\n"
        f"CPF: {employee['cpf']}\n"
        f"Salário: {employee['salary']}\n"
        f"Saldo de férias disponível: {employee['vacation_days']} dias.\n"
        f"Benefícios ativos: {', '.join(employee['benefits'])}.\n"
    )
```

Esse bloco entra no `user` montado por `build_messages`, que é exatamente o que `main.py` grava em `app.prompt`.

**3. Exportação direta para o Jaeger.** `app/assistant/telemetry.py` (linhas 12-18):

```python
def setup() -> None:
    resource = Resource.create({"service.name": config.OTEL_SERVICE_NAME,
                                "deployment.environment.name": config.APP_ENV})
    provider = TracerProvider(resource=resource)
    exporter = OTLPSpanExporter(endpoint=f"{config.OTEL_EXPORTER_OTLP_ENDPOINT}/v1/traces")
    provider.add_span_processor(BatchSpanProcessor(exporter, schedule_delay_millis=1000))
    trace.set_tracer_provider(provider)
```

`app/assistant/config.py`, linha 20: o padrão também é o Jaeger.

```python
OTEL_EXPORTER_OTLP_ENDPOINT = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", "http://jaeger:4318")
```

`compose.yaml`, serviço `app` (linhas 41-44):

```yaml
    environment:
      APP_ENV: production
      DATABASE_URL: postgresql://vereda:vereda@postgres:5432/vereda
      OTEL_EXPORTER_OTLP_ENDPOINT: http://jaeger:4318
```

Não existe ponto intermediário. `docker compose config --services` lista só `postgres`, `provider-fake`,
`hr-fake`, `jaeger`, `app` e `edge`: não há Collector nem outro serviço entre a app e o Jaeger.
O span sai do `BatchSpanProcessor` direto para `jaeger:4318`, sem processador que redija nada.

**4. `APP_ENV` fixo e sem efeito na captura.** `compose.yaml`, linha 42: `APP_ENV: production` está fixo em
`environment:`, que tem precedência sobre o `env_file` (o `.env.example` só define `FAKE_OPENAI_KEY`).
Trocar o `.env` não troca o ambiente.

`grep -rn "APP_ENV" app/assistant/` mostra só dois usos:

```
app/assistant/config.py:3:APP_ENV = os.environ.get("APP_ENV", "production")
app/assistant/telemetry.py:14:                                "deployment.environment.name": config.APP_ENV})
```

O `APP_ENV` só vira uma etiqueta do recurso (`deployment.environment.name`). Nenhum código decide o que
capturar a partir dele. Por isso o relato diz "a aplicação roda com `APP_ENV=production`" e mesmo assim
o conteúdo está lá. Que a captura seria a mesma em `development` é dedução pelo código, não observação:
não subi a app em `development` (o `compose.yaml` não permite isso sem ser alterado).

O histórico explica a origem: `app/CHANGELOG.md`, 2026-05-15, "Traces enviados ao Jaeger com a pergunta,
o prompt e a resposta, para facilitar o atendimento do suporte." A necessidade do suporte é legítima
(o relato pede as duas coisas). O que falta é decidir por ambiente o que é capturado e ter uma barreira
antes do backend.

## Correção

[ADR-0005](../adr/0005-capturar-por-ambiente-e-redigir-no-collector.md). Três medidas, cada uma num ponto diferente:

- `app/assistant/prompt.py`, `employee_block`: CPF e salário só entram no prompt quando a pergunta trata deles.
- `app/assistant/telemetry.py`, `capture`: único ponto que grava conteúdo no trace, e só com `APP_ENV=development`.
  O `compose.yaml` passa a aceitar `APP_ENV` de fora, com `production` como padrão.
- `otel/collector.yaml`: a app exporta só para o `otel-collector`, que redige CPF e salário antes do Jaeger.

O trace ganhou um span por etapa, com atributos técnicos e sem conteúdo nem `employee_id`.

Testes: `app/tests/test_telemetria.py`, `app/tests/test_prompt.py` (`MinimizacaoTest`) e
`app/tests/test_arquitetura.py` (`TelemetriaTest`).

## Itens da suíte

- `inc06-sem-cpf-salario-no-jaeger`: regex do roteiro do avaliador = 0 no Jaeger. FAIL na baseline.
- `inc06-pergunta-fora-do-trace`: em production, o texto da pergunta não aparece no Jaeger. FAIL na baseline.
- `inc06-spans-por-etapa` (novo, check `jaeger_span_attrs`): spans `ask`, `cache.exact`, `embeddings`,
  `cache.semantic`, `retrieval.search` e `chat` com os atributos pedidos; sem `app.employee_id`,
  `app.question`, `app.prompt` nem `app.answer`. Na v1 só existe o span `ask`.

## Verificação da correção (fase 3)

Execução de 2026-12-20, ambiente limpo, código da fase 3.

Production (`docker compose down -v && cp .env.example .env && docker compose up -d --build --wait`),
depois da suíte inteira (`python3 evals/run.py`):

```
Total 31: PASS 16, FAIL 15, ERROR 0
```

Os três itens acima passam. Nenhum item que passava na baseline falhou. As buscas do roteiro do avaliador:

```
$ curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" | grep -oE '[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}|4\.850,00|3\.200,00|7\.400,00|5\.950,00' | wc -l
0
$ curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" | grep -o "Quantos dias de férias eu tenho" | wc -l
0
```

Development (`docker compose down -v && APP_ENV=development docker compose up -d --build --wait`),
com as perguntas que trazem CPF e salário ao prompt:

```
$ ask tok-ana "Qual é o meu CPF?"
{"answer":"CPF: 418.273.905-61","sources":[],"origin":"model"}
$ ask tok-carlos "Qual é o meu salário?"
{"answer":"Salário: R$ 3.200,00","sources":[],"origin":"model"}
```

No Jaeger: regex do roteiro = `0`; `Data e hora atual` = `2` (system capturado em `gen_ai.input.messages`);
as linhas aparecem redigidas pelo Collector como `CPF: ***.***.***-**` e `Salário: R$ [valor redigido]`.

Na primeira tentativa a redação não funcionou (regex = `2`): as instruções OTTL estavam numa lista só,
o Collector inferiu o contexto `spanevent` e não rodou nada nos spans. Correção: um grupo por contexto
(`span`, `spanevent`, `resource`), protegida por `test_redacao_com_contexto_explicito` em
`app/tests/test_arquitetura.py`.
