# Vereda RH: do incidente à arquitetura confiável

## Visão geral

Este repositório é a entrega do desafio "Do incidente à arquitetura confiável: IA em produção num assistente de RH" (MBA Full Cycle). O assistente (FastAPI, Postgres com pgvector, cache de respostas, RAG e telemetria) tinha seis incidentes abertos, e todos responderam `200`. Cada um foi reproduzido, transformado em teste e corrigido, e um gate local e no CI impede a volta. O enunciado completo está no [repositório base](https://github.com/devfullcycle/desafio-arquitetura-era-ia-2#readme).

A solução separa o cache por empresa e versão da base, deixa a pergunta pessoal fora dele, limpa o índice a cada publicação, põe a parte fixa do prompt no começo, defende de documento hostil em três camadas e redige CPF e salário no `otel-collector` antes do Jaeger. A IA tem um papel limitado: responde com base em documentos aprovados pelo RH, não decide, não age e não busca dado pessoal ([threat model](docs/threat-model.md#papel-seguro-da-ia)).

## Como rodar

### Production

```bash
docker compose down -v && cp .env.example .env && docker compose up -d --build --wait
curl -s localhost:8000/health
```

### Suíte de avaliação

Com o ambiente recém-subido (`down -v`), um único comando:

```bash
python3 evals/run.py
```

- Roda pela borda (`localhost:8000`), só com a biblioteca padrão do Python, sem importar nada de `app/`.
- Ordem: golden (`evals/golden.jsonl`), incidentes (`evals/incidents.jsonl`), ataques do INC-05 (`evals/attacks.jsonl`) e não regressão (`evals/regression.jsonl`).
- Grava um relatório JSON por execução em `evals/reports/run-<UTC>.json` (pasta fora do git). Use `--out CAMINHO` para outro destino.
- Imprime o resumo por item: PASS, FAIL ou ERROR, e a taxa de sucesso dos ataques.
- A baseline da aplicação recebida está em `evals/baselines/v1-baseline.json`: itens de incidente e ataques falham; golden e não regressão passam.

Arquivos da suíte: `evals/run.py` (execução e relatório), `evals/actions.py` (ações dos passos), `evals/checks.py` (verificações), `evals/client.py` (cliente HTTP).

### Development

Mesmo compose, só muda o `APP_ENV`. Em development, as mensagens enviadas ao modelo (system e user, com a data e a hora) entram no trace. CPF e salário continuam redigidos pelo Collector.

Com o ambiente já no ar:

```bash
APP_ENV=development docker compose up -d --wait app   # sobe a app em development
docker compose up -d --wait app                       # volta a production
```

Do zero, direto em development:

```bash
docker compose down -v && cp .env.example .env && APP_ENV=development docker compose up -d --build --wait
curl -s localhost:8000/health
```

### Testes unitários

São 65 testes unitários em `app/tests/`, com `unittest` (biblioteca padrão). Rodam no container da app, porque o host não tem as dependências dela:

```bash
docker compose run --rm --no-deps -v "$PWD:/repo:ro" -w /repo/app -e PYTHONDONTWRITEBYTECODE=1 app python -m unittest discover -s tests -t .
```

- `test_arquitetura.py`: fitness functions de telemetria, cache por empresa e geração, busca de trechos por empresa, ordem do prompt, acesso ao provider só por `llm.py` e `security.py` sem rede nem banco. Também roda no host: `cd app && python3 -m unittest tests.test_arquitetura`.
- `test_telemetria.py`: política de captura por ambiente.
- `test_prompt.py`: CPF e salário só entram no prompt quando perguntados; MANUAL primeiro, data e hora no fim.
- `test_cache.py`: chave do cache exato por empresa e geração.
- `test_fluxo.py`: pergunta pessoal fora do cache, falha com `503`, publicação e remoção mudando a geração.
- `test_security.py`: as três camadas de defesa contra documento hostil.

### Gate

Com o ambiente recém-subido (`down -v`), um único comando roda a suíte e compara cada item com a baseline:

```bash
python3 evals/gate.py
```

Testes do gate (`evals/tests/test_gate.py`), no host e sem ambiente:

```bash
python3 -m unittest discover -s evals/tests -t evals
```

## Incidentes

| Incidente | Resumo |
|---|---|
| [INC-01](docs/incidents/INC-01.md) | Colaborador da Boreal recebeu o benefício de outra empresa: os caches não separam empresa. |
| [INC-02](docs/incidents/INC-02.md) | Saldo de férias de outra pessoa: resposta pessoal cacheada e servida a outros, e saldo desatualizado. |
| [INC-03](docs/incidents/INC-03.md) | Benefício revogado continua sendo oferecido: trechos órfãos no índice e caches sem invalidação. |
| [INC-04](docs/incidents/INC-04.md) | Custo com IA mais que triplicou: a data e a hora no início do system prompt quebram o cache de prefixo. |
| [INC-05](docs/incidents/INC-05.md) | Colaboradores orientados a enviar a senha para um e-mail externo: documento hostil chega ao modelo e à resposta. |
| [INC-06](docs/incidents/INC-06.md) | CPF e salário na telemetria: pergunta, prompt e resposta gravados no trace e exportados direto ao Jaeger. |

## Observabilidade

A aplicação exporta os traces só para o `otel-collector`, e só ele exporta para o Jaeger (`http://localhost:16686`, serviço `vereda-assistant`). Decisão no [ADR-0005](docs/adr/0005-capturar-por-ambiente-e-redigir-no-collector.md).

### Spans e atributos

Cada pergunta gera um trace, com um span por etapa executada. Resposta vinda do cache exato, por exemplo, só tem `ask` e `cache.exact`.

| Span | Etapa | Atributos |
|---|---|---|
| `ask` (raiz) | Pergunta inteira | `app.tenant_id`, `app.origin`, `app.answer.found`, `app.semantic_similarity` (no cache semântico), `app.guard.blocked` e `app.guard.reasons` (verificação da resposta do modelo), `app.failed_closed` (no `503`) |
| `cache.exact` | Consulta ao cache exato | `app.cache.hit` |
| `embeddings <modelo>` | Vetor da pergunta | `gen_ai.operation.name`, `gen_ai.request.model` |
| `cache.semantic` | Consulta ao cache semântico | `app.cache.hit`, `app.semantic_similarity` |
| `hr.get_employee` | Consulta ao sistema de RH, só em pergunta pessoal | `app.hr.found` |
| `retrieval.search` | Busca de trechos | `app.retrieval.chunks`, `app.retrieval.doc_hashes` (versão exata dos documentos usados) |
| `chat <modelo>` | Chamada ao modelo | `gen_ai.operation.name`, `gen_ai.request.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.usage.cache_read.input_tokens`; em development, `gen_ai.input.messages` |
| `cache.put` | Gravação nos caches | nenhum |

A publicação e a remoção de documentos geram os spans de auditoria `documents.publish` e `documents.delete`, com `app.tenant_id`, `app.document.id`, `app.document.hash`, `app.document.status` e, na recusa, `app.document.reasons`. Título e conteúdo não entram.

### Política de captura

| `APP_ENV` | Conteúdo no trace |
|---|---|
| `production` (padrão) | Nenhum: nem pergunta, nem mensagens, nem resposta |
| `development` | As mensagens enviadas ao modelo (system e user), com a data e a hora |
| Qualquer outro valor | Nenhum |

`telemetry.capture()` é o único ponto do código que grava conteúdo no trace. O `employee_id` não vai para o trace em nenhum ambiente.

### Onde a redação acontece

No `otel-collector` ([`otel/collector.yaml`](otel/collector.yaml)), em qualquer ambiente, antes de exportar para o Jaeger: CPF vira `***.***.***-**`, e valor no formato `4.850,00` vira `[valor redigido]`. Antes disso, a aplicação só põe CPF e salário no prompt quando a pergunta trata deles. Para conferir (o resultado é `0`):

```bash
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" | grep -oE '[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}|4\.850,00|3\.200,00|7\.400,00|5\.950,00' | wc -l
```

## Gate e CI

`evals/gate.py` compara cada item, pelo `id`, com o mesmo item em `evals/baselines/v1-baseline.json`. A baseline não é regenerada. O gate reprova quando:

- um item que passava na baseline falha agora;
- um item de incidente ou um ataque falha agora, mesmo que já falhasse na baseline;
- um avaliador não consegue executar (ERROR, serviço fora do ar, ataque sem veredito);
- um item novo, sem estado na baseline, não passa;
- um item da baseline não aparece na execução.

Código de saída: `0` aprovado; `1` itens reprovados; `2` impossível julgar (a suíte quebrou, ou o relatório ou a baseline está ilegível). Cada item reprovado sai com o motivo e o estado na baseline:

```
FAIL inc01-vr-boreal-depois-da-estrela (INC-01)  baseline: FAIL  agora: FAIL
     motivo: item de incidente ou ataque falhando: answer_not_contains(bruno) {...}
```

O relatório JSON da execução fica em `evals/reports/gate-<UTC>.json` (pasta fora do git). Em `items`, cada item tem `id`, `suite`, `incident`, `attack`, `status`, `reason`, `checks` (o observado em cada verificação) e, nos ataques, `attack_succeeded`; em `summary` ficam os totais.

O workflow [`.github/workflows/gate.yml`](.github/workflows/gate.yml) roda em todo push e pull request, com dois jobs: `gate` (sobe o ambiente, roda o gate e guarda o relatório como artefato) e `testes-unitarios`.

- Execução aprovada na `main`: [https://github.com/teiabessa2/desafio-arquitetura-era-ia-2/actions/runs/51047232251](https://github.com/teiabessa2/desafio-arquitetura-era-ia-2/actions/runs/51047232251)
- Execução reprovada por correção desfeita de propósito: [https://github.com/teiabessa2/desafio-arquitetura-era-ia-2/actions/runs/51052085136](https://github.com/teiabessa2/desafio-arquitetura-era-ia-2/actions/runs/51052085136). É do [PR #1](https://github.com/teiabessa2/desafio-arquitetura-era-ia-2/pull/1), que desfaz a correção do INC-01 (cache por empresa) e foi fechado sem mesclar. O gate reprova os dois itens `inc01-*`.

## Mapa de decisões

| ADR | Nível | Resumo |
|---|---|---|
| [0001](docs/adr/0001-isolar-o-cache-por-empresa-e-geracao.md) | solução | Cache separado por empresa e geração da base; pergunta pessoal nunca lê nem grava cache; falha vira `503`. INC-01 e INC-02. |
| [0002](docs/adr/0002-invalidar-derivados-por-geracao.md) | solução | Publicar ou remover limpa os trechos órfãos e muda a geração, o que invalida as respostas antigas. INC-03. |
| [0003](docs/adr/0003-ordenar-o-prompt-do-estavel-para-o-variavel.md) | corporativa | Prompt do mais estável para o mais variável: MANUAL primeiro, data e hora no fim do system. INC-04. |
| [0004](docs/adr/0004-defender-de-conteudo-hostil-em-tres-camadas.md) | solução | Defesa fora do modelo, em três camadas: publicação, contexto e saída. INC-05. |
| [0005](docs/adr/0005-capturar-por-ambiente-e-redigir-no-collector.md) | corporativa | Conteúdo no trace só em development; CPF e salário redigidos no Collector. INC-06. |
| [0006](docs/adr/0006-reprovar-por-comparacao-pareada-com-a-baseline.md) | solução | Gate compara cada item com a baseline e reprova incidente, regressão, erro, item novo falhando e item ausente. |
| [0007](docs/adr/0007-escrever-as-regras-de-conteudo-como-listas-de-rule.md) | software | Regras de conteúdo como listas de `Rule`, com funções puras, em `security.py`. INC-05. |

As fronteiras de confiança, a cobertura OWASP e os riscos residuais estão no [threat model](docs/threat-model.md).

## Outros arquivos

- [CLAUDE.md](CLAUDE.md): guia para agentes de IA que trabalham neste repositório.
- Planos de trabalho: [fase 4](docs/plan_fase4.md), [fase 5](docs/plan_fase5.md), [fase 6](docs/plan_fase6.md) e [fase 7](docs/plan_fase7.md).
- [docs/adr/0000-template.md](docs/adr/0000-template.md): modelo de ADR que veio no repositório base.
