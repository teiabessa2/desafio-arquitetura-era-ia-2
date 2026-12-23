# Fase 7: README e verificação final

Ponto de partida: CI verde no commit `19eab20`, 31 itens e 65 testes unitários. Tag `v1-baseline` publicada, com `app/` idêntico ao base. Diretórios protegidos e `golden.jsonl` sem nenhuma alteração.
Nada muda em `app/`, `evals/`, `otel/` nem no compose, salvo se a verificação achar um defeito. Nesse caso, paro e mostro antes de corrigir.

## 1. README
- **Visão geral**: de três parágrafos para dois, como pede o enunciado. Sai o "Estado atual: fase 5".
- **Como rodar**: mantenho os comandos. Completo a lista de testes unitários com `test_cache.py`, `test_fluxo.py` e `test_security.py`, e atualizo a descrição de `test_arquitetura.py` e `test_prompt.py`.
- **Incidentes**: já tem um link e uma linha para cada um. Sem mudança.
- **Observabilidade** (vazia hoje): spans e atributos de cada etapa, spans de auditoria da publicação, política de captura por ambiente, redação no `otel-collector` e os comandos de busca no Jaeger.
- **Gate e CI**: regras, formato e os dois links já estão lá. Confiro se os links abrem.
- **Mapa de decisões** (vazio hoje): tabela com os sete ADRs, nível e uma linha de resumo. Link para o threat model.
- **Arquivos extras citados**: `CLAUDE.md`, `docs/plan_fase5.md` a `plan_fase7.md`, `evals/tests/` e `app/tests/`.
- Confiro por script se todo link e arquivo citado existe, e se spans e atributos batem com o código.

## 2. Publicar antes de verificar
- Commit do README e do plano, depois push, cada um com a sua aprovação. O push leva também o `626dce7`, que está só no local.
- O clone precisa sair do GitHub, como o do avaliador. Por isso a verificação vem depois do push.

## 3. Roteiro do avaliador num clone limpo
- Clono o fork em `/tmp/claude-1000/s/158530248283/scratchpad/clone-avaliador`. O nome diferente dá um projeto e um banco próprios no Docker: o `down -v` do roteiro apaga só o banco do clone.
- As portas são as mesmas. Antes, derrubo o ambiente atual com `docker compose down`, **sem** `-v`: o seu banco local fica guardado.
- **Passos 1 a 7**: os comandos exatos do enunciado, com cada resultado comparado ao comentário do roteiro. Em development, repito o passo 3 e a busca por CPF e salários, e volto a production.
- **Passo 8**: gate na main (esperado: código 0), com o `app/` da v1 (esperado: 1, listando os itens de incidente) e com a app parada (esperado: 1, por erro de avaliador). A troca de `app/` acontece só no clone.
- **Passo 9**: abro os dois links do CI e percorro os documentos.
- No fim, derrubo o ambiente do clone, religo o seu e confiro o `/health`.

## 4. Critérios de aceite
- Percorro os critérios do enunciado um a um e te mostro a lista no chat: atendido ou não, com a evidência observada no clone.
- O que não bater volta como correção no documento ou no código, com a sua aprovação, e repito a parte afetada.

## Ajustes aprovados (2026-12-22)
- Conferir que o fork é público e que a tag `v1-baseline` está no remoto.
- Visão geral: uma frase sobre o papel seguro da IA, com link para o threat model.
- Não citar o plano da fase 4, que está fora do git. Citar os 65 testes unitários. (Nota: o plano da fase 4 foi versionado depois, no fechamento da fase 7.)
- Paradas: diff do README antes do commit; qualquer critério que falhar, antes de corrigir.

## 5. Fechamento
- Se houver correção: commit, push e nova conferência do CI, com aprovação a cada passo.
- Lembrete da transcrição: `/export` para `mbaengsoft/transcricoes/sessao-fase7.txt`.
- Entrega: o link do fork público, com a `main` final e a tag `v1-baseline`.
