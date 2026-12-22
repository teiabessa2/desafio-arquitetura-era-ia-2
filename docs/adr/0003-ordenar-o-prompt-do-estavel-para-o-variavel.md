# 0003. Ordenar o prompt do mais estável para o mais variável

- Status: aceita
- Data: 2026-12-22
- Nível: corporativa
- Incidente: [INC-04](../incidents/INC-04.md)

## Contexto

O provider cobra menos pelo prefixo repetido entre chamadas: US$ 0,25 por milhão de tokens lidos do cache, contra US$ 2,50 de entrada normal. O prefixo precisa ter pelo menos 1.024 tokens iguais desde o primeiro caractere.

Em 12/08, a data e a hora, com microssegundos, entraram no início do system prompt. As chamadas passaram a divergir no caractere 40, e o MANUAL, com cerca de 1.440 tokens fixos, deixou de ser reaproveitado. O custo por dia foi de US$ 1,59 para US$ 5,43 com praticamente o mesmo volume, sem nenhum erro.

A data e a hora precisam continuar em toda chamada.

**Por que é corporativa:** muitos providers fazem cache por prefixo, então qualquer sistema ou time que envie um prompt fixo longo paga mais caro se puser um dado variável no começo. A regra não depende deste assistente.

## Opções consideradas

1. **Remover a data e a hora.** Fora de questão: é uma funcionalidade pedida pelo produto.
2. **Colocar a data na mensagem do usuário.** Rejeitada. O MANUAL também seria reaproveitado, então o motivo não é custo: a data é informação da plataforma, e a mensagem do usuário carrega a pergunta e os documentos, que não são confiáveis. No system, as duas coisas ficam separadas. Analisada ao escrever este ADR; não consta no registro da correção.
3. **MANUAL primeiro, data e hora no fim do system.** Escolhida. Foi a ordem testada no experimento de controle do INC-04.

## Decisão

O prompt vai do mais estável para o mais variável: MANUAL fixo, data e hora, e depois a mensagem do usuário com a pergunta e o contexto. O texto do MANUAL não mudou.

## Consequências

- Melhor: o MANUAL volta a ser lido do cache do provider. No experimento de controle, a chamada caiu de US$ 0,00395 para US$ 0,000782 e de 1.126 ms para 563 ms.
- Pior: a ordem do prompt vira regra. Um dado variável colocado antes ou dentro do MANUAL traz o custo de volta sem nenhum erro.
- A vigiar: o ganho depende de haver uma chamada recente. No provider simulado, o prefixo vale por 5 minutos. Encurtar o MANUAL para menos de 1.024 tokens também elimina o ganho.

## Evidência

Execução de 2026-12-22, em ambiente limpo: gate aprovado com 31 PASS (`gate-20261222T211410544564Z.json`) e 65 testes unitários OK.

| Item da suíte | Baseline | Main |
|---|---|---|
| `inc04-prefixo-cache-provider` | FAIL (`cached_tokens` 0 de 1.643) | PASS (`cached_tokens` 1.408 de 1.642) |

Pela borda, com duas perguntas novas seguidas, a primeira chamada `answer` custou US$ 0,004505 sem cache, e a segunda custou US$ 0,0012895 com 1.408 tokens lidos do cache.

## Como é garantido

- **Suíte**: `inc04-prefixo-cache-provider` exige `cached_tokens >= 1024` na segunda chamada `answer` seguida.
- **Testes unitários**: `test_prompt.py`, `OrdemDoPromptTest`; `test_arquitetura.py`, `PromptTest`.
- **`/admin/calls`**: duas perguntas novas seguidas. A segunda chamada `answer` mostra `cached_tokens` de pelo menos 1.024.
- **Jaeger**: `gen_ai.usage.cache_read.input_tokens` no span `chat`. Em development, `gen_ai.input.messages` mostra o system terminando com `Data e hora atual: ...`.
