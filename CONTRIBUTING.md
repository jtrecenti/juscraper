# Como contribuir

Contribuições são bem-vindas. Este arquivo vale para quem contribui, humano ou agente de IA: comandos de desenvolvimento, regras de todo PR e fatos de teste que o código não mostra. As regras que um gate do CI impõe ficam na mensagem do próprio gate.

## Comandos

```console
$ uv sync --extra dev                  # em worktree nova, antes de qualquer `uv run`
$ uv run pre-commit install
$ uv run pytest -n 4 tests/<área afetada> tests/test_*.py tests/core tests/utils   # afetados + gates que varrem o pacote
$ git diff --name-only | xargs uv run pre-commit run --files                      # antes de concluir
```

Trabalhe numa branch de feature e abra pull request; nunca envie commits para a `main`. A suíte inteira roda no CI.

## Regras de todo PR

1. **Testes.** O PR inclui os testes que a mudança pede. Mudança em parser exige sample de resposta real e teste do formato afetado, com sample de cada tribunal da família em que o formato aparece. Samples só pelo script de `tests/fixtures/capture/<sigla>.py` (gate em `tests/test_samples_proveniencia.py`). Os nomes ficam no sample, porque são decisões e processos públicos; o `dump` zera CPF e OAB, troca o e-mail e o PDF de processo (`tests/fixtures/capture/_redigir.py`).
2. **Integração.** Teste que acessa rede leva o marker `integration`. Ao mexer num tribunal, rode a integração dele localmente antes do PR (ver Testes e CI).
3. **Refatoração.** Antes de refatorar um tribunal, seus contratos devem passar. Wiring de schema vai em PR separado do PR de contratos.
4. **Generalização.** Só mover para `_<familia>/` ou criar mixin/base com 2+ ocorrências concretas. Nas famílias, acomodar diferenças por hooks/atributos ou manter scraper próprio; nunca `if tribunal == "X"` no código compartilhado.
5. **Lint e tipos.** Dívida de lint se corrige no código, e a exceção deliberada leva motivo na linha (ver Lint e supressões). O typecheck que reprova é o hook `mypy` do pre-commit; `uv run mypy src` usa outro ambiente e não é gate.
6. **Documentação.** Funcionalidade nova leva documentação. Comportamento de portal ou API que entrega dado incompleto sem erro, descoberto, medido ou contornado no PR, entra em `docs/condutas-dos-sistemas.md` (ver Condutas dos sistemas).
7. **Compatibilidade.** Funciona em todos os sistemas operacionais e versões de Python suportados.
8. **API pública.** Preserve nomes canônicos e aliases deprecados; alterar, deprecar ou remover segue a Política de deprecação.
9. **Changelog.** Ver Changelog.
10. **Menos pedidos aos portais.** Todo raspador manda, no padrão, o menor número de pedidos que ainda traga o resultado completo (ver Pedidos aos portais).
11. **Idioma.** Commits, PRs, comentários de issue, revisões, docstrings de `src/` e arquivos de `docs/` em português. Commits e PRs levam a área no início (`TJMT: ...`, `fix(tjro): ...`).

## Testes e CI

- **Ambiente.** Começar por `uv run pre-commit` cria um ambiente sem o extra `dev`, e o `uv run pytest` seguinte falha com "Failed to spawn: pytest". Use `-n 4` com mais de um diretório de `tests/` e não acrescente `-q` (o `addopts` já tem). `uv run pytest` exclui `integration`; `-m ""` roda todas as camadas.
- **Quais testes rodar.** Mudança em `src/` roda os diretórios afetados mais `tests/test_*.py`, `tests/core` e `tests/utils` (cerca de 2 minutos): os gates de varredura do pacote ficam aí. Mudança em `utils/` ou em docstring inclui `tests/test_filtros_so_nomeados.py` e `tests/test_docstring_griffe.py`; mudança de API ou schema, `tests/schemas/`.
- **Teste offline não espera relógio real.** A pausa entre pedidos (`sleep_time`) sai com o fixture `pausas` (no módulo, `pytestmark = pytest.mark.usefixtures("pausas")`) ou com `relogio_do_intervalo(mocker)` de `tests/_helpers.py`; o backoff e outras esperas, com `mocker.patch("time.sleep")`; o prazo que precisa estourar de verdade (servidor local, thread), com o menor valor que ainda separa o caso certo do errado. A guarda de `tests/conftest.py` reprova o teste offline que soma mais de 0,3 s de `time.sleep` de verdade. Nos testes offline, o `TLSNavegadorAdapter` não monta: o `curl_cffi` (extra `[tls]`, instalado na perna dos pisos) pede pela libcurl, por fora do `responses` e da guarda de socket; o teste que o quer montado pede o fixture `tls_real`.
- **Testes de scripts, AST e contratos rápidos.** Teste de script em `scripts/` chama a função no próprio processo com `carregar_script` e `executar_main` (`tests/_tooling.py`), mantendo uma só chamada em subprocesso para provar a entrada CLI. Gate de AST em `tests/` usa `arvore_do_teste` (`tests/_ast_do_pacote.py`) e pode filtrar pelo texto antes de analisar, desde que o filtro só descarte o arquivo sem um trecho que todo achado contém; `ast.unparse` fica fora do caminho quente por nó. Fixtures de repositório Git ou banco SQLite só de leitura usam `scope="module"` (com `shutil.copytree` quando o teste grava na pasta). Contrato offline de paginação ou teto usa poucas páginas ou registros compactos quando o volume maior não altera a regra testada.
- **Estado-alvo da suíte (definição de pronto).** Cada item tem a conferência entre parênteses; a mutação é rotina manual por área (`scripts/mutacao.py`, instruções no docstring), fora do CI.
  - [x] Contrato que vale para vários tribunais fica num arquivo da raiz de `tests/`, parametrizado por tribunal, e entra em `TESTES_COMUNS_TRIBUNAIS`; `tests/<sigla>/` guarda só o que é do tribunal (revisão do PR).
  - [x] Todo tribunal está numa área de mutação com os próprios testes, e toda área de tribunal roda os testes comuns sem tirar nenhum pelo `fora` (`tests/test_mutacao_areas.py`).
  - [x] Gate que falha com o código reescrito pelo mutmut (lista as funções do pacote, que ganham as cópias `x_<função>__mutmut_<n>`, ou lê o fonte delas) fica num `*_gates.py`, que a mutação ignora; nenhuma área nomeia um `*_gates.py`, e o `fora` só tem o teste que não é gate e falha com o código reescrito (o do `stacklevel`), com o motivo (`tests/test_mutacao_areas.py`).
  - [x] Teste não guarda em cache o que o pacote devolve: o mutmut liga ao código só o teste que o chamou na coleta, e o teste que lê o resultado guardado por outro não roda contra os mutantes. O cache fica para AST, samples e docs (revisão do PR). A exceção é a saída dos parsers sobre os samples, que uma dúzia de contratos confere: `resultados_lidos` a lê uma vez por sessão, com `saida_guardada` (`tests/_saidas_guardadas.py`), que não guarda nada quando o mutmut roda a suíte (`tests/test_saidas_guardadas.py`).
  - [x] Teste repetido sai só com prova: a rodada de mutação da área antes e depois, no mesmo `src`, sem morto que vire sobrevivente, e a cobertura de linhas sem linha perdida. O teste que sozinho mata um mutante fica; gates, contratos de mensagem e testes de schema ficam mesmo sem matar mutante (tabela no PR).
  - [x] Helper repetido vai para `tests/_helpers.py` (páginas, samples, pedidos), `tests/_ast_do_pacote.py` (AST) ou `tests/_tooling.py` (scripts), e o comum a vários arquivos de teste, para um módulo `_<nome>.py`, sem import entre `test_*.py` (`tests/test_imports_entre_testes.py`).
- **Limites conhecidos da suíte.**
  - Nenhum gate acha o teste novo que lê o fonte fora de um `*_gates.py` nem o cache novo da saída do pacote: o primeiro aparece como `failed to collect stats` na rodada seguinte de mutação, e o segundo tira crédito dos testes em silêncio.
  - O gate de AST que passa com o código reescrito pode ficar num arquivo misto: roda na mutação sem matar mutante, e só custa tempo.
  - Contrato da raiz de `tests/` que vale para vários tribunais e não está em `TESTES_COMUNS_TRIBUNAIS` (`test_datas_na_saida.py`, `test_retomada_arquivo_apagado_contract.py`) não roda na mutação, e nenhum teste cobra a classificação dos arquivos da raiz.
  - Código que roda na importação (atributos de classe, metadados `Annotated` dos schemas) não é mutado: testes de schema e contratos de mensagem não têm prova por mutação.
  - O campo de lista de inteiros recusa `{1, " "}` pelo tipo, sem nomear o campo (`tests/schemas/test_filtro_de_lista_sem_item_vazio.py`).
- **Pre-commit.** No zsh, `F=$(git diff --name-only); ... --files $F` passa um argumento só e os hooks respondem "Skipped" (parece verde, mas nada foi conferido): use `xargs`. O `--all-files` só vê arquivo rastreado (`git add -N` nos novos).
- **Matriz do CI.** O check obrigatório é `Testes obrigatórios`, do workflow `Testes`, que junta as pernas abaixo. Evidência das escolhas: as 43 execuções com falha de 13/10 a 22/12/2026.
  - Em todo PR: Python 3.11 (o mínimo), 3.13 com cobertura (piso de 94%) e 3.15 (o máximo), a perna dos pisos das dependências (3.11) e o site. A 3.12 e a 3.14 rodam só em push na `main`: nenhuma falha foi só delas, e o único defeito de versão (o import que faltava numa anotação, que o PEP 649 esconde no 3.14+) reprovou também a 3.11. A perna dos pisos pegou 3 defeitos que nenhuma outra pegaria.
  - O Windows (3.13) roda em push na `main` e no PR que muda `src/`, `tests/` (inclusive os samples), `pyproject.toml`, `uv.lock`, `.gitattributes` (fim de linha dos samples no checkout do Windows) ou o `tests.yml`. Na estreia (#1077) achou 4 defeitos de `src/` que o Linux não pega. Os testes entram desde que o #1288, só de testes, pulou a perna e quebrou a `main`: o oráculo de um teste passou ao parser `lxml`, e a libxml2 do Windows lê a página do TJSC com mojibake. O `Testes obrigatórios` aceita a perna pulada só quando o job `caminhos` decidiu que o PR não a pede.
  - Os testes com o marcador `gate` rodam só na perna de cobertura. O marcador vai no arquivo de análise estática (texto ou AST) cujo resultado não depende da versão do Python nem do sistema e que custa o bastante para pesar no relógio das pernas; gate estático de poucos décimos de segundo fica sem ele, porque conferir caso a caso não se paga. Teste que confere o comportamento de `src/` (inclusive pelos parsers), chama subprocesso ou pode dar outro resultado em outra versão ou sistema fica sem o marcador e roda em todas as pernas; na dúvida, sem o marcador.
  - Quebra que só aparece no push da `main` (3.12, 3.14 ou Windows depois de um PR que não o pedia, como o que muda só `scripts/` ou `docs/`, que a suíte também lê) se corrige num PR novo, como qualquer falha da `main`.
- **Dependências.** Depois de mudar uma, `uv lock` e commite o `uv.lock`. Piso novo ou mudado passa pela perna `pytest (py3.11, pisos das dependências)`; a receita local está em `.github/workflows/tests.yml`.
- **Integração local.** Os tribunais bloqueiam os IPs dos runners: os testes `integration` e os notebooks rodam de IP residencial no Brasil, e o workflow `Integração` só roda por disparo manual (`gh workflow run integration.yml --ref <branch> -f tribunal=tjsp`). Antes do PR: `uv run pytest tests/<nome> -m integration`, `uv run pytest --nbmake docs/notebooks/<nome>.ipynb --nbmake-timeout=600 --timeout=0` e `uv run pytest tests/test_release_date_filter.py -m release -k <nome>`. Extras: `uv sync --extra dev --extra docs --extra navegador --extra tls` e `uv run playwright install chromium`; TJMG e TRF6 pedem também `--extra captcha`. `scripts/integration_report.py alvo-pr --base-ref origin/main` lista os tribunais que a branch toca; mudança em `core/http.py` ou `core/sessao.py` pede o workflow completo. O notebook se commita com as saídas (`scripts/limpar_notebooks.py` tira o ruído); se o portal bloquear e a mudança for só de nome de coluna, edite o nome nas saídas e diga no PR que não foi reexecutado.
- **Portais que bloqueiam.** TJTO: 15 minutos entre um comando de integração e o seguinte (o AWS WAF desafia depois de 6 ou 7 requisições em uns 10 minutos). TJRO: o IP fica bloqueado por horas depois de poucos pedidos. Eproc do TJSP (`eproc-consulta.tjsp.jus.br`): o HTTP 403 do Avi Vantage vem isolado, e passa em minutos, ou em todo POST da busca, por horas; o GET da página de pesquisa responde 200 no bloqueio e não serve para saber se ele acabou. O raspador repete o pedido recusado uma vez, 5 minutos depois. As medições e o ritmo ficam em `docs/pedidos-aos-portais.md`, "Coletas grandes no eproc do TJSP". TRF3 e `cposg` do TRF1 só respondem a TLS de navegador (`--extra tls`; o `curl` comum falha mesmo com o portal no ar); o 1º grau do TRF3 dá o 403 do sensor da Akamai a qualquer cliente desde 15/11/2026 (ver "Portais bloqueados" de `docs/setup.md`). DataJud: HTTP 429 é sobrecarga do portal; confira com `curl` antes de tratar como regressão.

## Lint e supressões

Estado-alvo, alcançado na #401: nenhuma dispensa temporária e nenhum caminho de supressão sem controle. Achado de ferramenta é de um de três tipos:

- **Estilo** (docstring, nome de parâmetro, formato): corrige-se.
- **Defeito ou cheiro** (argumento sem uso, acesso privado, `except` amplo, data sem fuso, código inalcançável): corrige-se no código, nunca com supressão.
- **Exceção legítima e permanente**: fica, com o motivo na linha (`# noqa: CÓDIGO - motivo`, `# pragma: no cover - motivo`; `# type: ignore[código]  # motivo`, `# pylint: disable=nome  # motivo`, `# nosec B105  # motivo`, `# nosemgrep: regra  # motivo`) ou num comentário sozinho logo acima. Depois do hífen, o mypy, o pylint e o bandit leriam o motivo como código; por isso, nesses, ele vai depois de outro `#`.

Cada caminho e o que o controla:

| Caminho | Controle |
| --- | --- |
| Régua do Ruff | Só no `pyproject.toml`. A política dos testes e dos scripts está fixada em `scripts/check_lint_policy.py`, que reprova entrada nova e `ruff.toml` em qualquer pasta. |
| `# noqa` | Com código (PGH004), sem sobra (RUF100), com motivo. Em `src/`, só os listados em `scripts/noqa_aceitos.toml`, com o critério, e a entrada sem uso reprova. Dispensa de arquivo inteiro (`# ruff: noqa`, `# pylint: skip-file`, `# mypy: ...`) reprova. |
| `# type: ignore` | Com código e sem sobra (`ignore-without-code` e `warn_unused_ignores` do mypy), com motivo. Os `overrides` do mypy só para pacote sem stub. |
| `# pylint: disable` | Com motivo; nome que o pylint não conhece reprova (`unknown-option-value`). |
| `# nosec`, `# nosemgrep` | Com o código do que dispensam e com motivo. O Semgrep varre `src/` inteira, sem base de achados aceitos. |
| `# pragma: no cover` | Com motivo. O `exclude_lines` da cobertura só tira o que nunca roda por desenho (`NotImplementedError`, `Protocol`, `abstractmethod`). |
| Complexidade | Teto 15 nas duas métricas, sem lista de exceção nem dispensa no fonte (`scripts/check_complexity.py`). |
| Lista de exceção de gate | O teste que varre o pacote, a suíte ou os samples aceita o caso deliberado numa lista, com o motivo. A lista só diminui: a entrada que o gate já não usa reprova, pela conferência do próprio gate ou por `exigir_sem_sobra` (`tests/_tooling.py`), e sai no PR que corrige o caso. Tabela de regra, que diz o que vale e não onde (o vocabulário de `tests/test_docs_lingua.py`, `MODULOS_SEM_ENCODING`), não é exceção. |
| Filtro de aviso | Aviso vira erro (`filterwarnings` do pytest). O filtro global do `pyproject.toml` só vale para aviso que a busca real emite sempre e que tem teste próprio, com o motivo acima. Nos testes, o filtro diz a mensagem que ignora; sem ela, leva motivo, que o `scripts/check_lint_policy.py` confere. |
| Aviso esperado no teste | `pytest.warns(Categoria, match=...)` quando o teste só confere que o aviso saiu; `warnings.catch_warnings(record=True)` quando confere que nenhum saiu, conta os avisos ou escolhe um entre vários. O `pytest.warns` devolve o aviso que não casa, que vira erro: o teste que espera dois avisos certos aninha dois `pytest.warns`. |
| Acesso privado nos testes (SLF001) | A regra vale nos testes. O teste passa pela API pública, com o HTTP mockado pelo `responses`. O acesso privado fica, com o motivo na linha, quando o ponto do teste é o interno (a matriz de `tests/_pontos_de_falha_*.py`, um cache) ou quando não há outro caminho; o acesso repetido vai para um helper com um só `noqa`, como `perfis_efetivos` (a política mesclada, sem acessor público) em `tests/_helpers.py`, onde também estão `resposta_falsa`, a `requests.Response` com o corpo pronto, e `erro_http`, o `HTTPError` com ela; `tests/test_resposta_falsa_pelo_helper.py` reprova a `Response` montada em outro arquivo. |

Limites conhecidos: a guarda confere que a exceção ainda casa com um caso, e não que o motivo continua certo. O motivo medido ao vivo (o filtro sem teste ao vivo por causa do token do PDPJ ou do WAF do TJTO) só se reconfere ao vivo. Que cada teste e cada `fora` de `scripts/mutacao.py` existe, confere `tests/test_mutacao_areas.py`; o motivo de cada `fora` só se confere rodando o mutmut.

Pronto quer dizer: `uv run ruff check`, `uv run python scripts/check_lint_policy.py`, `uv run python scripts/check_complexity.py`, o Semgrep e `pre-commit run --all-files` passam sem supressão nova sem motivo. Desligar uma regra no projeto inteiro é decisão de política e vai para discussão em issue, com a contagem de achados.

## Site

O site é gerado pelo Sphinx a partir das páginas em Markdown (MyST) de `docs/`, dos notebooks de `docs/notebooks/` e das docstrings, em português e linguagem simples: quem lê é pesquisador do Direito, não necessariamente quem programa. A página de cada tribunal (`docs/tribunais/`), a referência (`docs/reference/`) e a página de filtros saem do código a cada build, pelo `docs/_gerar.py`, e não se editam à mão. O site pede Python 3.13 ou mais novo: nas versões anteriores, o extra `docs` não instala o Sphinx, e o `.venv` precisa ser recriado com `uv sync -p 3.13 --extra dev --extra docs`. Para ver o site enquanto edita:

```console
$ uv sync --extra dev --extra docs
$ uv run sphinx-autobuild docs docs/_build/html --ignore "docs/tribunais/*" --ignore "docs/reference/*" --ignore "docs/_gerado/*"
```

A perna `site (Sphinx)` do CI gera o site com `-W`, e qualquer aviso (link quebrado, docstring mal formatada, notebook sem título) reprova; para conferir antes do push, `uv run sphinx-build -W --keep-going -d docs/_build/doctrees -b html docs docs/_build/html`.

## Condutas dos sistemas

O PR que descobre, mede ou contorna comportamento de portal que entrega dado incompleto, trocado ou fora do filtro sem erro acrescenta o caso a `docs/condutas-dos-sistemas.md` (ou atualiza o existente): o que o sistema faz, por que passa despercebido, o efeito na pesquisa, números com data da medição e link para a issue ou o PR; o que o juscraper faz cabe numa frase no fim. Conduta que muda ou some ganha a data da mudança. Defeito só do juscraper fica de fora. O leitor não programa: termo técnico só com explicação.

Aviso de conduta que aparece em busca comum, sem indicar leitura quebrada, ganha subclasse de `UserWarning` no `exceptions.py` do tribunal (`DecisoesNoEprocWarning`, `EmentaPendenteWarning`), ignorada em `filterwarnings` no `pyproject.toml`; um teste offline com sample real a captura com `pytest.warns`. Aviso de leitura quebrada ou de pedido que não deu o esperado continua `UserWarning` comum e vira erro nos testes.

## Filtro pelo nome da opção

O portal que compara o nome exato responde zero, sem erro, ao nome em outra caixa, sem acento ou que não existe, e quem pesquisa toma o zero por resposta. A regra para o usuário está em "Filtros pelo nome da opção", em `docs/api-conventions.md`. Definição de pronto do filtro que recebe o nome de uma opção:

- [ ] o nome casa sem diferença de caixa, acento e espaços, por `Opcoes` (`juscraper.common.opcoes`), e nunca por comparação própria do raspador (`tests/test_filtros_pelo_nome_gates.py`);
- [ ] o nome que não existe levanta erro antes da busca, com os mais parecidos (`tests/test_filtros_conferidos_contract.py`, para os que usam `juscraper.utils.catalogo`);
- [ ] a lista foi medida antes de recusar nome: ela é completa se as contagens somam a base ou se os nomes dos samples estão todos nela. A que não é vai com `completa=False`: o nome fora dela segue como veio, e a busca vazia avisa;
- [ ] a lista custa no máximo um pedido por raspador, feito na primeira busca que usa o filtro (`CatalogosLidos`), e nenhum na busca sem ele nem na `retomada` completa;
- [ ] o pedido da lista também espera o `sleep_time`: o raspador herda `CjsgComCatalogos` e passa as listas ao download por `_com_catalogos`, que põe a pausa em cada pedido, e entra em `_COM_PAUSA` no contrato (`tests/test_filtros_conferidos_contract.py`);
- [ ] a lista que vem vazia levanta `PaginaInesperadaError`, e não "nome que não existe";
- [ ] a descrição do campo no schema traz `PELO_NOME_DA_OPCAO`. Sem lista a consultar, traz `SEM_CONFERENCIA`, e a fonte entra na tabela "Filtros sem conferência do nome" de `docs/api-conventions.md`, com o motivo. O campo de texto que não recebe nome de opção vai em `NAO_E_NOME`. O gate reprova o que não tem uma das três (`tests/test_filtros_pelo_nome_gates.py`), mas não confere se a marca é verdadeira: isso é da revisão e do contrato.

## Pedidos aos portais

O padrão de cada método é o econômico, sem depender de o usuário ajustar. Ao escrever ou revisar uma coleta:

- [ ] a página é a maior que o portal serve com folga, medida ao vivo (tempo e peso na busca de texto mais pesado, contra o timeout), com a página 2 conferida contra a 1;
- [ ] nada que já veio é pedido de novo: lista de opções, página 1, arquivo baixado, coleta retomada, item repetido na entrada;
- [ ] um pedido por lista no lugar de um por item, quando a resposta da lista já traz o dado;
- [ ] a coleta para quando o total está completo, sem um último pedido só para descobrir que acabou;
- [ ] o ritmo do portal continua valendo: menos pedidos não autoriza pedidos em paralelo nem sem pausa, e não pode custar dado perdido nem página tão pesada que falhe e seja repetida;
- [ ] um teste conta os pedidos onde o número é o ponto (`tests/test_tamanho_da_pagina_contract.py`, para o tamanho da página). A página dos samples pode ser menor que a do raspador: o teste passa `tamanho_pagina`, ou, onde o tamanho é fixo, o fixture `paginas_dos_samples` o ajusta.

O tamanho fixo de página, sem parâmetro no schema, entra na identidade da pasta de `retomada` (`_opcoes_da_pasta`), e mudá-lo pede a entrada em `CAMPOS_ACRESCENTADOS` com o tamanho antigo: a pasta começada com outro tamanho pularia itens.

Os tamanhos medidos e as economias estudadas e descartadas, com o motivo, ficam em `docs/pedidos-aos-portais.md`. Antes de propor uma, confira ali; ao medir ou descartar outra, acrescente.

## Datas na saída

Coluna de data é a que o juscraper nomeia `data`, `data_*` ou `dt_*`, também nas tabelas aninhadas (`movimentacoes[].data`); a de data com hora, `data_hora` ou `data_hora_*`. Cada nome tem um tipo só em toda a biblioteca, porque `date` e `datetime` não se comparam e a junção entre tribunais (#12) depende disso. Em texto, a data ordena pelo dia, e o recorte por período e a junção dão resultado errado sem erro. O PR que cria ou muda uma confere:

- [ ] a data sai em `datetime.date` na coluna `data*`, nunca em texto nem em `datetime`;
- [ ] onde a fonte dá a hora, ela fica: a data com a hora sai em `datetime`, sem fuso (como a fonte a mostra), numa coluna `data_hora*` ao lado da `data*` (`data_distribuicao` e `data_hora_distribuicao`; `data` e `data_hora` nas movimentações; `dt_juntada` e `data_hora_juntada`). Com fuso (`Z`, `-03:00`), a data e a hora saem no horário de Brasília (`America/Sao_Paulo`, com o horário de verão histórico), pelos conversores do ISO abaixo; o offset fixo em `-03:00` erraria as datas até 2019. Onde a fonte só grava a meia-noite (`T03:00:00Z`), não há hora a guardar, e a `data_hora*` não se cria;
- [ ] a que falta, e o texto fora do formato, sai `NaT` na coluna e `None` na tabela aninhada (lista de dicionários numa célula); a fachada dos raspadores troca por `NaT` o `None` e o `NaN` que sobram na coluna de datas;
- [ ] o "zero" do sistema (30/12/1899, 01/01/1970) sai vazio, por `esvaziar_data_ausente` antes da conversão (ver `tests/test_data_ausente_na_saida.py`);
- [ ] o conversor é o do formato, de `juscraper.core.tabelas`: `coerce_br_date_columns` para `DD/MM/AAAA` e `coerce_iso_date_columns` para `AAAA-MM-DD`, e, onde a fonte dá a hora, `coerce_br_date_and_datetime_columns` e `coerce_iso_date_and_datetime_columns`, que leem o texto uma vez e preenchem a `data*` e a `data_hora*` ao lado (o `pd.to_datetime` esvazia no pandas 2 a data depois de 2262, infere o formato e levanta com fusos misturados no lote); na tabela aninhada e na linha montada célula a célula, `ler_data_br` e `ler_data_iso`, ou, com a hora, `ler_data_e_hora_br` e `ler_data_e_hora_iso`, de `juscraper.common.datas`;
- [ ] a conversão fica onde a tabela se monta, antes de a `retomada` gravá-la, e o schema de saída declara `date | None` na `data*` e `datetime | None` na `data_hora*`.

A guarda é `tests/test_datas_na_saida.py`: reprova a célula de coluna de data fora do tipo do nome nos samples de todo endpoint (e a coluna de outro nome que o Output declara `date` ou `datetime`, como `hora_inicio` do STM), e o campo `data*` de Output que não declara o tipo do nome, e o módulo de `src` que chama `pd.to_datetime`. As listas `DATAS_FORA_DO_TIPO` e `PD_TO_DATETIME_PERMITIDO` trazem as exceções, com o motivo, e só diminuem.

Limites conhecidos:

- o campo que a API repassa com o nome dela (`dataJulgamento`, `_raw`, `detalhes`, `@timestamp`), e o que vem dentro dele, sai como a API o manda;
- `data_crime` do `listar_processos` do STM é texto livre, com intervalos ("08/01/2010 a 08/01/2010");
- o `historico` do `cposg` do eSAJ é lista de células sem nome, em texto;
- o filtro de data do TJDFT, do TJES e do TJRN compara o dia em UTC, e a tabela traz o dia de Brasília: o registro das 21:00 às 23:59 de Brasília entra na janela do dia seguinte. A data sem hora que a fonte tira de um instante em UTC, como a assinatura do 1º grau do TJRN (`2026-11-20`, com a publicação em `2026-11-20T01:30:40.805Z`), sai como veio, o dia em UTC, porque sem a hora não há o que converter. O horário é o de Brasília, e não o do tribunal: no TJRN, cujo estado não tinha horário de verão, a hora das 02:00 às 02:59 UTC nos verões até 2019 sai no dia seguinte ao de Natal; no TJMT, a hora com fuso sai em Brasília, e a sem fuso, como a API a grava. A hora repetida no fim do horário de verão (23:00 às 23:59) sai igual nas duas vezes;
- o DataJud marca a hora dos movimentos com `Z`, mas ela é a local (medido no TJES): `tabela_movimentos` e o que sai dela não convertem;
- o PDPJ não diz o fuso da hora (`2020-04-22T19:28:49.17`): `data_hora*` sai como veio, sem conferência de que seja o horário de Brasília;
- a coluna de data que não passou pelo conversor e não tem nenhuma data sai com `None`, e não `NaT`: a fachada reconhece a coluna de datas pelo valor (a toda em `NaT` é de datas). A `data_hora*` da tabela vazia fica em `object`, e não em `datetime64`;
- a pasta de `retomada` gravada por uma versão anterior guarda as tabelas no tipo antigo e sem as colunas `data_hora*`.

## Texto na saída

O caractere invisível não aparece na tela e faz a busca por palavra falhar sem aviso: o travessão que sai como `\x96`, o espaço que sai como `\xa0`, o hífen discricionário no meio da palavra. A regra é uma só, `normalizar_texto` (`juscraper.common.texto`), e a fachada dos raspadores (`core/base.py`) a aplica a todo texto da tabela de todo método público, também nas listas e nos dicionários dentro das células, por `limpar_textos` (`juscraper.core.tabelas`). O raspador novo a recebe sem chamar nada.

O que ela troca: os controles C1 (U+0080 a U+009F) pelos caracteres do windows-1252, `\r\n`, `\r`, `\f` e `\x0b` por `\n` e `\xa0` por espaço; o hífen discricionário, os caracteres de largura zero, as marcas de direção, o BOM e os demais controles saem. Nenhum caractere visível muda.

O PR que cria ou muda um parser confere:

- [ ] ele não limpa o texto para a saída: nada de `.replace("\xa0", " ")` nem de `normalizar_texto` na coluna. O parser só chama `normalizar_texto` quando precisa do texto limpo para o ler (rótulo, expressão regular, comparação, pontas);
- [ ] ele traduz o C1 antes de separar ou aparar o texto: para `str.split`, `str.strip` e `str.splitlines`, o `\x85` ("…") é espaço ou fim de linha, e some. `parse_html`, `html_para_texto`, `texto_em_linhas` e `desfazer_mojibake` já traduzem; o parser que lê o JSON ou o HTML sem nenhuma delas chama `normalizar_texto` primeiro;
- [ ] a página em ISO-8859-1 se decodifica em `latin-1`, e não em `cp1252`, que levanta nos cinco bytes sem caractere (`0x81`, `0x8D`, `0x8F`, `0x90` e `0x9D`);
- [ ] a coluna que tem de sair como o portal a manda (HTML, RTF, base64, JSON da API) ou que guarda um caminho no disco casa com `COLUNA_CRUA`, em `juscraper.core.tabelas`, pelo nome (`*_html`, `*_rtf`, `_raw*`, `caminho_*`, `pecas`) ou por uma entrada nova, com o motivo ao lado;
- [ ] `desfazer_mojibake`, que adivinha, só entra na fonte em que o mojibake foi medido.

A guarda é `tests/test_texto_na_saida.py`: reprova o caractere invisível na saída de todos os samples de todo endpoint, e o parser que dá um texto com o controle C1 e outro com o caractere que ele representa.

Limites conhecidos:

- os cinco códigos C1 sem caractere no windows-1252 ficam como vieram. No SAJ do TJBA, o `\x81` aparece antes de `§` e de aspas; em 25/12/2026, nenhuma das cerca de 230 decisões baixadas o trazia, e sem amostra não se decide se ele sai;
- os `*_download` devolvem as páginas como o portal as manda, sem limpeza;
- a tabela que o usuário passa a um método em lote (`baixar_acordaos`) volta com o texto das colunas dela também limpo;
- a pasta de `retomada` guarda o texto como o parser o leu. A limpeza é feita na saída e vale também para as páginas gravadas por uma versão anterior, menos o `\x85` que aquela versão já tinha lido como espaço.

## Bloqueio anti-bot

Todo bloqueio de bot manager (Akamai, Cloudflare, CloudFront, AWS WAF, F5, WAF) sai como `BotChallengeBlockedError` ou subclasse. O PR que cria ou muda um chamador confere:

- [ ] o chamador passa `bot_manager` com o nome do bloqueador;
- [ ] a mensagem diz a saída que funciona para aquele bloqueio, conferida ao vivo e com data no comentário ao lado (aguardar, trocar de IP, conexão residencial no Brasil, os cabeçalhos de navegador, o extra `tls` ou `navegador`), ou diz que não há saída no juscraper;
- [ ] a mensagem padrão (aguardar alguns minutos ou trocar de IP) só serve ao bloqueio do IP; os outros passam `mensagem` própria;
- [ ] um teste offline confere a orientação da mensagem;
- [ ] o portal que bloqueia sem saída fica em "Portais bloqueados" de `docs/setup.md`, com a data da verificação.

Para achar os chamadores: `git grep -n "BotChallengeBlockedError(\|WafChallengeError(\|DesafioF5Error(" -- src`.

## Token gerado no navegador

Os portais que conferem o token de um CAPTCHA que um Chrome comum entrega sem desafio (o hCaptcha do `cjsg` do TSE, o reCAPTCHA v3 do `cpopg` do TJMS, o Turnstile do `cjsg` do TJGO) passam por `core/token_no_navegador.py`. O PR que cria ou muda um uso confere:

- [ ] a fonte descreve o CAPTCHA num `CaptchaNaPagina` (a página, `pronto`, `executar`, as esperas e `intervalo_entre_tokens`), com a data da medição de cada número no comentário ao lado;
- [ ] o raspador herda `TokenNoNavegadorMixin` e pede a função dos tokens a `self._gerador_de_token(captcha)`: o Chrome abre no primeiro token, serve às chamadas seguintes e fecha com `close()`, na saída do `with`, na coleta do raspador ou no fim do processo. Abrir o Chrome a cada chamada bloqueia: no TJGO, 14 aberturas em 7 minutos deixaram o IP sem resposta por uns 15 minutos (23/12/2026). A docstring do raspador diz que a janela fica aberta;
- [ ] a busca que o portal recusa tenta outro token até `TOKENS_POR_RECUSA` vezes e depois levanta uma subclasse de `CaptchaEsgotadoError` (`captcha_esgotado`); o Chrome que não dá o token sai `TokenDoCaptchaError` (`bloqueio_anti_bot`, encerra o lote), e a chamada seguinte abre outro Chrome. Sem navegador na máquina, sobe o `NavegadorIndisponivelError`, que não é bloqueio (`tests/test_navegador_ausente_contract.py`). O Chrome que já tinha dado um token e falha (a janela fechada entre duas chamadas) é trocado por um novo no mesmo pedido, uma vez, no core;
- [ ] o contrato offline troca só a página do Chrome, por `trocar_o_chrome_dos_tokens` (`tests/_helpers.py`), e a coleta completa da `retomada` não abre o Chrome (`tests/test_retomada_pasta_completa.py`);
- [ ] o teste de integração com várias buscas usa um raspador para a classe, com o Chrome aberto na fixture (`tests/tjgo/test_tjgo_cjsg.py`).

A guarda é `tests/core/test_token_no_navegador.py`: reprova o Chrome dos tokens criado fora do core (`ChromeDoCaptcha`, `_Chrome` e `ThreadDedicada` em outro módulo) e a contagem de tokens própria de uma fonte (`TOKENS_POR_*`); o intervalo entre tokens guardado fora do core reprova em `tests/core/test_pausa_entre_pedidos.py`.

Limites conhecidos:

- o laço que tenta outro token na recusa se repete nas três fontes (`_BuscaNoProjudi.pagina` do TJGO, `_fetch_page` do TSE, `_buscar` do eSAJ), com um detalhe próprio em cada uma (a sessão já autorizada do TJGO, o `uuidCaptcha` renovado do eSAJ, o token por tentativa HTTP do TSE); o helper comum só juntaria três linhas;
- cada raspador tem o seu Chrome: duas instâncias abrem dois, e `jus.scraper("tjgo").cjsg(...)` repetido numa linha abre um por chamada. O intervalo entre tokens vale para todas as instâncias do processo, mas não entre processos;
- o Chrome que o raspador deixa aberto no fim do processo é fechado sem espera, e a pasta temporária do perfil pode ficar no disco.
- com a janela minimizada por mais de uns 10 minutos, o Chrome freia os timers da página e o token demora mais (no TJGO, em 24/12/2026, a mediana passou de 2,7 s a 5,1 s, longe da espera de 60 s). As flags `--disable-backgrounding-occluded-windows`, `--disable-renderer-backgrounding` e `--disable-background-timer-throttling` evitam o freio, mas não entram enquanto nenhuma coleta perder token por ele: 132 de 132 tokens saíram, com e sem elas (`docs/captcha/tjgo_captcha.md`, "Medição (2026-12-24)").

## Download do inteiro teor

O método público é só o plural, em lote (`baixar_acordaos`, `baixar_sentencas`): para um documento, o usuário passa uma tabela de uma linha. O download de um documento é interno (`_baixar_acordao`). O método novo segue o do TJSC (`courts/tjsc/client.py` e `acordao.py`). Está pronto quando:

- [ ] o id da linha é conferido antes do pedido e levanta `EntradaInvalidaError` ou subclasse;
- [ ] o arquivo vai para `<diretorio ou download_path>/acordaos/<id>.<extensão>`, com o id que distingue o documento também em disco que não separa maiúsculas (o TJPB acrescenta o CRC-32);
- [ ] o download passa por `baixar_arquivo(destino, pedir)` ou, se só a resposta diz a extensão, por `baixar_com_extensao(pasta, nome, extensoes, pedir)`, de `core/download.py`. `pedir` faz o pedido com a pausa (`self.intervalo_entre_pedidos.pedido(...)`) e só devolve conteúdo conferido: outra resposta levanta erro, e nada é gravado;
- [ ] o documento que o portal não tem levanta uma exceção com `motivo = MOTIVO_NAO_ENCONTRADO`; a resposta que devia ser PDF e não é, uma `RespostaSemPdfError`; o bloqueio, `BotChallengeBlockedError`;
- [ ] o lote é um `baixar_em_lote` com o `DownloadEmLote` do tribunal, e os schemas herdam `InputBaixarDoCjsgBase` e `OutputBaixarAcordaosBase` (`schemas/lote.py`);
- [ ] o contrato offline cobre o arquivo já baixado (sem pedido), cada motivo de falha e a `retomada`, e o método entra nos registros que os gates de `tests/schemas` e `tests/core/test_download_path.py` cobram e nas listas de `retomada` de `docs/api-conventions.md`.

As guardas são `tests/core/test_download.py` (módulo que chama `gravar_arquivo` direto só passa em `GRAVACOES_DE_ARQUIVO`, com o motivo) e `test_download_publico_e_so_em_lote`, em `tests/schemas/test_schema_coverage_gates.py` (`baixar_*` público sem `retomada` reprova).

Fica de fora, de propósito:

- as exceções de documento não encontrado não têm base comum: cada uma guarda o id num atributo público de nome próprio (`uuid`, `hash`, `id_documento`), e a base só pouparia a linha do `motivo`. Para pegar todas, use `ErroComMotivo` e o `motivo`;
- `InputBaixarDoCjsgBase` serve só ao lote que recebe a tabela em `cjsg`, e `OutputBaixarAcordaosBase`, só ao que grava `caminho_acordao`. O STM, o TSE, o `baixar_sentencas` do eSAJ e o `baixar_pecas` do STF também usam `baixar_arquivo`, com pasta, entrada ou coluna próprias;
- as peças de `download_pecas` passam por `core/pecas.py`, e não por `baixar_arquivo`: o `pedir` delas também devolve a falha pronta, que vai para `pecas_falhas`;
- a pasta e a pausa ficam no client: a pausa muda por tribunal (o TJTO espera 120 s ou mais) e a pasta é uma linha.

## Política de deprecação

Estágios (por endpoint, parâmetro ou valor aceito; `stable` é o padrão): `experimental` pode mudar sem aviso, com registro no changelog; `stable` só quebra pelo fluxo abaixo; `superseded` tem alternativa recomendada mas segue suportado, sem aviso nem retirada prevista, e precisa passar a `deprecated` antes de sair; `deprecated` funciona e emite `DeprecationWarning` com a alternativa.

1. No PR que inicia a deprecação, justifique a quebra, liste os endpoints afetados e registre versão de início e versão-alvo em `Deprecated` de `[Unreleased]` no `CHANGELOG.md` (aliases: tabela nome antigo → canônico). Descreva a migração em `docs/api-conventions.md` ou na documentação do endpoint.
2. Emita `DeprecationWarning` por `juscraper.common.avisos.avisar` (nunca `warnings.warn` direto) e teste o aviso e o resultado equivalente ao uso canônico. Para ver o aviso: `uv run python -W default::DeprecationWarning script.py`.
3. Publique o aviso em pelo menos uma versão antes de remover. Antes da 1.0 a versão menor seguinte pode encerrar a transição; a partir da 1.0, remoção de API estável só em versão maior. Exceção (API experimental, ou mudança externa que impede manter o comportamento) com motivo e impacto no PR e no changelog.
4. No PR de remoção, confira a versão anunciada, exclua a compatibilidade e atualize testes, docstrings e guia de migração. Teste que o uso antigo falha, sem ser ignorado pelos helpers de `**kwargs`. Registre em `Removed` de `[Unreleased]`. Não mantenha wrapper sem prazo só para adiar a remoção.

## Changelog

- Registre em `[Unreleased]` só efeitos para quem usa a API pública (funcionalidades, filtros, correções observáveis, breaking changes, deprecações com a tabela de aliases), consolidando o mesmo efeito numa entrada com a lista de tribunais. Versões publicadas são imutáveis.
- PR que muda `src/juscraper/` sem efeito público leva a etiqueta `sem-changelog`; o workflow `Changelog` reprova o que não tem nem entrada nem a etiqueta.
- Crédito: termine a entrada com "Contribuição de @login (#PR)" se o PR é de quem não é mantenedor, ou "Relato de @login (#issue)" se a mudança partiu da issue de não mantenedor.

## Contribuidores

A seção Contribuidores do README é gerada por `scripts/gerar_contribuidores.py` (`git log`, CHANGELOG e `contribuidores.toml`). Na primeira contribuição, rode o script no próprio PR; se o e-mail dos commits não for o noreply do GitHub, acrescente antes a linha ao `.mailmap`. Agente novo com e-mail próprio entra em `excluidos` de `contribuidores.toml`; relato anterior à regra do CHANGELOG entra em `[[relatos]]`, só com evidência de que a issue levou a uma mudança.

## Código de conduta

O projeto segue o [Código de Conduta](CONDUCT.md).
