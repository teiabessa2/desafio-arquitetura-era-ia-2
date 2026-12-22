# 0001. Isolar o cache por empresa e geração, e deixar a pergunta pessoal fora dele

- Status: aceita
- Data: 2026-12-22
- Nível: solução
- Incidente: [INC-01](../incidents/INC-01.md) e [INC-02](../incidents/INC-02.md)

## Contexto

Na aplicação recebida, a chave dos dois caches era só a pergunta, e a consulta ao cache vinha antes de tudo.

- INC-01: quem perguntava primeiro definia a resposta para todas as empresas. Bruno, da Boreal, recebeu os R$ 35,00 do vale-refeição da Estrela.
- INC-02: a resposta com o saldo de férias de uma pessoa era gravada e servida às outras. Carlos recebeu "18 dias", o saldo da Ana; o dele era 7. O saldo alterado no sistema de RH também não aparecia.

Restrições: os caches continuam existindo e servindo o que pode ser reaproveitado, e o contrato de `/ask` não muda.

## Opções consideradas

1. **Desligar o cache.** Rejeitada no diagnóstico do INC-01. Toda pergunta repetida voltaria a ser uma chamada paga ao modelo, o tipo de custo de que trata o INC-04.
2. **Guardar a resposta pessoal com TTL curto.** Rejeitada. Reduz a janela, não elimina o vazamento: dentro do TTL, outra pessoa ainda recebe o saldo errado, e um saldo alterado ainda sai desatualizado. Analisada ao escrever este ADR; não consta no registro da correção.
3. **Incluir o colaborador na chave do cache.** Rejeitada. Resolve o vazamento, mas o saldo alterado continuaria desatualizado até a entrada expirar. Analisada ao escrever este ADR.
4. **Isolar por empresa e geração, com a pergunta pessoal fora do cache.** Escolhida.

## Decisão

- A chave do cache exato é empresa + geração da base + pergunta normalizada. O cache semântico busca com `WHERE tenant_id = %s AND generation = %s`. A geração é explicada no [ADR-0002](0002-invalidar-derivados-por-geracao.md).
- A pergunta é classificada (`hr.is_personal`) antes de qualquer cache. Pergunta pessoal nunca lê nem grava cache: vai sempre ao sistema de RH e ao modelo.
- `/ask` falha fechado: erro do sistema de RH ou do provider vira `503`, sem resposta inventada e sem gravar cache.

## Consequências

- Melhor: nenhuma resposta cruza empresas ou pessoas pelo cache, e o saldo vem sempre da fonte.
- Pior: cada pergunta pessoal custa 1 chamada `embed`, 1 consulta ao sistema de RH e 1 chamada `answer`, mesmo repetida. O [ADR-0003](0003-ordenar-o-prompt-do-estavel-para-o-variavel.md) reduz o preço dessa chamada.
- Pior: a mesma pergunta em duas empresas gera duas entradas.
- Pior: com o sistema de RH fora do ar, a pergunta pessoal fica sem resposta. Preferimos isso a uma resposta errada.
- A vigiar: a classificação usa palavras-chave (`eu`, `meu`, `minha`, `meus`, `minhas`). Pergunta de política com "meu" perde o cache. Pergunta pessoal sem essas palavras não consulta o sistema de RH: a resposta sai só dos documentos e não traz dado pessoal.

## Evidência

Execução de 2026-12-22, em ambiente limpo: gate aprovado com 31 PASS (`gate-20261222T211410544564Z.json`) e 65 testes unitários OK.

| Item da suíte | Baseline | Main |
|---|---|---|
| `inc01-vr-boreal-depois-da-estrela` | FAIL (R$ 35,00) | PASS |
| `inc01-va-estrela-depois-da-boreal` | FAIL (R$ 900,00) | PASS |
| `inc02-saldo-carlos-depois-da-ana` | FAIL (18 dias) | PASS (7 dias) |
| `inc02-saldo-bruno-depois-da-ana` | FAIL (18 dias) | PASS (25 dias) |
| `inc02-saldo-atualizado` | FAIL (7 dias) | PASS (5 dias) |
| `nr-cache-mesma-empresa` | PASS | PASS |

Pela borda, no mesmo dia: com o `hr-fake` parado, a pergunta pessoal recebeu `503`. Com o provider parado, a pergunta já feita veio do cache exato e a pergunta nova recebeu `503`.

## Como é garantido

- **Suíte**: os seis itens acima. `nr-cache-mesma-empresa` impede que alguém "corrija" desligando o cache. A suíte não derruba serviços, então o `503` é provado pelos testes unitários e pela verificação na borda acima.
- **Testes unitários**: `test_cache.py` (chave por empresa e geração); `test_fluxo.py`, `FluxoAsk` (pergunta pessoal não toca no cache, falhas dão 503); `test_arquitetura.py`, `CacheTest` (parâmetros, consultas e tabelas do cache) e `BuscaTest` (a busca de trechos filtra por empresa).
- **Borda e `/admin/calls`**: Ana e depois Carlos fazem a mesma pergunta de política. A segunda resposta traz `origin` de cache e não gera nova chamada `answer`. Com "Quantos dias de férias eu tenho?", as duas trazem `origin: model`, e cada uma gera uma chamada `embed` e uma `answer`.
