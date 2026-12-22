# Como contribuir

Contribuições são bem-vindas e muito apreciadas! Toda ajuda conta, e o crédito é sempre dado (ver [Contribuidores](#contribuidores)).

Este arquivo é o guia de quem contribui, humano ou agente de IA: como começar, as regras que valem para todo PR e um índice que aponta, para cada área do código, o documento com as regras dela, em `docs/_dev/`. Antes de mexer numa área, leia o documento dela. Os documentos de `docs/_dev/` ficam fora do site (o Quarto ignora pastas que começam com `_`); termos técnicos do projeto (`pesquisa`, `paginas`, `data_julgamento_*` etc.) ficam como no código.

## Tipos de contribuição

### Relatar bugs

Ao relatar um bug, inclua:

* o nome e a versão do sistema operacional;
* detalhes do ambiente local que ajudem a investigar;
* os passos para reproduzir o bug.

### Corrigir bugs

Procure nas issues do GitHub as marcadas com "bug" e "help wanted": estão abertas a quem quiser corrigi-las.

### Implementar funcionalidades

Procure nas issues do GitHub as marcadas com "enhancement" e "help wanted": estão abertas a quem quiser implementá-las.

### Escrever documentação

Documentação nunca é demais! Contribua com qualquer parte dela: o site, as docstrings ou mesmo textos na web, como posts e artigos.

O site (`docs/`) e as docstrings são escritos em português. As páginas e os notebooks de `docs/` ainda em inglês estão sendo traduzidos em lotes (#415); página nova ou reescrita já sai em português.

### Sugerir funcionalidades

Ao propor uma funcionalidade:

* explique em detalhe como ela funcionaria;
* mantenha o escopo o mais estreito possível, para facilitar a implementação;
* lembre que este é um projeto voluntário, e que contribuições são bem-vindas :)

## Como começar

1. Baixe uma cópia do `juscraper`.
2. Instale o pacote em modo editável e as dependências de desenvolvimento com o `uv`, e ligue os hooks:

    ```console
    $ uv sync --extra dev
    $ uv run pre-commit install
    ```

   Em worktree nova, rode o `uv sync --extra dev` antes de qualquer `uv run` (ver [Testes e CI](#testes-e-ci)).

3. Trabalhe numa branch de feature. Nunca envie commits para a `main`: faça push na branch e abra um pull request depois do passo 4.
4. Rode os testes afetados e os hooks antes de concluir:

    ```console
    $ uv run pytest -n 4 tests/<área afetada> tests/test_*.py tests/core tests/utils  # afetados + gates que varrem o pacote; a suíte inteira roda no CI
    $ uv run pre-commit run --files <arquivos>                                       # logo depois do primeiro rascunho e antes de concluir
    ```

   Em mudança de API ou schema, inclua `tests/schemas/` nos testes afetados, além do `tests/<sigla>/` do tribunal (as regras de um tribunal só ficam em `tests/<sigla>/test_cjsg_schema.py`).


## Regras de todo PR

Valem para qualquer mudança. Os gates do CI pegam parte delas; as outras ficam com a revisão.

1. **Testes.** O pull request inclui os testes que a mudança pede. Mudança em parser exige sample de resposta real e teste do formato afetado; formato que aparece em mais de um tribunal da família precisa de sample de cada um: procurar antes nos samples existentes e gravar o que faltar pelo script de `tests/fixtures/capture/<sigla>.py`, que grava pelo `dump` (pseudonimiza os nomes de pessoas físicas; ver [Testes e CI](#testes-e-ci)).
2. **Integração.** Teste que acessa rede leva o marker `integration`. Todo endpoint público tem teste `integration` ou está em `SEM_INTEGRACAO` (`tests/test_integracao_por_endpoint.py`), com o motivo; todo filtro de seleção de endpoint de busca é passado por um teste `integration` ou está em `FILTROS_SEM_INTEGRACAO`, no mesmo arquivo, com o motivo. Ao mexer num tribunal, rodar a integração dele localmente antes do PR ([Testes e CI](#testes-e-ci)).
3. **Refatoração.** Antes de refatorar um tribunal, seus contratos devem passar. Wiring de schema vai em PR separado do PR de contratos; se a issue de contratos deixar o wiring em aberto, abrir follow-up ([docs/_dev/schemas.md](docs/_dev/schemas.md) > **Registro, paridade e wiring**).
4. **Regra de generalização.** Mover para `_<familia>/` ou criar mixin/base só com 2+ ocorrências concretas: duplicar com 1 caso é mais barato que abstrair errado. Nas famílias, acomodar diferenças por hooks/atributos ou manter scraper próprio; nunca `if tribunal == "X"` no código compartilhado.
5. **Lint e tipos.** `# noqa` em `src/` só para exceção deliberada, com código completo e justificativa, e só se consta de `scripts/noqa_aceitos.toml` (o `lint-policy` confere); dívida de lint se corrige no código, não em `# noqa` nem em `ruff.toml`. O typecheck que reprova é o hook `mypy` do pre-commit (`uv run pre-commit run mypy --all-files`); `uv run mypy src` usa outro ambiente e não é gate.
6. **Documentação.** Se o pull request acrescenta funcionalidade, a documentação acompanha. Comportamento de portal ou API que entrega dado incompleto sem erro, descoberto, medido ou contornado no PR, entra em `docs/condutas-dos-sistemas.qmd` (ver [Condutas dos sistemas](#condutas-dos-sistemas)).
7. **Compatibilidade.** O pull request funciona em todos os sistemas operacionais e versões de Python suportados.
8. **API pública.** Preservar nomes canônicos e aliases deprecados. Ao alterar, deprecar ou remover uma API pública, seguir a [política de deprecação](#política-de-deprecação), incluindo anúncio da versão-alvo, migração e testes de compatibilidade ou rejeição.
9. **Changelog.** Efeito para quem usa a API pública ganha entrada em `[Unreleased]`; PR que muda `src/juscraper/` sem efeito público leva a etiqueta `sem-changelog` ([Changelog](#changelog)).
10. **Contribuidores.** Na primeira contribuição, quem abre o pull request roda nele `uv run python scripts/gerar_contribuidores.py`, que o acrescenta à seção Contribuidores do README; se o e-mail dos commits não for o noreply do GitHub, acrescenta antes a sua linha ao `.mailmap` (ver [Contribuidores](#contribuidores)).
11. **Idioma.** Commits, PRs, comentários de issue, revisões, docstrings de `src/` e arquivos de `docs/` em português. Commits e PRs levam a área no início (`TJMT: ...`, `fix(tjro): ...`).

## Antes de mexer em

Cada linha aponta o documento com as regras, o estado-alvo, a definição de pronto e os limites conhecidos da área.

| Área | Documento |
| --- | --- |
| Raspador novo: checklist do PR, script de captura, contratos, tabela de cobertura, página e notebook | [docs/_dev/novo-raspador.md](docs/_dev/novo-raspador.md) |
| Família eSAJ: tribunal eSAJ novo, hooks, busca `cjsg` e `cjpg` (páginas, passadas e janelas), filtros de seleção múltipla do formulário (comarca, relator, juiz prolator) e download do `cpopg` e do `cposg` (áreas fechadas) | [docs/_dev/esaj.md](docs/_dev/esaj.md) |
| Parâmetros, aliases, datas e paginação, como quem usa a biblioteca os vê | `docs/api-conventions.qmd` e [Política de deprecação](#política-de-deprecação) |
| Schemas pydantic: modelos, registro, paridade, wiring, tipos comuns (`InteiroSemBool`, `NoneUsaOPadrao`), colunas entregues, validação de entrada | [docs/_dev/schemas.md](docs/_dev/schemas.md) |
| Item vazio e texto em branco nos filtros que aceitam lista (`IdFiltro`, `SemItemVazio`) (área fechada) | [docs/_dev/schemas.md](docs/_dev/schemas.md) > **Item vazio e texto em branco nos filtros de lista** |
| Filtro pelo nome da opção do formulário ou de um catálogo (`Opcoes`), filtro de nomes que aceita um nome ou uma lista (`NomeOuLista`), portal com um intervalo de datas só (`UmaDataSoMixin`) (área fechada) | [docs/_dev/schemas.md](docs/_dev/schemas.md) > **Filtros pelo nome da opção** |
| Números de processo nas consultas (`id_cnj` dos `cpopg`/`cposg`, `numero_processo` do DataJud): número vazio ou inválido, tipo comum `IdCnjDoLote` (área fechada) | [docs/_dev/schemas.md](docs/_dev/schemas.md) > **Números de processo nas consultas** |
| Número do processo na saída dos `cjsg` e `cjpg`: formato CNJ, número anterior ao CNJ, exceções do gate `tests/test_processo_no_formato_cnj.py` (área fechada) | [docs/_dev/schemas.md](docs/_dev/schemas.md) > **Número do processo na saída** |
| Docstrings com filtros em `**kwargs` e a página de filtros gerada dos schemas (`docs/_filtros.py`) | [docs/_dev/docstrings.md](docs/_dev/docstrings.md) |
| HTTP, retry e perfis, corpo JSON, matriz de falhas, falha por linha, coleta parcial, download de PDF, célula da tabela de entrada | [docs/_dev/falhas.md](docs/_dev/falhas.md) |
| Pausa de `sleep_time` entre pedidos (`IntervaloEntrePedidos`) | [docs/_dev/falhas.md](docs/_dev/falhas.md) > **Pausa entre pedidos** |
| Laço de itens: item recusado sem consulta (`valido=` de `consultar_em_lote` e `coletar_linhas_por_item`, o item no `falha` do laço, célula vazia `(vazio)` no aviso) (área fechada) | [docs/_dev/falhas.md](docs/_dev/falhas.md) > **Item recusado sem consulta** |
| Estruturas do laço de itens: `LoteDeItens`, `ColetaPorItem`, `LoteEmDuasRodadas`, `Chamada` (área fechada) | [docs/_dev/falhas.md](docs/_dev/falhas.md) > **Estruturas do laço de itens** |
| Prazo total do pedido HTTP (`SessaoComPrazo`, `timeout` por leitura, sessão nova de raspador) | [docs/_dev/falhas.md](docs/_dev/falhas.md) > **Prazo total do pedido** |
| Peças do `_trf` (`download_pecas` no TRF5 e no TJPE) e peças baixadas com a consulta | [docs/_dev/falhas.md](docs/_dev/falhas.md) > **Falha por linha** > **Peças baixadas com a consulta** |
| Busca que o portal recusa (sem termo ou campo), página de bloqueio, sessão validada por captcha ou token | [docs/_dev/recusa-e-sessao.md](docs/_dev/recusa-e-sessao.md) |
| Extra opcional (import tardio, mensagem de instalação, extra ausente nos testes); thread worker, Playwright síncrono, Ctrl-C na espera pelo navegador (`rodar_em_thread_interrompivel`, `ctrl_c_na_espera`) | [docs/_dev/extras-e-navegador.md](docs/_dev/extras-e-navegador.md) |
| TLS de navegador (`core/tls_navegador.py`, `TLSNavegadorAdapter`) | [docs/_dev/tls-navegador.md](docs/_dev/tls-navegador.md) |
| Laço de páginas, `paginas` explícito, teto da contagem | [docs/_dev/paginacao.md](docs/_dev/paginacao.md) |
| Retomada (`retomada=`): pasta completa sem requisição (trava `tests/test_retomada_pasta_completa.py`) e escopo congelado (sem motor de divisão novo nem semântica de retomada por família) | [docs/_dev/retomada.md](docs/_dev/retomada.md) |
| Janela que vira listas: índice do portal (TJMG) e dia acima do teto subdividido (TJPA), gancho `listas_da_janela`, partição por faceta (`utils/facetas.py`, também no eproc do TJSP) (área fechada) | [docs/_dev/paginacao.md](docs/_dev/paginacao.md) > **Subdivisão do dia em listas** |
| Intervalo de data enviado ao backend (hora no limite, `range`, fuso, data mínima do portal e `PISO_DA_DATA`) | [docs/_dev/datas.md](docs/_dev/datas.md) > **Intervalo de datas enviado ao backend** |
| Data que o backend grava no lugar da que falta (01/01/1970, 30/12/1899, 01/01/1900, 01/01/0001) na saída do parse, `esvaziar_data_ausente` | [docs/_dev/datas.md](docs/_dev/datas.md) > **Data ausente na saída** |
| Leitura de HTML (`lxml.html`, `juscraper.core.html`, armadilhas de `.tail`/`is not None`, versão da libxml2) | [docs/_dev/leitura-de-html.md](docs/_dev/leitura-de-html.md) |
| Contagem de páginas e resultados em HTML; conferir resposta antes de ler (tipo da página, contagem ausente, página vazia ou repetida); casos em `tests/<sigla>/_conferencia.py` de raspador novo ou que passa a paginar | [docs/_dev/contagem-e-conferencia.md](docs/_dev/contagem-e-conferencia.md) |
| Falcão: divisão por data, retomada e HTTP 400 passageiro | [docs/_dev/falcao.md](docs/_dev/falcao.md) |
| `cjsg` do TJPA: catálogo dos filtros, data ausente gravada como 01/01/1970 (entrada, saída e subdivisão do dia acima do teto), valores com acento | [docs/_dev/tjpa.md](docs/_dev/tjpa.md) |
| `cjsg` do TJPE (área fechada) | [docs/_dev/tjpe.md](docs/_dev/tjpe.md) |
| `cposg` do TJMG (área fechada) | [docs/_dev/tjmg.md](docs/_dev/tjmg.md) |
| `cjsg` e `cjpg` do TJES: cores e campos de cada um, filtros de nome na `q`, termo entre parênteses, busca exata, colunas de nome aparadas (área fechada) | [docs/_dev/tjes.md](docs/_dev/tjes.md) |
| STM (qualquer método de `courts/stm/`) | [docs/_dev/stm.md](docs/_dev/stm.md) |
| Comportamento de portal ou API que entrega dado incompleto, trocado ou fora do filtro sem erro (descoberto, medido ou contornado) | [Condutas dos sistemas](#condutas-dos-sistemas) |
| Status dos raspadores (`status.toml`, tabelas do README e do site) | [docs/_dev/status-dos-raspadores.md](docs/_dev/status-dos-raspadores.md) |
| Seção Contribuidores do README, `.mailmap`, `contribuidores.toml`, crédito no CHANGELOG | [Contribuidores](#contribuidores) e [Changelog](#changelog) |

## Testes e CI

Os gates do CI dizem a regra quando reprovam; aqui ficam só os fatos que o código não mostra.

- **Ambiente.** Em worktree nova, `uv sync --extra dev` antes de qualquer `uv run`: começar por `uv run pre-commit` cria um ambiente sem o extra, e o `uv run pytest` seguinte falha com "Failed to spawn: pytest". Com mais de um diretório de `tests/`, `-n 4` (o `addopts` não liga o paralelismo); não acrescentar `-q`, que o `addopts` já tem. `uv run pytest` exclui `integration`; `-m ""` roda todas as camadas.
- **Quais testes rodar.** Mudança em `src/` roda os diretórios afetados mais `tests/test_*.py`, `tests/core` e `tests/utils` (cerca de 2 minutos): os gates de AST e de varredura do pacote ficam na raiz e nesses dois diretórios e reprovam mudanças pequenas. Mudança em `utils/` ou em docstring inclui `tests/test_filtros_so_nomeados.py` e `tests/test_docstring_griffe.py`.
- **Pre-commit.** No zsh, `F=$(git diff --name-only); uv run pre-commit run --files $F` passa um argumento só e os hooks respondem "Skipped" (parece verde, mas nada foi conferido): usar `git diff --name-only | xargs uv run pre-commit run --files`. O `--all-files` só vê arquivo rastreado (`git add -N` nos novos).
- **Dependências.** Depois de mudar uma dependência, `uv lock` e commitar o `uv.lock`. Piso novo ou mudado passa pela perna `pytest (py3.11, pisos das dependências)`; a receita para rodá-la localmente está no comentário do job, em `.github/workflows/tests.yml`.
- **Dados pessoais nos samples.** Samples ficam num repositório público: gravar só pelo `dump` dos scripts de `tests/fixtures/capture/`, que pseudonimiza (o docstring de `tests/fixtures/capture/_pseudonimizar.py` diz o que se troca, o que fica e como sair quando a captura recusa um lote).
- **Integração local.** Os testes `integration` e os notebooks rodam de IP residencial no Brasil: os tribunais bloqueiam os IPs dos runners, e o workflow `Integração` só roda por disparo manual (`gh workflow run integration.yml --ref <branch> -f tribunal=tjsp`). Ao mexer num tribunal, rodar antes do PR `uv run pytest tests/<nome> -m integration`, `uv run pytest --nbmake docs/notebooks/<nome>.ipynb --nbmake-timeout=300 --timeout=0` e `uv run pytest tests/test_release_date_filter.py -m release -k <nome>`. Extras: `uv sync --extra dev --extra docs --extra navegador --extra tls` (mais `uv run playwright install chromium`); TJMG e TRF6 pedem o extra `captcha`, que não instala no Python 3.15. `uv run python scripts/integration_report.py alvo-pr --base-ref origin/main` lista os tribunais que a branch toca; mudança em `core/http.py` pede a execução completa do workflow. O notebook se reexecuta de IP residencial e se commita com as saídas (`scripts/limpar_notebooks.py` tira o ruído); se o portal bloquear e a mudança for só de nome de coluna, vale editar o nome nas saídas, dizendo no PR que não foi reexecutado.
- **Portais que bloqueiam.** TJTO: esperar 15 minutos entre um comando de integração e o seguinte (o AWS WAF desafia depois de 6 ou 7 requisições em uns 10 minutos). TJRO: o firewall bloqueia o IP por horas depois de poucos pedidos; sondar com poucos pedidos e esperar horas depois de um bloqueio. TRF3 e `cposg` do TRF1 só respondem a TLS de navegador (`--extra tls`; o `curl` comum falha mesmo com o portal no ar). DataJud: a sobrecarga do cluster (HTTP 429) é falha do portal; conferir com `curl` antes de tratar como regressão.

## Código de conduta

O `juscraper` segue um [Código de Conduta](CONDUCT.md). Ao contribuir com o projeto, você concorda com os termos dele.

## Condutas dos sistemas

`docs/condutas-dos-sistemas.qmd` reúne, para quem usa dados do Judiciário sem programar, os comportamentos dos portais e das APIs que entregam dado incompleto, trocado ou fora do filtro sem dar erro: falta de padronização (formato e fuso de data, tamanho e numeração de página, códigos de tribunal, valores de filtro, codificação), contagem que é teto, falha com sinal de sucesso, filtro ignorado, resposta que muda entre chamadas e conteúdo escondido ou misturado.

- O PR que descobre, mede ou contorna uma conduta assim acrescenta o caso ao documento, ou atualiza o caso existente, no mesmo PR. Cada caso diz o que o sistema faz, por que passa despercebido e o efeito na pesquisa, com os números e a data da medição e o link para a issue ou o PR. O que o juscraper faz cabe numa frase no fim, junto da fonte.
- Quando a conduta muda ou some (o portal corrige, muda de endereço, passa a recusar), o caso ganha a data da mudança. A versão anterior fica quando ilustra mudança sem aviso, como o filtro de data do TJPA.
- Fica de fora o defeito que é só do juscraper (parser, heurística, regressão). O documento descreve o sistema, e não o histórico do pacote.
- O leitor não programa: termo técnico só com explicação, e código só em nome de campo ou valor que o leitor precise reconhecer.
- O documento é escrito para o leitor brasileiro sem formação técnica.
- O aviso de uma conduta que aparece em busca comum, sem indicar leitura quebrada nem pedido fora do esperado, ganha subclasse de `UserWarning` no `exceptions.py` do tribunal (`DecisoesNoEprocWarning` do TJSP, `EmentaPendenteWarning` do TJPR), que o `pyproject.toml` ignora em `filterwarnings` para os testes ao vivo não falharem com o dado do dia; um teste offline com sample real o captura com `pytest.warns(<classe>)`. O `filterwarnings` importa esse `exceptions.py` antes de a cobertura começar: ele e o `__init__.py` do pacote não importam o client nem outro módulo do juscraper (o do TJPA expõe o client por `__getattr__` tardio), o que `tests/test_filterwarnings_sem_import.py` confere; no #1138, o import do client derrubou a cobertura do CI de 98% para 91%. O aviso de leitura quebrada ou de pedido que não deu o esperado (campo que o parser não reconhece, teto, data fora do intervalo) continua `UserWarning` comum e vira erro nos testes.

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
2. Enquanto houver compatibilidade, emitir `DeprecationWarning` e testar tanto o aviso quanto o resultado ou payload equivalente ao uso canônico. Emitir o aviso por `juscraper.core.avisos.avisar`, que o atribui ao código de quem chamou a biblioteca sem `stacklevel` contado à mão; `warnings.warn` direto reprova em `tests/core/test_avisos.py`. O aviso deve orientar a migração; o changelog é a fonte das versões. O Python pode ocultar essa categoria por padrão: conferir a migração com `uv run python -W default::DeprecationWarning script.py`.
3. Como regra, publicar o aviso em pelo menos uma versão antes da remoção. Antes da 1.0, a próxima versão menor pode encerrar a transição; a partir da 1.0, reservar remoções de API estável para versões maiores. Exceções ao aviso prévio ficam restritas a APIs experimentais ou mudanças externas que tornem impossível manter o comportamento anterior, com motivo e impacto registrados no PR e no changelog. Correções de bugs não exigem preservar o comportamento incorreto.
4. No PR de remoção, conferir a versão anunciada, excluir a compatibilidade e atualizar testes, docstrings e guia de migração juntos. Testar que o uso antigo falha, sem ser ignorado pelos helpers que consomem `**kwargs`, e que a alternativa continua funcionando. Registrar em `Removed` de `[Unreleased]`, preservando entradas de versões já publicadas. Usar uma etapa `defunct`, com erro explicativo e indicação do substituto, somente quando a mensagem ajudar a migração; não manter wrappers sem prazo apenas para adiar a remoção.

### Limpeza da 0.7.0

Na 0.7.0, todos os aliases, valores e atalhos posicionais deprecados até então saíram de uma vez, inclusive os deprecados na 0.6.0 e os que tinham a 1.0 como alvo, por decisão do mantenedor: com a base de usuários ainda pequena, manter as duas formas custava mais que a migração. A lista está em `Removed` da 0.7.0, no `CHANGELOG.md`. Pela mesma decisão, saíram nela, sem versão publicada com aviso, o `JusbrScraper.auth_firefox()`, deprecado na própria 0.7.0, com o extra `firefox`, e os extras `waf`, `govbr`, `stf` e `tjmg`, trocados por um extra por recurso (`navegador` e `captcha`): um extra não tem como emitir `DeprecationWarning`, e esperar uma versão não avisaria ninguém. Pela mesma decisão, saíram nela, sem aviso, os nomes `id_*` dos filtros do TJRN, trocados pelos canônicos, e os filtros que o servidor ignora, achados na auditoria de 17/12/2026 (#1127): TJBA `tipo_decisoes_monocraticas`, TJPA `buscar_em` e `query_type`, TJRR `especie` e TJES `cjpg` `jurisdicao`. Também saíram os valores sem acento do `tipo` do TJPI (`"Acordao"`, `"Decisao Terminativa"`, `"Sumula"`), que a mesma auditoria tinha mantido com aviso. Deprecações novas seguem o fluxo acima.

## Changelog

- Registrar apenas efeitos para quem usa a API pública: funcionalidades, filtros, correções observáveis, breaking changes e deprecações. Deprecações incluem a tabela de aliases. Correção de docstring que orientava o usuário incorretamente também entra.
- Refatorações internas, testes, tooling e documentação sem efeito público não precisam de entrada. O workflow `Changelog` (`.github/workflows/changelog.yml`) reprova o PR que muda `src/juscraper/` sem tocar o `CHANGELOG.md`; quando a mudança não tem efeito público, a etiqueta `sem-changelog` dispensa a entrada.
- Seguir as categorias de Keep a Changelog já usadas no arquivo. Novas entradas ficam em `[Unreleased]`, acima das versões publicadas, que são imutáveis.
- Consolidar o mesmo efeito em uma entrada com a lista de tribunais afetados, inclusive em PRs com vários commits. Separar apenas quando o efeito divergir entre tribunais.
- Crédito: a entrada termina com "Contribuição de @login (#PR)" quando o PR é de quem não é mantenedor, e com "Relato de @login (#issue)" quando a mudança partiu da issue de outra pessoa que não é mantenedora. Várias issues ou PRs da mesma pessoa vão nos mesmos parênteses ("Relato de @login (#713, #714)"); créditos a pessoas diferentes vão em frases separadas. O `scripts/gerar_contribuidores.py` lê essas menções, e o PR que acrescenta uma delas roda o script (ver [Contribuidores](#contribuidores)).
- Agradecimentos: na publicação, a seção da versão termina com a subseção `### Agradecimentos`, uma linha por pessoa creditada nas entradas, fora os mantenedores. O `scripts/release.py` a acrescenta ao promover `[Unreleased]`, no formato `- @login: contribuição (#PR); relato (#issue)`. Até a 0.6.0 as entradas não traziam as menções de crédito: as versões com alguém a agradecer (0.1.0, 0.1.5, 0.4.0, 0.5.0 e 0.6.0) receberam a subseção uma única vez, em dezembro de 2026, única exceção à imutabilidade, e os relatos delas seguem em `contribuidores.toml`, que o script lê no lugar das menções.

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
