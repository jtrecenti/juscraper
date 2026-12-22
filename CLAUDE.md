# CLAUDE.md

juscraper é uma biblioteca Python para coletar dados de tribunais e agregadores brasileiros. A entrada pública é `juscraper.scraper()`; os raspadores ficam em `src/juscraper/courts/` (famílias em pacotes com `_`, como `_esaj/` e `_trf/`) e `src/juscraper/aggregators/`.

Comandos de desenvolvimento e regras de todo PR: `CONTRIBUTING.md`. Este arquivo tem só o que é próprio de agente.

## Worktree e GitHub

- Trabalhar em branch de feature e worktree dedicada: reutilizar a da sessão, se houver; senão, criar a partir da branch do PR ou de `origin/main`, preservando o checkout existente. Remover só a worktree criada pela própria sessão, sem trabalho pendente e sem vínculo com a ferramenta que gerencia a sessão.
- Merge autorizado: `gh pr merge <n> --merge --delete-branch`. Nota de revisão no próprio PR: `gh pr review --comment`.
