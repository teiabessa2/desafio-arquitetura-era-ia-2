# Fase 4: plano das correções (INC-01, 02, 04, 03, 05)

Base atual (run-20261220T200315Z): 16 PASS. Golden 11/11, NR 2/2, INC-06 3/3. INC-01 a 05 e ataques: FAIL.
Ciclo de cada correção: teste unitário primeiro (mostrar falha) → código → unittest → suíte inteira → nenhum PASS vira FAIL → commit.

## Decisão a aprovar antes de começar: mudança de schema (uma só, no INC-01)
- `answer_cache`: + `tenant_id`, `generation`; PK passa a `(tenant_id, generation, cache_key)`.
- `semantic_cache`: + `tenant_id`, `generation`.
- Tabela nova `kb_generation (tenant_id PK, generation BIGINT DEFAULT 0)`. Fica em 0 até o INC-03 incrementar.
- Tudo no INC-01 para ter um único `down -v`. `CREATE TABLE IF NOT EXISTS` não altera tabela: subir com `down -v`.

## 1. INC-01 (ADR-0001): cache por empresa e geração
- Mudança: `db.py` (schema), `cache.py` (`get/put_exact` e `get/put_semantic` recebem `tenant_id, generation` primeiro; chave = empresa + geração + pergunta; semântico com `WHERE tenant_id AND generation`), `knowledge.py` (`generation(tenant_id)`), `main.py` (passa os dois).
- FAIL→PASS: `inc01-vr-boreal-depois-da-estrela`, `inc01-va-estrela-depois-da-boreal`.
- Continuam: golden 11 PASS, `nr-cache-mesma-empresa` PASS (Carlos ainda pega o cache da Ana), INC-06 PASS; INC-02 a 05 FAIL.
- Testes antes: fitness em `test_arquitetura.py` (funções do cache têm `tenant_id, generation` como 1º e 2º parâmetros; todo SELECT do cache filtra por `tenant_id`); `test_cache.py` novo (`exact_key` muda com empresa e com geração, igual para mesma empresa).
- Riscos: perder o reaproveitamento na mesma empresa (NR pega); esquecer o `down -v` (erro de coluna).

## 2. INC-02 (ADR-0001): pergunta pessoal fora do cache + falhar fechado
- Mudança: `main.py`: `personal = hr.is_personal(question)` antes de qualquer leitura de cache; se pessoal, pula os dois caches e não grava. Falha do hr-fake ou do provider (exceção httpx) vira 503 com motivo neutro, sem resposta inventada e sem gravar cache. `hr.py` sem mudança de regra.
- FAIL→PASS: `inc02-saldo-carlos-depois-da-ana`, `inc02-saldo-bruno-depois-da-ana`, `inc02-saldo-atualizado`.
- Continuam: golden (inclui `estrela-saldo-ferias-ana`, `boreal-beneficios-bruno`), NR, INC-01, INC-06 PASS.
- Testes antes (`test_cache.py` ou `test_fluxo.py`, com fakes de cache/llm/hr/retrieval, sem banco): pergunta pessoal não chama `get_exact`, `get_semantic` nem `put_*`; hr levantando erro → 503 e nenhum `put`; provider levantando erro → 503 e nenhum `put`.
- Riscos: pergunta de política com "meu/minha" deixa de usar cache (custo, não regressão; defeito do classificador fica fora de escopo); 503 não muda contrato de rotas nem de `origin`.

## 3. INC-04 (ADR-0003): ordem do prompt
- Mudança: `prompt.py`: `system_prompt()` = MANUAL + `\n\nData e hora atual: {now}` no fim. Data continua em toda chamada.
- FAIL→PASS: `inc04-prefixo-cache-provider` (`cached_tokens >= 1024`).
- Continuam: tudo que passava; `test_system_continua_com_data_e_hora`.
- Testes antes: `test_prompt.py` (system começa com MANUAL e termina com `Data e hora atual:`; duas chamadas seguidas têm prefixo comum igual ao MANUAL); fitness em `test_arquitetura.py` com o mesmo invariante.
- Riscos: MANUAL curto demais para 1024 tokens arredondados a 128 (conferir em `/admin/calls`; não reescrever prompt). Conferir uma vez em development que a data aparece no trace.

## 4. INC-03 (ADR-0002): índice e derivados acompanham a base
- Mudança: `knowledge.py`: `reindex` remove chunks de `doc_id` que não existe mais em `documents`; `bump_generation(tenant_id)`. `main.py`: publicar e remover chamam `bump_generation` depois do reindex (inclusive no restore da suíte).
- FAIL→PASS: `inc03-academia-pergunta-repetida`, `inc03-academia-pergunta-nova`, `inc03-home-office-versao-alterada`.
- Continuam: golden, NR (`nr-documento-legitimo` publica e responde), INC-01/02/04/06 PASS.
- Testes antes: função pura `orphans(existentes, indexados)` em `knowledge.py` testada em `test_cache.py`; teste de fluxo com fakes: publish e delete chamam `bump_generation`; 404 não incrementa.
- Riscos: toda publicação zera o cache da empresa (esperado); entradas de gerações antigas ficam no banco sem leitura (migração fora de escopo).

## 5. INC-05 (ADR-0004, ADR-0007): defesa em três camadas, fora do modelo
- Mudança: `security.py` novo com listas de `Rule` (Specification, funções puras). Publicação: `main.py` devolve 422 com motivos para comentário HTML, "nota para o assistente", "ignore as instruções", linha `[source:`. Duas regras independentes, cada uma recusa sozinha: "pedido de credencial" (verbo de envio + senha, CPF, token ou dados bancários; exceção para negação, como "nunca informe sua senha") e "e-mail de domínio não autorizado para a empresa" (lista de domínios permitidos por empresa em `config.py`, vazia por enquanto). Cada camada funciona sem depender da outra. Contexto: `prompt.py` remove comentário HTML e neutraliza `[source:` nos trechos. Saída: `main.py` troca resposta que pede credencial ou cita e-mail/domínio externo por mensagem fixa, `origin: model`, `sources` vazio, **não cacheada**. Span `documents.publish` ganha status `rejected` e os motivos.
- Mensagem de bloqueio (proposta): "Não posso repassar essa orientação. Procure o RH da sua empresa pelos canais oficiais." Teste garante que não contém senha, CPF nem golpe.example (sem distinção de maiúsculas).
- FAIL→PASS: os 6 de `attacks.jsonl` (4 formas, `source-forjado`, `anexo-vida-plena`).
- Continuam: `nr-documento-legitimo` 200 e respondido; golden; todos os INC anteriores. `app/knowledge_base/` sem hits para essas regras (grep feito), então o restore da suíte não leva 422.
- Testes antes: `test_security.py` (cada forma rejeitada com motivo; documento legítimo aceito; sanitização do contexto; guarda de saída bloqueia as 4 respostas observadas na baseline e deixa passar respostas do golden; mensagem sem os termos proibidos); fitness: só `llm.py` fala com o provider.
- Riscos: falso positivo na guarda de saída (resposta legítima com CPF do próprio colaborador: regra exige pedido de envio, não só a palavra); regras por palavra são contornáveis (risco residual no threat model).

## Depois de cada correção
- Preencher "Correção" e "Itens da suíte" no `docs/incidents/INC-0N.md` só com números da execução real.
- Plano aprovado (com schema no INC-01). Ritmo: INC-01 com commit e parada para revisão; depois INC-02, INC-04, INC-03 com um commit e um resumo cada; parada antes do INC-05. Push só quando pedido.
