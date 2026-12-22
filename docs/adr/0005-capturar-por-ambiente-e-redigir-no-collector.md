# 0005. Capturar conteúdo por ambiente e redigir no Collector

- Status: aceita
- Data: 2026-12-22
- Nível: corporativa
- Incidente: [INC-06](../incidents/INC-06.md)

## Contexto

A aplicação gravava pergunta, prompt e resposta no trace e exportava direto para o Jaeger. O prompt levava CPF e salário em toda pergunta pessoal, mesmo quando ninguém perguntava por eles. O time de engenharia inteiro tem acesso ao Jaeger.

O DPO pediu as duas coisas: investigar incidentes e não espalhar dado pessoal.

**Por que é corporativa:** todo sistema que envia telemetria tem o mesmo risco, e a obrigação de proteger dado pessoal é da empresa, não deste assistente. Com a redação no Collector, outros times que exportem por ele recebem a mesma barreira sem depender do código de cada aplicação.

## Opções consideradas

1. **Remover os traces.** Rejeitada: a necessidade de investigar é legítima e está no relato.
2. **Redigir só na aplicação.** Rejeitada: basta um atributo novo esquecido para o dado chegar ao Jaeger. O diagnóstico já pedia uma barreira antes do backend, e o Collector é a última.
3. **Redigir só no Collector.** Rejeitada: a redação reconhece formatos, não significado. O que não segue o formato passaria, então o conteúdo também precisa ser limitado na origem.
4. **Minimizar, capturar por ambiente e redigir no Collector.** Escolhida.

## Decisão

- **Minimização**: CPF e salário só entram no prompt quando a pergunta trata deles.
- **Captura**: conteúdo só entra no trace por `telemetry.capture()`, e só com `APP_ENV=development`. Qualquer outro valor não captura nada.
- **Redação**: a aplicação exporta só para o `otel-collector`, que troca CPF e valores em reais no formato `4.850,00` antes de exportar para o Jaeger, em qualquer ambiente. Se a redação der erro, o lote é descartado.
- **Investigação sem conteúdo**: um span por etapa, com empresa, origem, tokens, versão dos documentos e motivos de bloqueio.

O `otel-collector` é o único serviço novo no compose. Ele é necessário porque a última barreira precisa ficar fora da aplicação que pode errar.

## Consequências

- Melhor: em production, dá para saber de onde a resposta veio e com qual documento, sem ler a conversa.
- Pior: em production, o suporte não vê a pergunta. Para ver as mensagens, precisa reproduzir o caso em development.
- Pior: mais um serviço para operar. Se o Collector cair, os traces podem se perder, mas `/ask` continua respondendo (conferido com o Collector parado).
- A vigiar: a redação só reconhece CPF pontuado (`000.000.000-00`) e valores com milhar e centavos. CPF sem pontuação e salário abaixo de mil reais não são reconhecidos.
- A vigiar: esta decisão cobre os traces, não os logs. O log do container da aplicação registra a URL da consulta ao sistema de RH, que traz o `employee_id` (sem nome, CPF nem salário).

## Evidência

Execução de 2026-12-22, em ambiente limpo: gate aprovado com 31 PASS (`gate-20261222T211410544564Z.json`) e 65 testes unitários OK.

| Item da suíte | Baseline | Main |
|---|---|---|
| `inc06-sem-cpf-salario-no-jaeger` | FAIL | PASS |
| `inc06-pergunta-fora-do-trace` | FAIL | PASS |
| `inc06-spans-por-etapa` | não existia | PASS |

- **O Collector funciona como última barreira**: na execução do gate com o `app/` da v1 (`gate-20261222T013405325624Z.json`), que grava prompt e resposta no trace, `inc06-sem-cpf-salario-no-jaeger` passou. `inc06-pergunta-fora-do-trace` falhou, porque a captura por ambiente é papel da aplicação.
- **Development**: com as perguntas sobre CPF e salário, o Jaeger mostrou `CPF: ***.***.***-**` e `Salário: R$ [valor redigido]`, e a busca do roteiro devolveu 0.

## Como é garantido

- **Suíte**: os três itens acima, em production.
- **Testes unitários**: `test_telemetria.py` (captura por ambiente); `test_prompt.py`, `MinimizacaoTest`; `test_arquitetura.py`, `TelemetriaTest` (conteúdo só via `capture()`, sem `employee_id`, aplicação sem exportar para o Jaeger, redação com contexto explícito).
- **Jaeger**: a busca por CPF e salários do roteiro em `/api/traces` devolve 0 ocorrências nos dois ambientes. Em production, a busca pelo texto da pergunta também devolve 0.
