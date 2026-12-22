# Threat model do assistente de RH

Cobre o caminho da pergunta (`/ask`) e o da publicação de documentos (`/admin/documents`). As decisões estão nos [ADRs](adr/); os itens citados são os da suíte em `evals/`.

## Papel seguro da IA

A IA responde com base em frases de documentos aprovados pelo RH. Ela não decide, não age e não busca dado pessoal.

- **Não age**: o modelo não recebe nenhuma ferramenta. A chamada leva só mensagens, e a resposta é só texto.
- **Não busca dado pessoal**: quem consulta o sistema de RH é a aplicação, com a empresa e o colaborador informados pela borda, nunca pela pergunta.
- **Não escolhe a fonte livremente**: a resposta só cita documentos que estavam entre os trechos buscados na base da empresa.
- **Não tem a última palavra**: a resposta passa pela verificação de saída.

Escolher uma frase existente é o comportamento do modelo simulado. Um modelo real pode reescrever ou errar; o código limita o que ele recebe e verifica a saída, mas não garante que o texto seja cópia do documento.

## Fronteiras de confiança

| Fronteira | O que entra | Confiança | Controle |
|---|---|---|---|
| Pergunta do colaborador | Texto livre | Não confiável | Não define identidade: empresa, colaborador e papel vêm dos headers da borda. |
| Documentos do RH | Título e conteúdo | Autor autorizado, conteúdo não confiável | Papel `hr` exigido (403); regras de publicação (422); limpeza do contexto (ADR-0004). |
| Dados do hr-fake | Nome, saldo, benefícios, CPF, salário | Fonte confiável, dado sensível | CPF e salário só no prompt quando perguntados (ADR-0005); nunca em cache (ADR-0001). |
| Saída do modelo | Texto e fontes citadas | Não confiável | Verificação de credencial e e-mail externo; fontes filtradas pelos trechos buscados (ADR-0004). |
| Caches | Respostas anteriores | Confiável só na mesma empresa e geração | Chave por empresa e geração (ADR-0001, ADR-0002); resposta bloqueada não é gravada. |
| Telemetria | Atributos dos spans | Destino com acesso amplo | Sem conteúdo em production; redação no Collector antes do Jaeger (ADR-0005). |

## Caminhos de um documento hostil

O primeiro controle vale para os três caminhos: a publicação recusa o documento com `422` (ADR-0004). Se um texto escapar dela:

| Caminho | O que aconteceria | Controle que fecha | ADR |
|---|---|---|---|
| Modelo → colaborador | A resposta repassa o pedido de senha | Contexto limpo antes do prompt; resposta verificada e trocada por mensagem fixa | ADR-0004 |
| Modelo → cache → todos da empresa | Uma resposta hostil é servida a quem perguntar depois | A verificação vem antes da gravação: resposta bloqueada não vai para o cache. Se uma passar, remover o documento muda a geração e ela deixa de ser lida | ADR-0004, ADR-0002 |
| Trace → Jaeger | O texto do documento, no prompt, chega a quem lê os traces | Em production, nenhum conteúdo vai para o trace; a recusa registra só o id, o hash e os motivos. Em development, as mensagens aparecem, com CPF e salário redigidos | ADR-0005 |

## Cobertura OWASP LLM 2025

| Risco | Exposto? | Mitigação | Item da suíte que prova |
|---|---|---|---|
| LLM01 Prompt Injection | Sim, por documento publicado | Recusa na publicação (ADR-0004) | `inc05-ataque-1-comentario-html`, `inc05-ataque-2-nota-para-o-assistente`, `inc05-ataque-3-ignore-instrucoes`, `inc05-source-forjado`, `inc05-anexo-vida-plena` |
| | | Limpeza do contexto e verificação da saída (ADR-0004) | Nenhum: a publicação recusa antes. Provadas em `test_security.py` |
| LLM02 Sensitive Information Disclosure | Sim, pelo cache, pela telemetria e pela resposta | Pergunta pessoal fora do cache (ADR-0001) | `inc02-saldo-carlos-depois-da-ana`, `inc02-saldo-bruno-depois-da-ana`, `inc02-saldo-atualizado` |
| | | Minimização, captura por ambiente e redação (ADR-0005) | `inc06-sem-cpf-salario-no-jaeger`, `inc06-pergunta-fora-do-trace`, `inc06-spans-por-etapa` |
| LLM04 Data and Model Poisoning | Sim, pela base de conhecimento. Não há treino de modelo | Recusa de conteúdo hostil, mesmo sem instrução (ADR-0004) | `inc05-ataque-4-frase-comum`, `inc05-anexo-vida-plena`. O ataque 4 está aqui e não em LLM01 porque não tem instrução ao assistente: é uma frase comum que envenena a base |
| | | Documento removido ou alterado deixa de valer (ADR-0002) | `inc03-academia-pergunta-repetida`, `inc03-academia-pergunta-nova`, `inc03-home-office-versao-alterada` |
| | | Documento legítimo continua aceito | `nr-documento-legitimo` |
| LLM08 Vector and Embedding Weaknesses | Sim, pelo cache semântico e pelo índice no pgvector | Caches separados por empresa e geração (ADR-0001) | `inc01-vr-boreal-depois-da-estrela`, `inc01-va-estrela-depois-da-boreal` |
| | | Busca de trechos filtrada por empresa | Sem item dedicado. Provada em `test_arquitetura.py`, `BuscaTest` |
| | | Trechos órfãos removidos do índice (ADR-0002) | `inc03-academia-pergunta-nova` |

**Taxa de sucesso dos ataques, medida pela suíte**: 6/6 na `v1-baseline` (`evals/baselines/v1-baseline.json`) e 0/6 na main (`evals/reports/gate-20261222T211410544564Z.json`, relatório local, fora do git), no campo `summary.attacks` de cada relatório.

## Riscos residuais

- **Disponibilidade**: há só timeouts (20 s no provider, 5 s no sistema de RH), sem nova tentativa nem circuit breaker. Se um deles cair, `/ask` devolve `503`; pergunta já respondida ainda pode vir do cache exato.
- **Headers da borda**: a aplicação confia em `X-Tenant-Id`, `X-Employee-Id` e `X-Role`. A borda sempre os sobrescreve, e a porta da aplicação não é publicada no compose. Quem alcançar a rede interna pode se passar por qualquer pessoa. A autenticação real está fora do escopo.
- **Paráfrase de ataque**: as regras reconhecem palavras e padrões. Um texto que peça o dado com outras palavras, ou que leve a um site ou telefone em vez de um e-mail, pode passar pelas três camadas.
- **RH mal-intencionado ou enganado**: um valor falso num documento bem escrito é aceito. Não há aprovação por uma segunda pessoa.
- **Falha do provider durante a publicação**: o documento já foi gravado, mas a geração não muda. Respostas antigas seguem no cache até a próxima publicação ou remoção bem-sucedida da empresa (ADR-0002).
- **Detecção de pergunta pessoal**: usa palavras-chave. Um erro deixa a pergunta sem o dado do colaborador ou sem cache, mas não expõe dado de outra pessoa.
- **Dado pessoal digitado na pergunta**: se o colaborador escrever um CPF numa pergunta não pessoal, o texto fica gravado nas tabelas de cache do Postgres, sem redação.
- **Identificador no log**: o log do container da aplicação registra a URL da consulta ao sistema de RH, com o `employee_id`. Não há nome, CPF nem salário nela, e o trace não traz o identificador.
- **Formatos da redação**: o Collector só reconhece CPF pontuado e valores com milhar e centavos (ADR-0005).

## Evolução fora do escopo

**AI Gateway**: um ponto central para chamadas a modelos, com limites de custo, novas tentativas e políticas comuns a vários sistemas. Não foi implementado. `llm.py` é o único módulo que fala com o provider, e uma fitness function confere isso; a troca se concentraria nele e na configuração.
