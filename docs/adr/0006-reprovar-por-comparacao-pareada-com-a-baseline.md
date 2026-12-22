# 0006. Reprovar por comparação pareada com a baseline

- Status: aceita
- Data: 2026-12-22
- Nível: solução
- Incidente: todos (impede a volta do INC-01 ao INC-06)

## Contexto

Os seis incidentes responderam `200`: monitorar erro HTTP não pega nenhum deles. A suíte tem 31 itens e a baseline da aplicação recebida tem 30, com 13 PASS e 17 FAIL. É preciso uma regra objetiva para aprovar ou reprovar uma mudança, no terminal e no CI.

## Opções consideradas

1. **Nota mínima, como 90% de acerto.** Rejeitada: um vazamento entre empresas caberia nos 10% restantes.
2. **Exigir que tudo passe, sem baseline.** Rejeitada: não diz se a falha é nova ou antiga, e um item removido da suíte passaria despercebido.
3. **Comparar cada item com o mesmo item da baseline.** Escolhida, porque foi o que o enunciado pediu e porque resolve os dois problemas acima.

As opções 1 e 2 foram analisadas ao escrever este ADR.

## Decisão

`python3 evals/gate.py` roda a suíte e compara item a item, pelo `id`. Reprova quando:

1. um item de incidente falha, ou um ataque falha ou tem sucesso, mesmo que já falhasse na baseline;
2. um item que passava na baseline falha (regressão);
3. um avaliador não executa (ERROR, serviço fora do ar, ataque sem veredito);
4. um item novo não passa;
5. um item da baseline não aparece na execução.

Código de saída: `0` aprovado, `1` itens reprovados, `2` impossível julgar. A baseline não é regenerada. O gate não importa nada de `app/`.

## Consequências

- Melhor: a correção de um incidente não pode ser desfeita sem o gate reprovar, e a saída diz qual item, por quê e como ele estava antes.
- Pior: o gate precisa do ambiente inteiro no ar e recém-subido, e leva cerca de um minuto além da subida.
- Pior: renomear um item da baseline reprova, porque o `id` antigo fica ausente.
- A vigiar: um item do golden ou de não regressão que já falhasse na baseline não reprovaria. Hoje não há nenhum.

## Evidência

Execuções locais de 2026-12-22 (relatórios em `evals/reports/`, fora do git):

| Situação | Resultado | Relatório |
|---|---|---|
| Main, com 65 testes unitários OK | 31 PASS, saída 0 | `gate-20261222T211410544564Z.json` |
| `app/` da v1 | 14 PASS, 17 FAIL, saída 1 | `gate-20261222T013405325624Z.json` |
| Aplicação parada | 31 ERROR, saída 1 | `gate-20261222T212359628776Z.json` |
| Correção do INC-01 desfeita | 29 PASS, 2 FAIL (`inc01-*`), saída 1 | `gate-20261222T114045187352Z.json` |

No CI: [execução aprovada na main](https://github.com/teiabessa2/desafio-arquitetura-era-ia-2/actions/runs/51047232251) e [execução reprovada](https://github.com/teiabessa2/desafio-arquitetura-era-ia-2/actions/runs/51052085136) do PR que desfaz o INC-01.

## Como é garantido

- **Testes**: `evals/tests/test_gate.py` cobre as cinco regras e os três códigos de saída, sem precisar do ambiente.
- **CI**: `.github/workflows/gate.yml` roda o gate em todo push e pull request. O job `testes-unitarios` é separado, para uma falha nele não impedir o gate de rodar.
- **Borda**: com `docker compose stop app`, o gate reprova em vez de aprovar por falta de resposta.
