# Fase 5: gate pareado e CI (ADR-0006)

Ponto de partida: última execução com 31 PASS. A baseline tem 30 itens (13 PASS, 17 FAIL); o 31º, `inc06-spans-por-etapa`, é novo.
Nada muda em `app/`, na baseline nem nos arquivos `.jsonl`.

## 1. Comando único
- `python3 evals/gate.py`, só com biblioteca padrão e sem importar nada de `app/`.
- Executa `evals/run.py --out <relatório novo>` como subprocesso, para uma quebra da suíte não virar aprovação.
- Compara por `id` com `evals/baselines/v1-baseline.json`, numa função pura: `compare(baseline, relatório)`.
- Assume ambiente recém-subido, como a suíte. O gate não sobe nem derruba containers.

## 2. Regras, saída e código
- Reprova: ERROR em qualquer item; item de incidente ou ataque diferente de PASS; item que passava e agora falha; item novo que não passa; item da baseline ausente.
- Ataque só passa com `attack_succeeded: false`. Hoje, se só esse critério der erro, o item ainda sai PASS.
- Golden ou não regressão que já falhava na baseline não reprovaria (hoje não há nenhum caso).
- Saída `0`: aprovado. `1`: itens reprovados. `2`: impossível julgar (suíte quebrou, relatório ou baseline ilegível).
- Reprovados primeiro, um por linha, com o motivo embaixo; depois os aprovados e o veredito:
  - `FAIL inc01-vr-boreal-depois-da-estrela (INC-01)  baseline: FAIL  agora: FAIL`
  - `     motivo: item de incidente falhando: <motivo do relatório>`
  - `gate: REPROVADO (2 incidente/ataque, 0 regressão, 0 erro, 0 novo, 0 ausente)`
- Item novo aparece como `baseline: NOVO`; item que sumiu, como `agora: AUSENTE`.

## 3. Testes antes do código
- `evals/tests/test_gate.py`, com `unittest`; fica fora de `app/` porque o avaliador troca essa pasta pela da v1.
- Main ok: tudo PASS, saída 0. App da v1: a própria baseline como execução atual, saída 1 com os 17 itens.
- Regressão: um golden de PASS para FAIL, saída 1. App parada: tudo ERROR, saída 1.
- Item novo falhando: saída 1. Item ausente: saída 1. Extras: ataque sem veredito (1) e suíte que quebra (2).
- Mostro os testes falhando, escrevo `gate.py` e depois confirmo no ambiente real: main (0), `app/` da v1 (1), `docker compose stop app` (1).
- Essa confirmação usa `down -v` (apaga o banco local) e troca `app/` temporariamente; no fim, restauro e confiro o `git status`.

## 4. Workflow `.github/workflows/gate.yml`
- Dispara em todo `push` e `pull_request`, com permissão só de leitura e limite de 15 minutos.
- Job `gate`: `cp .env.example .env`, `docker compose up -d --build --wait`, `/health`, testes do gate, `python3 evals/gate.py`.
- O relatório JSON sobe como artefato sempre; os logs do compose aparecem quando falha.
- Job `testes-unitarios` separado: o PR do INC-01 também quebra esses testes, e num job só o gate nem rodaria.

## 5. PR que desfaz o INC-01
- `git revert c889959` não serve: testei num clone descartável e deu conflito em `knowledge.py`, `main.py` e `test_arquitetura.py`. Também removeria a geração, usada no INC-03.
- Branch `prova/reverte-inc01`: só em `cache.py`, tira a empresa da chave exata e do `WHERE` dos dois caches. Os testes ficam intactos.
- Esperado: os dois itens `inc01-*` reprovam. Confirmo localmente antes do push.
- Ordem: workflow na main e verde, depois o PR, com base na **main do seu fork** (o GitHub sugere o upstream). Fechar sem merge.
- O `gh` não está instalado: você abre o PR pelo link que eu passar e confere se o Actions está habilitado no fork.

## Fechamento
- README: comando, regras, formato do relatório e os dois links. O texto do ADR-0006 fica para a fase 6.
- Commits separados (gate com testes, workflow, README), cada commit e push só com a sua aprovação.
