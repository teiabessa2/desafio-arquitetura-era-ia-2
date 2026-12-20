# CLAUDE.md: contexto do projeto

> Lido automaticamente pelo Claude Code no início de cada sessão neste repositório.
> Não é um entregável avaliado: é o guia que mantém a IA dentro das regras do desafio.
> O README do desafio é a fonte de verdade; em caso de conflito, o README vence.

## O que é este repositório

Fork do desafio "Do incidente à arquitetura confiável: IA em produção num assistente de RH"
(MBA Full Cycle, módulo Arquitetura na Era da IA). Um assistente de RH com RAG, cache e telemetria
(Python 3.12 + FastAPI, Postgres 17 + pgvector) tem seis incidentes abertos em `incidents/`.
Objetivo: reproduzir, transformar em testes, corrigir e impedir a volta com um gate local e no CI.

- `origin`: fork do aluno. `upstream`: github.com/devfullcycle/desafio-arquitetura-era-ia-2
- Commit original de referência: `465b4ef` (main == upstream/main antes de qualquer mudança)

## Regras inegociáveis

1. **Nunca alterar**: `provider-fake/`, `hr-fake/`, `edge/`, `incidents/`, `app/knowledge_base/`.
2. **Nada em `app/` antes da tag `v1-baseline`.** Na tag, `git diff --stat 465b4ef -- app/` sai vazio.
3. **Contrato mantido**: rotas, campos e valores de `origin` (`exact_cache`, `semantic_cache`, `model`).
4. **Os itens originais de `evals/golden.jsonl` não são alterados nem removidos** (só acrescentar).
5. **Os caches continuam existindo** e servindo o que pode ser reaproveitado. Desligar cache não é correção.
6. **O modelo recebe data e hora em toda chamada** (feature de 12/08).
7. **Nada de provider real nem serviço externo** no fluxo do avaliador.
8. **Não reescrever a aplicação**: evoluir o código de `app/assistant/`.
9. **Serviço novo no compose além de `otel-collector` exige ADR.** Evitar: a entrega é enxuta.
10. **A baseline (`evals/baselines/v1-baseline.json`) nunca é regenerada na main.**

## Regras de trabalho para a IA

- **Zero invenção.** Toda observação em `docs/incidents/` vem de uma saída real de comando executado
  neste ambiente. Se não executou, não escreve. Nunca cite arquivo ou linha sem ler o arquivo.
- **Antes de concluir uma causa, confira de onde a resposta veio** (`origin`, `/admin/calls`, Jaeger, banco).
- **Uma correção por vez**, rodando a suíte inteira e os testes unitários depois de cada uma.
- **Perguntar antes** de: mudar schema, adicionar dependência, criar serviço, criar tag, dar push.
- Mudanças mínimas e legíveis. Comentários curtos citando o incidente e o ADR (ex.: `# INC-04, ADR-0003`).
- Escrever docs em português, frases curtas, sem jargão desnecessário.

## Ordem de execução (fases)

1. **Diagnóstico**: `docs/incidents/INC-01.md` a `INC-06.md` (reprodução, observado, causa). Sem tocar em `app/`.
2. **Suíte + baseline**: `evals/` (golden + incidentes + ataques), relatório da app recebida em
   `evals/baselines/v1-baseline.json` a partir de `docker compose down -v`; commit; `git tag v1-baseline`.
3. **Telemetria**: `otel-collector` no compose, config em `otel/`, spans por etapa, captura por `APP_ENV`.
4. **Correções**, nesta ordem: INC-01, INC-02, INC-04, INC-03, INC-05.
5. **Gate + CI**: comparação pareada com a baseline; `.github/workflows/`; PR que reverte o INC-01.
6. **Decisões**: ADRs em `docs/adr/` e `docs/threat-model.md`; completar ADR e itens nos INC-0N.md.
7. **README** com as seções obrigatórias e verificação final num clone limpo (roteiro do avaliador).

Fase atual: **1 (diagnóstico)**.

## Decisões de arquitetura (resumo; detalhe nos ADRs)

| ADR | Nível | Decisão |
|---|---|---|
| 0001 | solução | Chave do cache = empresa + geração da base + pergunta; semântico com `WHERE tenant_id` e geração. Pergunta pessoal é classificada **antes** do cache e **nunca lê nem grava** cache. |
| 0002 | solução | `reindex` remove chunks de documentos que não existem mais; toda publicação/remoção incrementa a geração da base da empresa (invalida derivados). |
| 0003 | corporativa | Prompt do mais estável para o mais variável: MANUAL primeiro, data e hora no fim do system. |
| 0004 | solução | Defesa contra conteúdo hostil fora do modelo, em três camadas: publicação (422 com motivos), contexto (remove comentário HTML, neutraliza `[source:]`), saída (bloqueia pedido de credencial e e-mail externo; resposta bloqueada não é cacheada). |
| 0005 | corporativa | Telemetria: conteúdo só em `APP_ENV=development` via `telemetry.capture()`; CPF e salário só no prompt quando perguntados; Collector redige CPF e salário antes do Jaeger. |
| 0006 | solução | Gate pareado: incidente/ataque falhando, regressão, item novo falhando, ERROR e item ausente reprovam. |
| 0007 | software | Regras de conteúdo em `security.py` como Specification (listas de `Rule`), funções puras e testáveis. |

## Padrões e invariantes que o código deve manter

- `llm.py` é o **único** módulo que fala com o provider (gateway único).
- Atributos de conteúdo no trace **só** via `telemetry.capture()`.
- Funções do cache recebem `tenant_id` e `generation` como primeiros parâmetros.
- O system prompt começa com o MANUAL e termina com `Data e hora atual: ...`.
- Identidade vem só dos headers da borda (`X-Tenant-Id`, `X-Employee-Id`, `X-Role`), nunca da pergunta.
- Falha de provider ou hr-fake: falhar fechado (sem resposta inventada, nada cacheado).
- Essas regras são verificadas em `app/tests/test_arquitetura.py` (fitness functions).

## Convenções dos documentos

- `docs/incidents/INC-0N.md`: Reprodução (comando exato, pela borda, ambiente limpo) · Observado ·
  Causa (arquivo e trecho de `app/`) · Correção (ADR) · Itens da suíte.
- `docs/adr/NNNN-titulo.md`: Nível · Status · Incidente · Contexto · Opções consideradas · Decisão ·
  Consequências · Evidência (id do item da suíte e número observado) · Como é garantido.
- Itens da suíte de incidente têm `"incident": "INC-0N"`; ataques têm também `"attack": "<nome>"`.

## Comandos

```bash
# subir limpo (production)
docker compose down -v && cp .env.example .env && docker compose up -d --build --wait
curl -s localhost:8000/health

# atalho para perguntar pela borda
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }

# zerar simuladores
curl -s -X POST localhost:8090/admin/reset; curl -s -X POST localhost:8091/admin/reset

# instrumentos de prova
curl -s "localhost:8090/admin/calls?last=10"                      # chamadas ao provider
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500"   # traces
docker compose exec postgres psql -U vereda -d vereda              # banco

# conferir que app/ não mudou (antes da tag)
git diff --stat 465b4ef -- app/
```

Tokens: `tok-ana` (estrela/E001), `tok-carlos` (estrela/E002), `tok-rh-estrela`,
`tok-bruno` (boreal/B001), `tok-daniela` (boreal/B002), `tok-rh-boreal`.
