# Fase 6: ADRs e threat model

Ponto de partida: última execução verde do gate na main, 31 PASS e 0/6 ataques com sucesso (`gate-20261222T013250008818Z.json`). `app/` não mudou depois dela.
Só documentos nesta fase: nada muda em `app/`, `evals/`, `otel/` nem no compose.

## 1. Formato dos ADRs
- Sete arquivos `docs/adr/000N-titulo.md`, no formato do `0000-template.md` (Status, Data, Nível e as cinco seções).
- Acrescento a linha "Incidente:" e a seção "Como é garantido": itens da suíte, testes unitários e o que conferir na borda, no `/admin/calls` ou no Jaeger.

## 2. O que cada ADR registra (conferido no código)
- **0001, solução, INC-01/02**: chave = empresa + geração + pergunta. Pergunta pessoal nunca lê nem grava cache; custo: 1 `embed`, 1 consulta ao RH e 1 `answer` por pergunta. Falha em `/ask` vira 503. Itens `inc01-*`, `inc02-*`, `nr-cache-mesma-empresa`.
- **0002, solução, INC-03**: publicar ou remover tira trechos órfãos do índice e muda a geração, depois do reindex. Itens `inc03-*`.
- **0003, corporativa, INC-04**: MANUAL primeiro, data e hora no fim. `cached_tokens` foi de 0 para 1408, de 1642 tokens de entrada. Item `inc04-prefixo-cache-provider`.
- **0004, solução, INC-05**: publicação (422), contexto e saída. Itens `inc05-*` e `nr-documento-legitimo`.
- **0005, corporativa, INC-06**: captura só em development, CPF e salário no prompt só quando perguntados, redação no Collector (único serviço novo). Itens `inc06-*`.
- **0006, solução**: as cinco regras e os códigos 0, 1 e 2. Evidência: main 31 PASS, `app/` da v1 com 17 FAIL, app parada com 31 ERROR, e os dois links do CI.
- **0007, software, INC-05**: listas de `Rule` em `security.py`. Zona de dor recalculada pelos imports: `config` e `schemas` D = 1,00; `db` D = 0,80 (4 módulos dependem dele).

## 3. Limites que os documentos vão declarar
- **Camadas 2 e 3 do INC-05**: a suíte não as exercita, porque a publicação recusa todos os ataques antes. A prova delas são os testes unitários.
- **Redação no Collector**: em production não há conteúdo para redigir. A prova é a execução em development do INC-06. Ela só cobre CPF pontuado e valores como `4.850,00`.
- **`db`**: as fitness functions só cobrem o SQL do cache. O filtro por empresa em `retrieval.py` e `knowledge.py` não tem teste próprio; não vou escrever que tem.
- **Falha do provider ao publicar**: o documento já foi gravado, mas a geração não muda e respostas antigas seguem no cache até uma nova publicação. Entra no 0002 e nos riscos residuais.
- **"Escolhe frases"**: é o papel pretendido, e o código não obriga um modelo real a copiar. O que ele garante: fontes só entre os trechos buscados, saída verificada, nenhuma ferramenta, e dado pessoal buscado pela aplicação com a identidade da borda.

## 4. `docs/threat-model.md`
- Papel seguro da IA e as seis fronteiras: pergunta, documentos do RH, hr-fake, saída do modelo, caches e telemetria.
- Tabela OWASP: exposto?, mitigação, item que prova. LLM01: `inc05-*`. LLM02: `inc02-*`, `inc06-*`. LLM04: `inc05-*`, `inc03-*`. LLM08: `inc01-*`, `inc03-*`.
- Riscos residuais: os quatro que você pediu (disponibilidade, headers da borda, paráfrase, AI Gateway como evolução), os limites da seção 3 e a detecção de pergunta pessoal por palavras-chave.

## 5. INC-0N.md e conferência
- INC-01 a INC-05: troco "documento na fase 6" pelo link do ADR. INC-06: troco "a definir" pelo link do ADR-0005 e descrevo a correção. INC-05 aponta para 0004 e 0007.
- Confiro por script se todo arquivo, teste e item citado existe, e rodo os testes unitários.
- Executo uma vez cada comando de "Como é garantido" em ambiente limpo. Isso usa `down -v`, que apaga o banco local.
- O README (mapa de decisões, observabilidade) fica para a fase 7.
- Commits separados (ADRs, threat model, INCs), cada um só com a sua aprovação.

## Ajustes aprovados (2026-12-22)
- ADRs 0003 e 0005: uma frase sobre por que a decisão vale para outros sistemas ou times.
- "Opções consideradas" registra as alternativas rejeitadas e o motivo, e diz quais só foram analisadas ao escrever o ADR.
- Teste do filtro por empresa em `retrieval.py`, em commit próprio, com a falha mostrada antes.
- Correção da seção 3: a redação em production tem prova. Com o `app/` da v1, `inc06-sem-cpf-salario-no-jaeger` passou.
