# Vereda RH: do incidente à arquitetura confiável

## Visão geral

Este repositório é a entrega do desafio "Do incidente à arquitetura confiável: IA em produção num assistente de RH" (MBA Full Cycle). O assistente de RH (FastAPI, Postgres com pgvector, cache de respostas, RAG e telemetria) tem seis incidentes abertos. Todos responderam `200`. O trabalho é reproduzir cada um, transformá-lo em teste, corrigir a arquitetura e impedir a volta com um gate local e no CI. O enunciado completo está no [repositório base](https://github.com/devfullcycle/desafio-arquitetura-era-ia-2#readme).

Estado atual: fase 3 (telemetria). O diagnóstico dos seis incidentes está em `docs/incidents/`. A suíte de avaliação está em `evals/`, com a baseline da aplicação recebida (tag `v1-baseline`). A telemetria passa pelo `otel-collector` (config em `otel/collector.yaml`), que redige CPF e salário antes do Jaeger. As correções dos outros incidentes vêm nas próximas fases.

Guia para agentes de IA que trabalham neste repositório: [CLAUDE.md](CLAUDE.md).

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

```bash
APP_ENV=development docker compose up -d --wait app   # sobe a app em development
docker compose up -d --wait app                       # volta a production
```

### Testes unitários

Em `app/tests/`, com `unittest` (biblioteca padrão). Rodam no container da app, porque o host não tem as dependências dela:

```bash
docker compose run --rm --no-deps -v "$PWD:/repo:ro" -w /repo/app -e PYTHONDONTWRITEBYTECODE=1 app python -m unittest discover -s tests -t .
```

- `test_arquitetura.py`: fitness functions (conteúdo no trace só via `telemetry.capture()`, app exportando só para o Collector, redação com contexto explícito, `APP_ENV` interpolado). Também roda no host: `cd app && python3 -m unittest tests.test_arquitetura`.
- `test_telemetria.py`: política de captura por ambiente.
- `test_prompt.py`: CPF e salário só entram no prompt quando perguntados.

Gate: a preencher na fase 5.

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

A preencher nas próximas fases.

## Gate e CI

A preencher nas próximas fases.

## Mapa de decisões

A preencher nas próximas fases.
