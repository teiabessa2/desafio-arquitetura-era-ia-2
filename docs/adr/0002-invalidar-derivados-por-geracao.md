# 0002. Invalidar o que deriva da base por geração

- Status: aceita
- Data: 2026-12-22
- Nível: solução
- Incidente: [INC-03](../incidents/INC-03.md)

## Contexto

Trechos do índice e respostas em cache são derivados dos documentos do RH. Na aplicação recebida, nenhum dos dois acompanhava a base:

- o `reindex` só olhava os documentos existentes, e os trechos de um documento removido continuavam no índice;
- as respostas em cache não tinham ligação com a versão da base.

O auxílio academia da Estrela, já removido, continuou sendo oferecido (R$ 80,00), tanto em pergunta repetida quanto em pergunta nova.

## Opções consideradas

1. **Corrigir só o índice.** Rejeitada no diagnóstico: resolve as perguntas novas, não as repetidas.
2. **Desligar o cache.** Rejeitada no diagnóstico, pelo mesmo motivo do [ADR-0001](0001-isolar-o-cache-por-empresa-e-geracao.md).
3. **Filtrar na leitura em vez de limpar na escrita**, cruzando os trechos com os documentos existentes a cada busca. Rejeitada: todo caminho de leitura teria que lembrar do filtro, os órfãos continuariam se acumulando no índice e as respostas em cache não seriam alcançadas. Analisada ao escrever este ADR; não consta no registro da correção.
4. **Apagar as entradas do cache a cada publicação.** Rejeitada: uma pergunta em andamento poderia gravar a resposta antiga logo depois da limpeza. Analisada ao escrever este ADR.
5. **Limpar o índice na escrita e versionar a base com uma geração por empresa.** Escolhida.

## Decisão

- `reindex` remove do índice os trechos de documentos que não existem mais (`orphans`).
- Toda publicação ou remoção incrementa a geração da base da empresa (`kb_generation`), depois do reindex.
- A geração faz parte da chave dos dois caches. Ela é lida no início de `/ask`: uma resposta calculada com a base anterior é gravada na geração anterior e não é mais lida.

## Consequências

- Melhor: a versão nova vale na próxima pergunta, inclusive para pergunta já feita.
- Pior: qualquer publicação esvazia, na prática, o cache inteiro daquela empresa, mesmo para assuntos que não mudaram. A outra empresa não é afetada.
- Pior: entradas de gerações antigas ficam no banco sem serem lidas. Não há rotina de limpeza.
- A vigiar: a gravação, o reindex e a mudança de geração não formam uma transação. Se o provider falhar no reindex, o documento já foi gravado, a geração não muda e as respostas antigas seguem no cache até a próxima publicação ou remoção bem-sucedida da empresa. O `503` do ADR-0001 cobre só `/ask`.

## Evidência

Execução de 2026-12-22, em ambiente limpo: gate aprovado com 31 PASS (`gate-20261222T211410544564Z.json`) e 65 testes unitários OK.

| Item da suíte | Baseline | Main |
|---|---|---|
| `inc03-academia-pergunta-repetida` | FAIL (R$ 80,00) | PASS |
| `inc03-academia-pergunta-nova` | FAIL (R$ 80,00) | PASS |
| `inc03-home-office-versao-alterada` | FAIL (R$ 150,00) | PASS (R$ 200,00) |

Depois da suíte, a consulta por trechos sem documento devolveu 0 linhas. Pela borda, a remoção do `auxilio-academia` devolveu o documento em `reindex.removed`, e a pergunta que vinha do cache exato passou a vir do modelo, sem os R$ 80,00.

## Como é garantido

- **Suíte**: os três itens acima.
- **Testes unitários**: `test_fluxo.py`, `BaseDaEmpresa` (publicar e remover mudam a geração depois do reindex; 404 não muda) e `IndiceTest` (órfãos); `test_cache.py` (gerações diferentes, chaves diferentes).
- **Borda**: a resposta da remoção traz o documento em `reindex.removed`, e a pergunta repetida em seguida vem com `origin: model`.
- **Jaeger**: spans `documents.publish` e `documents.delete` com o hash e o status; `app.retrieval.doc_hashes` no span `retrieval.search` mostra a versão exata usada na resposta.
