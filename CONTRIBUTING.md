# Contributing

Contributions are welcome, and they are greatly appreciated! Every little bit
helps, and credit will always be given.

## Types of Contributions

### Report Bugs

If you are reporting a bug, please include:

* Your operating system name and version.
* Any details about your local setup that might be helpful in troubleshooting.
* Detailed steps to reproduce the bug.

### Fix Bugs

Look through the GitHub issues for bugs. Anything tagged with "bug" and "help
wanted" is open to whoever wants to implement it.

### Implement Features

Look through the GitHub issues for features. Anything tagged with "enhancement"
and "help wanted" is open to whoever wants to implement it.

### Write Documentation

You can never have enough documentation! Please feel free to contribute to any
part of the documentation, such as the official docs, docstrings, or even
on the web in blog posts, articles, and such.

The site (`docs/`) and the docstrings are written in Portuguese. The pages and
notebooks of `docs/` still in English are being translated in batches (#415);
a new or rewritten page is written in Portuguese.

### Submit Feedback

If you are proposing a feature:

* Explain in detail how it would work.
* Keep the scope as narrow as possible, to make it easier to implement.
* Remember that this is a volunteer-driven project, and that contributions
  are welcome :)

## Get Started!

Ready to contribute? Here's how to set up `juscraper` for local development.

1. Download a copy of `juscraper` locally.
2. Install the editable package and development dependencies with `uv`:

    ```console
    $ uv sync --extra dev
    ```

3. Work on a feature branch in a dedicated worktree, reusing it if the session already provides one. Follow `CLAUDE.md` > **Worktree e GitHub** for isolation and cleanup.

4. When you're done making changes, check that your changes conform to any code formatting requirements and pass any tests.

5. Commit your changes and open a pull request.

## Pull Request Guidelines

Before you submit a pull request, check that it meets these guidelines:

1. The pull request should include additional tests if appropriate.
2. If the pull request adds functionality, the docs should be updated.
3. The pull request should work for all currently supported operating systems and versions of Python.
4. Se o pull request descobre, mede ou contorna um comportamento de portal ou API que entrega dado incompleto sem erro, ele atualiza `docs/condutas-dos-sistemas.qmd` (ver [Condutas dos sistemas](#condutas-dos-sistemas)).
5. Na primeira contribuição, quem abre o pull request roda nele `uv run python scripts/gerar_contribuidores.py`, que o acrescenta à seção Contribuidores do README; se o e-mail dos commits não for o noreply do GitHub, acrescenta antes a sua linha ao `.mailmap` (ver [Contribuidores](#contribuidores)).

Ao alterar, deprecar ou remover uma API pública, seguir a [política de deprecação](#política-de-deprecação), incluindo anúncio da versão-alvo, migração e testes de compatibilidade ou rejeição.

## Code of Conduct

Please note that the `juscraper` project is released with a
Code of Conduct. By contributing to this project you agree to abide by its terms.

---

## Condutas dos sistemas

`docs/condutas-dos-sistemas.qmd` reúne, para quem usa dados do Judiciário sem programar, os comportamentos dos portais e das APIs que entregam dado incompleto, trocado ou fora do filtro sem dar erro: falta de padronização (formato e fuso de data, tamanho e numeração de página, códigos de tribunal, valores de filtro, codificação), contagem que é teto, falha com sinal de sucesso, filtro ignorado, resposta que muda entre chamadas e conteúdo escondido ou misturado.

- O PR que descobre, mede ou contorna uma conduta assim acrescenta o caso ao documento, ou atualiza o caso existente, no mesmo PR. Cada caso diz o que o sistema faz, por que passa despercebido e o efeito na pesquisa, com os números e a data da medição e o link para a issue ou o PR. O que o juscraper faz cabe numa frase no fim, junto da fonte.
- Quando a conduta muda ou some (o portal corrige, muda de endereço, passa a recusar), o caso ganha a data da mudança. A versão anterior fica quando ilustra mudança sem aviso, como o filtro de data do TJPA.
- Fica de fora o defeito que é só do juscraper (parser, heurística, regressão). O documento descreve o sistema, e não o histórico do pacote.
- O leitor não programa: termo técnico só com explicação, e código só em nome de campo ou valor que o leitor precise reconhecer.
- O documento é escrito para o leitor brasileiro sem formação técnica.

## Política de deprecação

Ao alterar uma API pública, aplicar esta política, definida a partir da [issue #150](https://github.com/jtrecenti/juscraper/issues/150) e dos [estágios do lifecycle do tidyverse](https://lifecycle.r-lib.org/articles/stages.html). O juscraper adota os estágios, mas usa transições curtas, proporcionais ao uso e ao custo de manter compatibilidade em uma biblioteca de raspagem. Não há prazo mínimo em meses ou anos.

### Estágios

O estágio pode se aplicar a um endpoint, parâmetro ou valor aceito. Registrar exceções na docstring e na documentação da API; `stable` é o padrão quando não houver indicação explícita.

| Estágio | Contrato |
| --- | --- |
| `experimental` | Interface em avaliação, identificada como tal na documentação. Pode mudar ou desaparecer sem ciclo prévio de aviso; registrar a quebra e a migração no changelog. |
| `stable` | Interface recomendada. Quebras deliberadas passam pelo fluxo de deprecação abaixo. A estabilidade da API não garante disponibilidade do portal do tribunal. |
| `superseded` | Há alternativa recomendada, mas a API continua suportada, sem aviso e sem retirada prevista. Recebe correções críticas, sem novas funcionalidades. Para retirá-la, passar antes a `deprecated`. |
| `deprecated` | Retirada prevista. O uso ainda funciona e emite `DeprecationWarning` com a alternativa, quando existir. |

### Fluxo de mudança

1. No PR que inicia a deprecação, justificar a quebra, identificar os endpoints afetados e registrar a versão de início e a versão-alvo de remoção em `CHANGELOG.md`, na categoria `Deprecated` de `[Unreleased]`. Para aliases, incluir a tabela nome antigo → nome canônico. Descrever a migração em `docs/api-conventions.qmd` ou na documentação do endpoint; se não houver substituto, dizer isso explicitamente.
2. Enquanto houver compatibilidade, emitir `DeprecationWarning` e testar tanto o aviso quanto o resultado ou payload equivalente ao uso canônico. Para aliases, reutilizar `pop_deprecated_alias` ou `resolve_deprecated_alias`, conforme o caso. Para um valor deprecado de parâmetro (o nome continua, o valor muda), usar `resolve_deprecated_value` (`src/juscraper/utils/deprecacao.py`). Emitir o aviso por `juscraper.core.avisos.avisar`, que o atribui ao código de quem chamou a biblioteca sem `stacklevel` contado à mão; `warnings.warn` direto reprova em `tests/core/test_avisos.py`. O aviso deve orientar a migração; o changelog é a fonte das versões. O Python pode ocultar essa categoria por padrão: conferir a migração com `uv run python -W default::DeprecationWarning script.py`.
3. Como regra, publicar o aviso em pelo menos uma versão antes da remoção. Antes da 1.0, a próxima versão menor pode encerrar a transição; a partir da 1.0, reservar remoções de API estável para versões maiores. Exceções ao aviso prévio ficam restritas a APIs experimentais ou mudanças externas que tornem impossível manter o comportamento anterior, com motivo e impacto registrados no PR e no changelog. Correções de bugs não exigem preservar o comportamento incorreto.
4. No PR de remoção, conferir a versão anunciada, excluir a compatibilidade e atualizar testes, docstrings e guia de migração juntos. Testar que o uso antigo falha, sem ser ignorado pelos helpers que consomem `**kwargs`, e que a alternativa continua funcionando. Registrar em `Removed` de `[Unreleased]`, preservando entradas de versões já publicadas. Usar uma etapa `defunct`, com erro explicativo e indicação do substituto, somente quando a mensagem ajudar a migração; não manter wrappers sem prazo apenas para adiar a remoção.

### Limpeza da 0.7.0

Na 0.7.0, todos os aliases, valores e atalhos posicionais deprecados até então saíram de uma vez, inclusive os deprecados na 0.6.0 e os que tinham a 1.0 como alvo, por decisão do mantenedor: com a base de usuários ainda pequena, manter as duas formas custava mais que a migração. A lista está em `Removed` da 0.7.0, no `CHANGELOG.md`. Pela mesma decisão, saíram nela, sem versão publicada com aviso, o `JusbrScraper.auth_firefox()`, deprecado na própria 0.7.0, com o extra `firefox`, e os extras `waf`, `govbr`, `stf` e `tjmg`, trocados por um extra por recurso (`navegador` e `captcha`): um extra não tem como emitir `DeprecationWarning`, e esperar uma versão não avisaria ninguém. Deprecações novas seguem o fluxo acima.

## Changelog

- Registrar apenas efeitos para quem usa a API pública: funcionalidades, filtros, correções observáveis, breaking changes e deprecações. Deprecações incluem a tabela de aliases. Correção de docstring que orientava o usuário incorretamente também entra.
- Refatorações internas, testes, tooling e documentação sem efeito público não precisam de entrada. O workflow `Changelog` (`.github/workflows/changelog.yml`) reprova o PR que muda `src/juscraper/` sem tocar o `CHANGELOG.md`; quando a mudança não tem efeito público, a etiqueta `sem-changelog` dispensa a entrada.
- Seguir as categorias de Keep a Changelog já usadas no arquivo. Novas entradas ficam em `[Unreleased]`, acima das versões publicadas, que são imutáveis.
- Consolidar o mesmo efeito em uma entrada com a lista de tribunais afetados, inclusive em PRs com vários commits. Separar apenas quando o efeito divergir entre tribunais.
- Crédito: a entrada termina com "Contribuição de @login (#PR)" quando o PR é de quem não é mantenedor, e com "Relato de @login (#issue)" quando a mudança partiu da issue de outra pessoa que não é mantenedora. Várias issues ou PRs da mesma pessoa vão nos mesmos parênteses ("Relato de @login (#713, #714)"); créditos a pessoas diferentes vão em frases separadas. O `scripts/gerar_contribuidores.py` lê essas menções, e o PR que acrescenta uma delas roda o script (ver [Contribuidores](#contribuidores)).
- Agradecimentos: na publicação, a seção da versão termina com a subseção `### Agradecimentos`, uma linha por pessoa creditada nas entradas, fora os mantenedores. O `scripts/release.py` a acrescenta ao promover `[Unreleased]`, no formato `- @login: contribuição (#PR); relato (#issue)`. Como as versões publicadas são imutáveis, o relato de antes desta regra fica em `contribuidores.toml`, e não em edição de versão publicada; a contribuição antiga já aparece pelo `git log`.

## Contribuidores

A seção **Contribuidores** do README, entre os marcadores `<!-- contribuidores:inicio -->` e `<!-- contribuidores:fim -->`, é gerada por `scripts/gerar_contribuidores.py`, sem rede. São dois níveis, que listam só os logins, com link para o perfil; cada pessoa aparece uma vez:

| Nível | Critério | Fonte |
| --- | --- | --- |
| Mantenedores | acesso de escrita ao repositório | `mantenedores` em `contribuidores.toml` |
| Contribuidores | primeiro, em ordem alfabética, autor ou coautor (trailer `Co-authored-by`) de commit na `main`, em qualquer arquivo, ou quem tem "Contribuição de @login (#PR)" no CHANGELOG; no fim da mesma lista, em ordem alfabética, quem só relatou uma issue que levou a uma mudança no pacote ou na documentação | `git log`, CHANGELOG ("Contribuição de" e "Relato de"), `[[relatos]]` em `contribuidores.toml` |

Os mantenedores ficam fora da lista de Contribuidores, também quando relatam: a seção valoriza quem apoia o projeto sem ser mantenedor.

- **Histórico:** o script lê o `git log` do `HEAD`, sem os commits de merge. Num PR, é o da `main` com os commits do PR: quem contribui pela primeira vez roda o script no próprio PR. O gate `tests/test_contribuidores.py` reprova o README fora de sincronia e o histórico raso; os jobs do `tests.yml` que rodam a suíte inteira fazem checkout com `fetch-depth: 0` (trava em `tests/ci_workflows/test_workflows.py`). Localmente, num clone raso, `git fetch --unshallow`.
- **Login:** vem do e-mail canônico do `.mailmap`, o noreply do GitHub (`ID+login@users.noreply.github.com`). Commit com outro e-mail precisa da linha `Nome <ID+login@users.noreply.github.com> <e-mail do commit>` no `.mailmap`; sem ela, o script para e diz qual identidade falta. O ID sai de `gh api users/<login> --jq .id`. A mesma linha junta os vários e-mails de uma pessoa e corrige o noreply de conta renomeada, que leva o login antigo.
- **Exclusões:** bots e agentes de IA ficam fora pela lista `excluidos` de `contribuidores.toml` (expressões regulares sobre `Nome <e-mail>` de autor ou coautor). Agente novo com e-mail próprio entra nessa lista.
- **Relatos anteriores à regra do CHANGELOG:** `[[relatos]]` em `contribuidores.toml`, com o login, a issue e o PR que a resolveu, conferidos no GitHub; o README mostra só o login, e o registro guarda a evidência que decide quem entra. Relato entra só com evidência de que a issue levou a uma mudança: o PR que a fecha (`closedByPullRequestsReferences`), a referência no commit ou no PR, ou o comentário de quem a fechou apontando a correção. Issue fechada como `NOT_PLANNED`, aberta, ou resolvida pelo PR da própria pessoa (que já aparece pelo commit) não entra como relato.
