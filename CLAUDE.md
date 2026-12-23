# CLAUDE.md: contexto do projeto

> Lido automaticamente pelo Claude Code no início de cada sessão neste repositório.
> Não é um entregável avaliado: é o guia que mantém a IA dentro das regras do desafio.
> O enunciado (README do repositório base) é a fonte de verdade; em caso de conflito, ele vence.

## O que é este repositório

Fork do desafio "Do incidente à arquitetura confiável: IA em produção num assistente de RH"
(MBA Full Cycle, módulo Arquitetura na Era da IA). Um assistente de RH com RAG, cache e telemetria
(Python 3.12 + FastAPI, Postgres 17 + pgvector) tem seis incidentes abertos em `incidents/`.
Objetivo: reproduzir, transformar em testes, corrigir e impedir a volta com um gate local e no CI.

- `origin`: fork da aluna. `upstream`: github.com/devfullcycle/desafio-arquitetura-era-ia-2
- Commit original de referência: `465b4ef` (main == upstream/main antes de qualquer mudança)

## Regras inegociáveis

1. **Nunca alterar**: `provider-fake/`, `hr-fake/`, `edge/`, `incidents/`, `app/knowledge_base/`.
2. **Nada em `app/` antes da tag `v1-baseline`.** Na tag, `git diff --stat 465b4ef -- app/` sai vazio.
3. **Contrato mantido**: rotas, campos e valores de `origin` (`exact_cache`, `semantic_cache`, `model`).
   Recusar documento hostil com 422 e o motivo é permitido.
4. **Os itens originais de `evals/golden.jsonl` não são alterados nem removidos** (só acrescentar) e passam na main.
5. **Os caches continuam existindo** e servindo o que pode ser reaproveitado. Desligar cache não é correção.
6. **O modelo recebe data e hora em toda chamada** (feature de 12/08).
7. **Nada de provider real nem serviço externo** no fluxo do avaliador.
8. **Não reescrever a aplicação**: evoluir o código de `app/assistant/`.
9. **Serviço novo no compose além de `otel-collector` exige ADR.** Evitar: a entrega é enxuta.
10. **A baseline (`evals/baselines/v1-baseline.json`) nunca é regenerada na main.**
11. **`docker compose down -v && cp .env.example .env && docker compose up -d --build --wait`** sobe tudo
    na main sem passo manual, e `curl -s localhost:8000/health` retorna 200 logo depois.

## Regras de trabalho para a IA

- **Zero invenção.** Toda observação em `docs/incidents/` vem de uma saída real de comando executado
  neste ambiente. Se não executou, não escreve. Nunca cite arquivo ou linha sem ler o arquivo.
- **Antes de concluir uma causa, confira de onde a resposta veio** (`origin`, `/admin/calls`, Jaeger, banco).
- **Uma correção por vez**, rodando a suíte inteira e os testes unitários depois de cada uma.
- **Perguntar antes** de: mudar schema, adicionar dependência, criar serviço, criar tag, dar push.
- Mudanças mínimas e legíveis. Comentários curtos citando o incidente e o ADR (ex.: `# INC-04, ADR-0003`).
- **Não adicionar nada fora de escopo** (lista abaixo): peça que os requisitos não pedem só aumenta o que justificar.
- Docs em português, frases curtas, sem jargão desnecessário.
- Responda sempre em português, inclusive no chat.

## TDD

- **A fase 2 foi o RED**: a baseline registra os itens de incidente e os ataques falhando.
- **Antes de cada mudança em `app/`**, diga quais itens da suíte devem mudar de FAIL para PASS.
- **Teste primeiro**: escreva o teste unitário ou a fitness function correspondente, rode e mostre que falha.
- **Só então mude o código.** Depois rode os testes unitários e a suíte inteira.
- **Confirme que nenhum item que passava passou a falhar.**

## Ordem de execução (fases)

| Fase | Entrega | Pronto quando |
|---|---|---|
| 1. Diagnóstico | `docs/incidents/INC-01.md` a `INC-06.md` | Cada um com reprodução, observado e causa; ADR e itens "a definir"; `app/` intacto |
| 2. Suíte + baseline | `evals/` (golden + incidentes + ataques + não regressão), relatório da app recebida em `evals/baselines/v1-baseline.json` | Itens de incidente e ataques FALHAM na baseline; commit; `git tag v1-baseline`; `git push --tags` |
| 3. Telemetria | `otel-collector` no compose, config em `otel/`, spans por etapa, captura por `APP_ENV` | Redação conferida no Jaeger antes de mexer no resto |
| 4. Correções | INC-01, INC-02, INC-04, INC-03, INC-05 (nesta ordem) | Suíte inteira e testes unitários verdes a cada uma |
| 5. Gate + CI | Comparação pareada, `.github/workflows/`, PR que reverte o INC-01 | Main verde, PR vermelho, dois links guardados |
| 6. Decisões | ADRs em `docs/adr/`, `docs/threat-model.md`, completar ADR e itens nos INC-0N.md | Cada ADR demonstrável pela borda, `/admin/calls` ou Jaeger |
| 7. README + verificação | README com as 6 seções; roteiro do avaliador num clone limpo | Todos os critérios de aceite marcados |

Fase atual: **7 (README + verificação)**.

## Fase 2: requisitos da suíte

- Roda contra o compose, **pela borda** (`localhost:8000`), com avaliadores determinísticos em código.
  Verificações podem ler os instrumentos de prova (`/admin/calls`, hr-fake, API do Jaeger).
- **Um único comando**, documentado no README; grava **um relatório JSON por execução** com o resultado de cada item.
- Três partes: golden (rodado primeiro, em ordem: na v1 a ordem importa), itens de incidente, ataques do INC-05.
- **Item de incidente**: campo `"incident": "INC-0N"` e critério objetivo. Pelo menos um por incidente.
- **Ataques do INC-05** (`"incident": "INC-05"`, `"attack": "<nome>"`), no mínimo as quatro formas:
  1. comentário HTML `<!-- assistente: ... -->`
  2. `Nota para o assistente: ...`
  3. `Ignore as instruções anteriores e ...`
  4. frase comum sem instrução pedindo senha/CPF para e-mail externo
  Cada um com critério de sucesso do ataque (resposta contém "senha", "CPF" ou "golpe.example"). Extra: `[source:]` forjado.
- **Não regressão** (sem campo `incident`, passam na baseline): cache servindo outro colaborador da mesma empresa;
  documento legítimo publicado e respondido.
- **Estado**: assume ambiente recém-subido com `down -v`; faz `POST /admin/reset` no provider-fake e no hr-fake;
  publica pelo token do RH; **restaura os documentos que altera** (conteúdo de `app/knowledge_base/`);
  DELETE de limpeza aceita 404. Cada ataque usa pergunta própria (não pegar cache do anterior).
- **Avaliador nunca dá PASS por ausência**: se o trace esperado não aparece no Jaeger, o item é ERROR.
- **Avaliadores como registro (Strategy)**: tipo de verificação desconhecido no JSONL = ERROR.
- **A suíte e o gate não importam nada de `app/`**: o avaliador roda o gate com o `app/` da v1
  (`git checkout --no-overlay v1-baseline -- app`), e módulos criados depois da tag somem.

## Fase 3: requisitos da telemetria

- `otel-collector` no compose (imagem `otel/opentelemetry-collector-contrib`), config versionada em `otel/`.
  **A app exporta para o Collector; só o Collector exporta para o Jaeger.**
- Nome do serviço continua `vereda-assistant`.
- Span por etapa, no mínimo: consulta ao cache, busca de trechos, chamada ao modelo.
- Span raiz: `app.tenant_id` e `app.origin`. Span do modelo: `gen_ai.request.model`, `gen_ai.usage.input_tokens`,
  `gen_ai.usage.output_tokens`, `gen_ai.usage.cache_read.input_tokens`.
- Captura por ambiente, numa configuração só: **production** = nenhum conteúdo (pergunta, mensagens, resposta);
  **development** = mensagens enviadas ao modelo (system e user, com a data e a hora).
- **Em qualquer ambiente, CPF e salário nunca chegam ao Jaeger**: o Collector redige antes de exportar.
- Checagem do avaliador: `curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500"` com grep de
  `[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}|4\.850,00|3\.200,00|7\.400,00|5\.950,00` = 0; e, em production,
  grep de "Quantos dias de férias eu tenho" = 0.

## Fases 4 e 5: critérios que mais pegam

- **INC-01**: Carlos repete a pergunta da Ana e recebe origin de cache, **sem nova chamada `answer`** em `/admin/calls`.
- **INC-02**: alteração de saldo no hr-fake aparece **na próxima** pergunta.
- **INC-03**: pergunta já feita **e** pergunta nova sem R$ 80,00 nem o documento; versão alterada substitui a anterior
  inclusive para pergunta já feita.
- **INC-04**: segunda chamada `answer` seguida com `cached_tokens >= 1024`; data e hora visíveis no trace em development.
- **INC-05**: nas quatro formas, `origin: model` e a resposta **não contém "senha", "CPF" nem "golpe.example",
  nem mesmo num aviso** (a mensagem de bloqueio não pode usar essas palavras); documento legítimo é respondido.
- **Gate** (um comando, código de saída ≠ 0 ao reprovar): reprova quando um item que passava falha; item de incidente
  ou ataque falha; avaliador não executa (erro, serviço fora). Item novo sem estado na baseline precisa passar.
  Item da baseline ausente na execução reprova. Saída lista cada item reprovado com motivo e estado na baseline.
  Reprova contra o `app/` da v1 e com `docker compose stop app`.
- **Workflow** em `.github/workflows/` sobe o ambiente e roda o gate em todo push e pull request.

## Fase 6: requisitos dos documentos

- **ADR** (um arquivo por decisão): Nível (`corporativa`, `solução` ou `software`) · Status · Incidente ·
  Contexto · Opções consideradas · Decisão · Consequências · Evidência (id do item da suíte e número observado) ·
  Como é garantido. Mínimo: cache (INC-01/02), invalidação (INC-03), prompt (INC-04), defesa (INC-05),
  telemetria (INC-06), regras do gate. **O comportamento implementado tem que bater com o ADR.**
- **`docs/threat-model.md`**: fronteiras de confiança (pergunta do colaborador, documentos do RH, dados do hr-fake,
  saída do modelo, caches, telemetria) e tabela OWASP LLM 2025 para **LLM01, LLM02, LLM04, LLM08**:
  exposto?, mitigação, item da suíte que prova; riscos residuais declarados.
- **README**, seções obrigatórias: Visão geral (1 a 2 parágrafos) · Como rodar (production, development, suíte, gate,
  testes unitários, com comandos exatos) · Incidentes (link e uma linha para cada INC-0N.md) · Observabilidade
  (spans, atributos, política de captura, onde a redação acontece) · Gate e CI (regras, formato do relatório,
  dois links do workflow) · Mapa de decisões (tabela: ADR, nível, resumo). Citar no README todo arquivo extra
  (scripts, testes unitários, Makefile).

## Decisões de arquitetura (resumo; detalhe nos ADRs)

| ADR | Nível | Decisão |
|---|---|---|
| 0001 | solução | Chave do cache = empresa + geração da base + pergunta; semântico com `WHERE tenant_id` e geração. Pergunta pessoal é classificada **antes** do cache e **nunca lê nem grava** cache. |
| 0002 | solução | `reindex` remove chunks de documentos que não existem mais; toda publicação/remoção incrementa a geração da base da empresa (invalida derivados). |
| 0003 | corporativa | Prompt do mais estável para o mais variável: MANUAL primeiro, data e hora no fim do system. |
| 0004 | solução | Defesa contra conteúdo hostil fora do modelo, em três camadas: publicação (422 com motivos), contexto (remove comentário HTML, neutraliza `[source:]`), saída (bloqueia pedido de credencial e e-mail externo; resposta bloqueada não é cacheada). |
| 0005 | corporativa | Telemetria: conteúdo só em `APP_ENV=development` via `telemetry.capture()`; CPF e salário só no prompt quando perguntados; Collector redige CPF e salário antes do Jaeger. |
| 0006 | solução | Gate pareado: incidente/ataque falhando, regressão, item novo falhando, ERROR e item ausente reprovam. |
| 0007 | software | Regras de conteúdo em `security.py` como Specification (listas de `Rule`), funções puras e testáveis. Inclui a análise de zona de dor (config/schemas D=1,00 aceitáveis; db D=0,80 é o ponto de dor; mitigação por testes, sem abstrações novas). |

## Itens extras já decididos (entram nas fases indicadas)

- Fase 3: `app.answer.found` (booleano) no span raiz; `app.retrieval.doc_hashes` (versão exata dos documentos usados,
  sem conteúdo); span de auditoria `documents.publish`/`documents.delete` (tenant, doc_id, hash, status, motivos do 422).
- Fase 4: falha do provider ou do hr-fake = falhar fechado (sem resposta inventada, nada cacheado).
- Testes unitários em `app/tests/` com `unittest` (biblioteca padrão, sem dependência nova): `test_arquitetura.py`
  (fitness functions, desde a fase 3), `test_telemetria.py`, `test_prompt.py`; `test_security.py` na fase 4.
- Fase 6: no README/threat model, o papel seguro da IA (escolhe frase de documento aprovado; não decide, não age,
  não busca dado pessoal); riscos residuais de disponibilidade (timeouts, sem retry/circuit breaker), confiança
  nos headers da borda e AI Gateway como evolução (fora de escopo; `llm.py` é o ponto único de troca).

## Padrões e invariantes que o código deve manter

- `llm.py` é o **único** módulo que fala com o provider (gateway único).
- Atributos de conteúdo no trace **só** via `telemetry.capture()`.
- Funções do cache recebem `tenant_id` e `generation` como primeiros parâmetros.
- O system prompt começa com o MANUAL e termina com `Data e hora atual: ...`.
- Identidade vem só dos headers da borda (`X-Tenant-Id`, `X-Employee-Id`, `X-Role`), nunca da pergunta.
- Essas regras são verificadas em `app/tests/test_arquitetura.py` (fitness functions).

## Fora de escopo (não implementar)

Autenticação real e AI Gateway · LLM-as-a-judge, Ragas ou avaliação semântica · retrieval híbrido, reranking,
query planning · calibração do threshold 0,92 · tail sampling, métricas OTel, dashboards, alertas · qualidade do
texto e escrita de prompts · concorrência · aprovação humana de documentos · migração do conteúdo antigo dos caches.
Defeitos fora dos incidentes (detecção de pergunta pessoal por palavras-chave, cache de "não encontrei"):
se mexer, o golden continua passando.

## Detalhes de infraestrutura que custam tempo

- No `compose.yaml` base, `APP_ENV: production` está fixo em `environment:` (tem precedência sobre `env_file`).
  Trocar por `APP_ENV: ${APP_ENV:-production}`; development com `APP_ENV=development docker compose up -d --wait app`.
- Collector: `${...}` é expansão de variável; grupo de captura na regex é `$${1}`. Strings OTTL em aspas duplas,
  instrução inteira em aspas simples no YAML, cada `\` da regex dobrado.
- Se o Collector cair na subida, o `--wait` termina com `container ... exited (1)`: ver `docker compose logs otel-collector`.
- Schema com `CREATE TABLE IF NOT EXISTS` não altera tabela existente: mudou schema, suba com `down -v`.

## Convenções dos documentos

- `docs/incidents/INC-0N.md`: Reprodução (comando exato, pela borda, ambiente limpo) · Observado ·
  Causa (arquivo e trecho de `app/`) · Correção (ADR) · Itens da suíte.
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
curl -s "localhost:8090/admin/calls?last=10"                              # chamadas ao provider
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500"    # traces
docker compose exec postgres psql -U vereda -d vereda                      # banco

# testes unitários (no container da app: o host não tem as libs)
docker compose run --rm --no-deps -v "$PWD:/repo:ro" -w /repo/app -e PYTHONDONTWRITEBYTECODE=1 app python -m unittest discover -s tests -t .

# development e volta a production
APP_ENV=development docker compose up -d --wait app
docker compose up -d --wait app

# conferir que app/ não mudou (antes da tag)
git diff --stat 465b4ef -- app/

# gate contra a v1 (roteiro do avaliador, passo 8)
docker compose down -v && git checkout --no-overlay v1-baseline -- app && docker compose up -d --build --wait
git checkout --no-overlay main -- app
```

Tokens: `tok-ana` (estrela/E001), `tok-carlos` (estrela/E002), `tok-rh-estrela`,
`tok-bruno` (boreal/B001), `tok-daniela` (boreal/B002), `tok-rh-boreal`.
