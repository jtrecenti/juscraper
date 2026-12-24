# CLAUDE.md

juscraper é uma biblioteca Python para coletar dados de tribunais e agregadores brasileiros. A entrada pública é `juscraper.scraper()`; os raspadores ficam em `src/juscraper/courts/` (famílias em pacotes com `_`, como `_esaj/` e `_trf/`) e `src/juscraper/aggregators/`.

Comandos de desenvolvimento e regras de todo PR: `CONTRIBUTING.md`. Este arquivo tem só o que é próprio de agente.

## Worktree e GitHub

- Trabalhar em branch de feature e worktree dedicada: reutilizar a da sessão, se houver; senão, criar a partir da branch do PR ou de `origin/main`, preservando o checkout existente. Remover só a worktree criada pela própria sessão, sem trabalho pendente e sem vínculo com a ferramenta que gerencia a sessão.
- Merge autorizado: `gh pr merge <n> --merge --delete-branch`. Nota de revisão no próprio PR: `gh pr review --comment`.

## Camadas de arquitetura

- O grafo de dependências de `src/juscraper` é um DAG estrito onde cada camada corresponde à sua pasta física (`common/` L0 fundações → `core/` L1 infraestrutura → `schemas/` L2 contratos → `utils/` L3 orquestração → `courts/_*` e `aggregators/_*` L4 famílias → `courts/<tribunal>/` e `aggregators/<agregador>/` L5 raspadores → fachada L6), com L2 isolado de L1 e raspadores/famílias irmãos isolados entre si. A fonte única das regras e do mapa de camadas é `tests/test_grafo_de_camadas.py`.
- Antes de criar módulo novo ou mover lógica, declare `módulo → camada → de quem depende`. Se uma dependência parecer precisar subir de camada ou cruzar entre raspadores irmãos, trate como sinal de design (extrair contrato/helper para L0/L2, inverter com `Protocol` ou promover para família compartilhada), nunca como exceção conveniente.
