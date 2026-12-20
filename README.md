# Vereda RH: do incidente à arquitetura confiável

## Visão geral

Este repositório é a entrega do desafio "Do incidente à arquitetura confiável: IA em produção num assistente de RH" (MBA Full Cycle). O assistente de RH (FastAPI, Postgres com pgvector, cache de respostas, RAG e telemetria) tem seis incidentes abertos. Todos responderam `200`. O trabalho é reproduzir cada um, transformá-lo em teste, corrigir a arquitetura e impedir a volta com um gate local e no CI. O enunciado completo está no [repositório base](https://github.com/devfullcycle/desafio-arquitetura-era-ia-2#readme).

Estado atual: fase 2. O diagnóstico dos seis incidentes está em `docs/incidents/`. A suíte de avaliação está em `evals/`, com a baseline da aplicação recebida. O código de `app/` ainda é o original: as correções vêm nas próximas fases.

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

Development, gate e testes unitários: a preencher nas próximas fases.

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
