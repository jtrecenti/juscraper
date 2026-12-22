# CLAUDE.md

juscraper é uma biblioteca Python para coletar dados de tribunais e agregadores brasileiros. A entrada pública é `juscraper.scraper()`; os raspadores ficam em `src/juscraper/courts/` (famílias em pacotes com `_`, como `_esaj/` e `_trf/`) e `src/juscraper/aggregators/`.

Comandos de desenvolvimento e regras de todo PR: `CONTRIBUTING.md`. Este arquivo tem só o que é próprio de agente.

## Worktree e GitHub

- Trabalhar em branch de feature e worktree dedicada: reutilizar a da sessão, se houver; senão, criar a partir da branch do PR ou de `origin/main`, preservando o checkout existente. Remover só a worktree criada pela própria sessão, sem trabalho pendente e sem vínculo com a ferramenta que gerencia a sessão.
- Merge autorizado: `gh pr merge <n> --merge --delete-branch`. Nota de revisão no próprio PR: `gh pr review --comment`.

## Camadas de arquitetura

- O grafo de dependências de `src/juscraper` é um DAG estrito (L0 fundações → L1 infraestrutura → L2 schemas → L3 orquestração → L4 famílias → L5 raspadores → L6 fachada), com L2 isolado de L1 e raspadores/famílias irmãos isolados entre si. A fonte única das regras e do mapa de módulos é `tests/test_grafo_de_camadas.py`, que importa a lista L0 de `tests/_grafo_de_camadas.py`.
- Antes de criar módulo novo ou mover lógica, declare `módulo → camada → de quem depende`. Se uma dependência parecer precisar subir de camada ou cruzar entre raspadores irmãos, trate como sinal de design (extrair contrato/helper para L0/L2, inverter com `Protocol` ou promover para família compartilhada), nunca como exceção conveniente.
