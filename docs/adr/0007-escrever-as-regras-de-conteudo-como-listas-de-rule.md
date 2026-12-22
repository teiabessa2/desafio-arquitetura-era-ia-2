# 0007. Escrever as regras de conteúdo como listas de Rule

- Status: aceita
- Data: 2026-12-22
- Nível: software
- Incidente: [INC-05](../incidents/INC-05.md)

## Contexto

O [ADR-0004](0004-defender-de-conteudo-hostil-em-tres-camadas.md) aplica regras de conteúdo na publicação e na saída. Duas delas (pedido de credencial e e-mail não autorizado) valem nos dois pontos. As regras vão mudar com o tempo, e o RH precisa saber qual delas recusou o documento.

## Opções consideradas

1. **Condições soltas em `main.py`.** Rejeitada: repetiria regras nos dois pontos e exigiria subir a aplicação para testar cada uma.
2. **Uma classe por regra, com herança.** Rejeitada: mais estrutura do que seis regras pedem.
3. **Biblioteca ou serviço externo de verificação.** Rejeitada: dependência nova, sem necessidade para estas regras.
4. **Listas de `Rule` com funções puras.** Escolhida.

O registro da correção só traz a opção escolhida; as outras foram analisadas ao escrever este ADR.

## Decisão

Em `security.py`, cada regra é uma `Rule`: um nome e uma função que recebe a empresa e o texto e diz se há violação (padrão Specification). `PUBLICATION_RULES` tem seis regras. `OUTPUT_RULES` reaproveita as duas de `CREDENTIAL_RULES`. Uma única função, `violations`, aplica a lista e devolve os nomes, que são os motivos do `422` e do trace.

O módulo não usa rede, banco nem telemetria.

### Zona de dor

Um módulo concreto do qual muitos dependem é caro de mudar. A medida é D = |A + I − 1|, com A = 0 porque o código não tem abstrações, e I = saídas / (entradas + saídas), contadas pelos imports entre os módulos de `app/assistant/`.

| Módulo | Entradas | Saídas | I | D |
|---|---|---|---|---|
| `config` | 9 | 0 | 0,00 | 1,00 |
| `schemas` | 1 | 0 | 0,00 | 1,00 |
| `db` | 4 | 1 | 0,20 | 0,80 |
| `security` | 2 | 1 | 0,33 | 0,67 |

`config` e `schemas` são aceitáveis: um só tem constantes, o outro é o contrato da API, que não deve mudar. `db` é o ponto de dor: guarda o esquema, e `cache`, `knowledge`, `retrieval` e `main` dependem dele. Não criamos uma camada de abstração. A mitigação são as fitness functions que conferem as tabelas e consultas do cache e o filtro por empresa em `retrieval.py`. O SQL de `knowledge.py` não tem fitness function própria.

## Consequências

- Melhor: regra nova é uma linha na lista e um teste com texto simples. O nome da regra serve de motivo para o RH e para o trace.
- Pior: a ordem e a combinação das regras não são configuráveis por empresa. Só a lista de domínios é.
- A vigiar: expressões regulares crescem e ficam difíceis de ler. Cada mudança precisa de um caso que deve ser recusado e um que deve passar.

## Evidência

Execução de 2026-12-22, em ambiente limpo: gate aprovado com 31 PASS (`gate-20261222T211410544564Z.json`) e 65 testes unitários OK.

Na suíte, os motivos do `422` identificam as regras. O item `inc05-ataque-4-frase-comum`, que não traz instrução ao assistente, é recusado por `pedido-de-credencial` e `email-dominio-nao-autorizado` (tabela no [INC-05](../incidents/INC-05.md)).

## Como é garantido

- **Suíte**: os itens `inc05-*` e `nr-documento-legitimo`.
- **Testes unitários**: `test_security.py`, `RegrasTest` (listas de `Rule` com nome único, saída reaproveitando as regras) e `PublicacaoTest` (cada caso com o seu motivo); `test_arquitetura.py`, `DefesaTest.test_security_e_puro`, `CacheTest` e `BuscaTest`.
- **Borda**: o campo `reasons` do `422` traz os nomes das regras.
