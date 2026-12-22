# CLAUDE.md

juscraper é uma biblioteca Python para coletar dados de tribunais e agregadores brasileiros. A entrada pública é `juscraper.scraper()`; os raspadores ficam em `src/juscraper/courts/` (famílias em pacotes com `_`, como `_esaj/` e `_trf/`) e `src/juscraper/aggregators/`.

Antes de qualquer mudança, ler `CONTRIBUTING.md` até o índice **Antes de mexer em** (comandos, **Regras de todo PR** e o índice) e, no índice, o documento de `docs/_dev/` de cada área que a mudança toca. As regras do projeto ficam lá, para humanos e agentes; este arquivo tem só o que é próprio de agente.

## Worktree e GitHub

- Trabalhar em branch de feature e worktree dedicada: reutilizar a da sessão, se houver; senão, criar a partir da branch do PR ou de `origin/main`, preservando o checkout existente. Remover só a worktree criada pela própria sessão, sem trabalho pendente e sem vínculo com a ferramenta que gerencia a sessão.
- Merge autorizado: `gh pr merge <n> --merge --delete-branch`. Nota de revisão no próprio PR: `gh pr review --comment`.
