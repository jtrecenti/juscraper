# Docstrings de métodos públicos com kwargs

Parte do guia de desenvolvimento. O índice das áreas está em `CONTRIBUTING.md` > **Antes de mexer em**.

Métodos públicos que recebem filtros em `**kwargs` precisam documentá-los, pois `inspect.signature` não mostra os campos aceitos pelo schema. Escrever docstrings em português, no estilo Google (`Args:`, `Returns:`, `Raises:`), seguindo o método `EsajSearchScraper.cjsg` em `src/juscraper/courts/_esaj/base.py`. Para override com schema próprio, usar `TJSPScraper.cjsg` como referência.

Toda docstring do pacote segue o estilo Google, inclusive em funções de módulo e métodos sem filtros em `**kwargs`. O estilo numpy, com o título da seção sublinhado por traços (`Parameters` seguido de `----------` e entradas como `orgao : str`), sai quebrado na referência: o quartodoc lê as docstrings com o parser Google do griffe (`parser: google` em `docs/_quarto.yml`), que não reconhece essas seções e as publica como texto corrido, sem a tabela de parâmetros e com o tipo escrito à mão no lugar da anotação. O `quartodoc build` passa assim mesmo. O Ruff, configurado com `convention = "google"`, acusa `Returns` e `Raises` sublinhados como D416, por falta dos dois-pontos, mas não `Parameters` nem `Notes`, que não são nomes de seção do estilo Google; a correção é converter a docstring, não dispensar a regra. Quem reprova é `tests/test_docstring_griffe.py`, que recusa, em qualquer docstring do pacote, uma linha de texto seguida de uma linha só de `-` (três ou mais), inclusive com título próprio, como `Aliases deprecados`, e título em Markdown sublinhado.

O nome das seções que o estilo Google reconhece fica em inglês, porque é por ele que o griffe, parser usado pelo quartodoc, identifica a seção; `tests/test_docstring_secoes.py` reprova o nome traduzido, como `Argumentos:` ou `Retorno:`. Na seção de exemplos, escrever `Examples: Exemplo`: `Examples` faz o griffe ler as linhas `>>>` como código, e `Exemplo`, depois dos dois-pontos, é o título que a referência publica. Escrita só como `Exemplo:`, a seção vira texto livre, o Pandoc lê cada `>>>` como três citações aninhadas e o código sai colado num parágrafo, com aspas tipográficas. `tests/test_docstring_examples.py` reprova linha `>>>` fora dessa seção.

Em `Args:` e `Raises:`, a primeira linha de cada entrada traz o nome inteiro até os dois-pontos; nessas seções e em `Returns:`, as linhas de continuação levam recuo a mais. Em `Raises:`, uma exceção por entrada, repetindo a descrição quando ela for a mesma: numa entrada só, várias exceções separadas por vírgula viram um tipo único e, partidas em duas linhas, se perdem: o griffe guarda só a última ou descarta a seção inteira. Em `Returns:`, cada linha no recuo do item vira um retorno novo, e um único `pd.DataFrame` sai na referência como tabela de várias linhas; mais de um item só cabe em função que devolve `tuple`, um por elemento.

A entrada de `Returns:` traz só a descrição: o tipo vem da anotação de retorno da assinatura. Escrito antes dos dois-pontos, como em `pd.DataFrame: ...` ou `str: ...`, ele sai repetido na tabela. Só quando a assinatura não anota o retorno, escrever o tipo entre parênteses, como em `(dict[str, str]): ...`; numa função anotada, os parênteses sobrepõem a anotação. Sem anotação e sem parênteses, a referência sai sem tipo.

Em `Args:`, o parâmetro anotado na assinatura leva só o nome e a descrição, como em `pesquisa: Termo de busca livre.`: a referência mostra o tipo da anotação. Escrito entre parênteses, como em `pesquisa (str): ...`, ele se sobrepõe à anotação e passa a divergir dela na primeira mudança da assinatura. O tipo entre parênteses fica só para parâmetro sem anotação. Parâmetros anotados não se agrupam numa entrada (`inicio, fim: ...`): o griffe não acha o nome agrupado na assinatura e a referência sai sem tipo; escrever uma entrada para cada um. A descrição continua citando os valores aceitos, inclusive os deprecados, porque a anotação de um `Literal` aparece pelo nome do alias (`TipoDecisao`).

O `quartodoc build` passa em todos esses casos; quem reprova é `tests/test_docstring_griffe.py`.

Na API publicada (as classes de `quartodoc.sections` e os métodos públicos que a página delas mostra), todo parâmetro da assinatura tem entrada em `Args:`, inclusive `*args` e `**kwargs`, e todo retorno anotado, exceto `None`, tem seção `Returns:`: sem eles, a tabela da referência sai sem a linha, e o `quartodoc build` não avisa. O método com `**kwargs` também lista `TypeError` em `Raises:`, porque o schema recusa o nome desconhecido. Todo método principal publicado (fora stub, `*_download` e `*_parse`, que remetem a ele) traz `Examples: Exemplo`, com uma chamada curta e plausível, pelos nomes canônicos e sem depender de rede para fazer sentido (CNJ de exemplo como `"0000000-00.0000.0.00.0000"`, token como `"eyJhbGciOi..."`). Ficam de fora o stub (corpo só com a docstring e `raise NotImplementedError`) e o `*_download` com método principal, que remete a ele com `:meth:` (ver "Métodos de download"): neste, o `TypeError` e os parâmetros que a docstring do principal documenta, numa entrada de `Args:` ou num bullet de `**kwargs`, ficam documentados lá. Quem reprova é `tests/test_docs_secoes_publicadas.py`, que lê o pacote pelo griffe, como o quartodoc; o helper `tests/_api_publicada.py` diz o que a referência publica.

Na API publicada, a docstring é em português e com acento, inclusive a da classe (`"""Raspador do Tribunal de Justiça do Acre, ..."""`). `tests/test_docs_lingua.py` olha o texto corrido, fora de código entre crases, papel Sphinx, valor entre aspas, `Literal[...]`, nome de entrada de `Args:` e linhas `>>>`, e reprova palavra em inglês (`the`, `and`, `with`...), palavra que sem acento não existe em português (`nao`, `pagina`, `decisao`, a lista `SEM_ACENTO`, e todo final `-ao`, `-aos` e `-oes`) e alguns contextos de palavra que existe com e sem acento (`não e`, `não esta`, `API publica`). A lista é heurística: palavra nova que aparecer sem acento entra em `SEM_ACENTO`. Para acentuar em lote, partir das exclusões do próprio teste (`texto_corrido`, `_IDENTIFICADOR`): a primeira passada da acentuação de 28/11/2026 (#415) mudou nomes de parâmetro e valores de `Literal`. Também ficam de fora hosts (`jurisprudencia.tjpi.jus.br`), siglas com duas maiúsculas (`TREs` virou "Três") e ênclise (`conferi-la` virou "conferi-lá"); antes do regex, trocar `"""` por um marcador, senão o padrão de valor entre aspas engole a docstring de uma linha. Palavra que existe com e sem acento (`e`/`é`, `esta`, `publica`, `tem`/`têm`) só se decide pelo contexto, à mão. Rodar `tests/schemas/test_docstring_parity.py` logo depois do script. O stub publicado diz no resumo que o endpoint não está implementado e lista o `NotImplementedError` em `Raises:`:

```text
"""Consulta processual de primeiro grau: não implementada para o TJBA.

Raises:
    NotImplementedError: Sempre; o endpoint ainda não existe neste raspador.
"""
```

As docstrings fora da API publicada (módulos internos, funções de `parse.py` e `download.py`) ainda não seguem essa regra, e o teste não as cobre (#415).

## Filtros e aliases

- Listar em `**kwargs` os filtros do schema correspondente, com os mesmos nomes e tipos (ver "Tipo dos filtros em `**kwargs`" abaixo); citar o schema em `See Also:`, com A maiúsculo, porque é o nome de seção que a regra D405 do Ruff aceita e arquivo novo não tem dispensa dela. Mudanças de campos e docstring devem entrar juntas.
- Acrescentar a semântica que o modelo não expressa: interpretação do filtro, formato exigido pelo backend e exemplo de uso. Indicar nomes de campos do backend quando isso explicar por que um filtro exige IDs internos.
- Documentar defaults não óbvios e o significado de `None` para cada filtro; não presumir que todo campo seja opcional.
- Enquanto um endpoint aceitar alias deprecado (`pop_deprecated_alias`, `resolve_deprecated_alias`), listá-lo em seção própria, informando o `DeprecationWarning` sem remover o campo canônico da documentação.

Estrutura para o método principal, adaptando parâmetros explícitos, filtros e exceções ao endpoint:

```text
"""Pesquisa jurisprudência de segundo grau do tribunal.

<Efeitos específicos, como delegação e limpeza de downloads.>

Args:
    pesquisa: <Semântica e restrições da busca; o tipo vem da assinatura.>
    paginas: Páginas 1-based; None busca todas.
    **kwargs: Filtros aceitos por :class:`<InputDoEndpoint>`:

        * ``<campo_do_schema>`` (<tipo>): <Semântica do filtro.>

Raises:
    TypeError: Quando todos os erros são kwargs desconhecidos.
    ValidationError: Para os demais erros de validação do schema.
    <ExcecaoEspecifica>: <Condição validada antes do pydantic.>

Avisos:
    ``<CategoriaDoAviso>``: <Condição em que o método emite o aviso.>

Returns:
    <Colunas principais e significado do resultado, sem o tipo, que vem
        da assinatura; a continuação leva recuo a mais.>

Examples: Exemplo
    >>> <Chamada pública válida, usando nomes canônicos.>

See Also:
    :class:`<InputDoEndpoint>`: fonte dos filtros aceitos.
"""
```

Avisos que o método emite com `warnings.warn` vão em `Avisos:`, em texto livre e só quando houver o que documentar. Não usar `Warns:`, a seção do estilo Google para isso: o quartodoc, até a 0.11.1, não a renderiza, o `quartodoc build` termina em `NotImplementedError: Unsupported type: ...DocstringSectionWarns` e o site deixa de ser publicado. `Avisos:` sai na referência como cabeçalho seguido do texto da seção, como `Aliases deprecados:`. Para conferir antes do PR: `uv sync --extra dev --extra docs` e `cd docs && uv run quartodoc build`. O `quarto render` local não serve para conferir: em 28/11/2026 (Quarto 1.10.18) terminou em menos de 1 s, sem gerar `_site/`, e acrescentou `**/*.quarto_ipynb` ao `docs/.gitignore`. Ler os `.qmd` gerados em `docs/reference/` (os papéis Sphinx aparecem crus ali, porque o `sphinx_roles.lua` só roda no render; apagar antes os que sobraram de outras branches, ignorados pelo git) e, para o HTML final, o site publicado, que o workflow `Docs - Publish` refaz a cada push na `main`.

Uma lista em Markdown (itens com `*` ou `-`) só sai como lista se tiver linha em branco antes ou abrir uma seção que o griffe reconhece; colada a uma linha de texto, o Pandoc a junta ao parágrafo, com os `*` no meio da frase. Por isso o título da seção de aliases é exatamente `Aliases deprecados:`, sozinho na linha e sem linha em branco logo abaixo (com ela, o griffe também não abre a seção): com texto a mais, como `Aliases deprecados (popados com DeprecationWarning):`, o griffe não o reconhece e a lista de aliases sai como texto corrido. Pelo mesmo motivo de título publicado, a seção de remissões é `See Also:`, com A maiúsculo: o título da página copia o da docstring, e `See also:` sairia diferente das demais. `tests/test_docstring_griffe.py` reprova a lista colada ao texto, em texto livre e em seção como `Aliases deprecados:` e `Avisos:`, e qualquer título `Nome:` que o griffe deixa de abrir como seção por causa de linha em branco abaixo dele ou da falta dela acima (o griffe registra o caso em DEBUG como "Possible section skipped" ou "Possible admonition skipped"); `tests/test_docs_interlinks.py` reprova `See also:`. Ainda sai como texto corrido a lista de filtros dentro da entrada `**kwargs:` de `Args:`, porque o quartodoc publica cada parâmetro numa célula de tabela, que não comporta lista; a forma de corrigir isso está em aberto.

Em `See Also:`, o quartodoc transforma cada papel Sphinx, como `` :class:`InputCJSGTJMG` ``, em link Markdown, e quem resolve esse link é o filtro `interlinks`, guardado em `docs/_extensions/interlinks/` e declarado em `docs/_quarto.yml` depois de `quarto`. Com o nome curto, que é a convenção, o papel sai na referência como código, sem link, exceto `:meth:`, descrito abaixo. Um nome com dígito, como `InputCJSGTRF5`, fica fora da conversão do quartodoc e passa pelo `docs/sphinx_roles.lua`, descrito abaixo, com o mesmo resultado. O título `See Also:` ocupa a linha sozinho, com linha em branco acima e o conteúdo recuado logo abaixo; fora disso o griffe lê o bloco como texto e a seção não aparece na referência. `tests/test_docs_interlinks.py` reprova o título fora do formato e o `docs/_quarto.yml` sem o filtro; o CI roda esses testes no workflow `Testes`.

Fora de `See Also:`, e dentro dela quando o nome tem dígito, o quartodoc deixa o papel como está, e o Markdown o publicaria cru, `:meth:` seguido do nome em código. É o caso da linha `**kwargs: Filtros aceitos por` do modelo acima, da referência ao método principal nos pares de download e do texto livre. Quem converte esses papéis é `docs/sphinx_roles.lua`, filtro do projeto declarado em `docs/_quarto.yml` entre `quarto` e `interlinks`: ele escreve o mesmo link que o quartodoc escreve em See Also, então as duas seções saem iguais, e aceita nome com dígito. O filtro reconhece só os papéis da tabela `ROLES` dele, sem letra ASCII, dígito ou sublinhado colado antes; fora disso o papel sai cru. O nome também não pode ter título explícito, como `` :meth:`texto <alvo>` ``, nem dois-pontos, porque o `interlinks` não os interpreta e a página mostra código com o texto errado ou vazio. `tests/test_docs_papeis_sphinx.py` reprova esses casos em qualquer docstring do pacote, de módulo, classe, função ou atributo, e o `docs/_quarto.yml` sem o filtro ou com ele fora de ordem. As pernas da suíte offline rodam esse gate sem o Quarto e pulam o teste que executa o filtro real; a perna `pytest (filtro Lua no Quarto)` do workflow `Testes` o roda com o Quarto do `docs.yml` (ver `testes.md` > **Rodar os testes localmente**). Quem alterar `docs/sphinx_roles.lua` pode rodar antes `uv run pytest tests/test_docs_papeis_sphinx.py` com o Quarto instalado.

O `:meth:` com nome curto, como `` :meth:`cjsg` ``, vira link para o método da classe que a página documenta, nas duas seções, porque o filtro qualifica o nome pela classe antes de o `interlinks` procurá-lo. Isso só funciona quando o método é público e definido na própria classe, que é o que o quartodoc documenta; herdado ou privado sai como código, sem aviso no build, e `tests/test_docs_papeis_sphinx.py` reprova esse caso nas classes publicadas. O nome curto é, então, a forma certa de citar outro método da mesma classe, inclusive o método principal num par `*_download`. Método de outra classe pede o caminho completo, `` :meth:`juscraper.courts.tjsp.client.TJSPScraper.cjsg` ``, e só vira link se a classe estiver na referência (com `~` na frente, o texto do link mostra só o nome do método); nome com ponto mas sem o caminho completo, como `` :meth:`EsajSearchScraper.cjsg` ``, sai como código.

## Tipo dos filtros em `**kwargs`

Os filtros em `**kwargs` não têm anotação, então o tipo entre parênteses de cada bullet é o que a referência mostra, e ele copia o que o schema aceita:

- a anotação do campo, com `| None` quando o campo aceita `None` (`str | None`, `bool`, `Literal["T", "R"]`);
- o `json_schema_input_type` do `BeforeValidator`, quando o campo o declara: em `IdFiltro`, `int | str | list[int | str] | None`;
- `str | date | None` nos campos de data que o cliente converte de `date` antes do pydantic: os de `DATE_CANONICAL` (`src/juscraper/utils/params.py`) e, no Falcão, `data_juntada_*` (`datetime` é subclasse de `date`; a descrição cita os dois).

`Literal` curto vai por extenso, em aspas duplas: `Literal["ementa", "inteiro_teor"]`. Quando ele não cabe na linha do bullet, escrever o nome do alias definido no módulo do schema ou do scraper, como `BaseCJSGTRF3` no TRF3 ou `CompetenciaAceita | None` no TJRJ, e listar os valores na descrição: a referência mostra o nome como texto, sem link nem valores. Valores deprecados não entram no tipo.

Campo que aceita mais do que a anotação por um `field_validator(mode="before")` ou por conversão no cliente, como o `int` que o TJRJ converte em `str`, entra em `AMPLIADOS` de `tests/schemas/test_docstring_parity.py`, com o tipo aceito e o motivo, pela classe que declara o validador.

## Métodos de download

Exemplos e a lista de filtros ficam no método principal, como `cjsg` ou `cjpg`. O par `*_download` descreve somente suas diferenças, como `diretorio` e o retorno do caminho, e remete ao principal sempre com a mesma frase, em geral logo depois do resumo:

```text
Aceita os mesmos parâmetros de :meth:`cjsg`; veja lá a lista completa.
```

Isso evita manter uma segunda lista que pode divergir do schema, e a remissão se lê igual em todas as páginas. Diferença do download vem na frase seguinte, como "Levanta nos mesmos casos de :meth:`cjsg`.". A frase só vale quando o principal tem a lista que ela promete, numa seção `Aliases deprecados:` ou em bullets de filtros na entrada `**kwargs`. O `cpopg_download` do PJe (TRF1, TRF5, TJPE), do TRF3 e do TRF6 e o `cposg_download` do TRF3 e do TJMG não têm essa lista no principal e recusam parâmetros dele (`download_pecas`, `diretorio`): documentam os próprios parâmetros em `Args:` e citam o principal com `:meth:`. Eles ficam em `DOWNLOAD_SEM_FRASE`, em `tests/schemas/test_docstring_parity.py`, cada um com o motivo. O `*_parse` diz de onde vem a entrada citando o `*_download` irmão com `:meth:`, em geral na entrada de `Args:` (`resultados_brutos: Lista devolvida por :meth:`cjsg_download`.`).

## Cobertura de paridade

`tests/schemas/test_docstring_parity.py::test_docstring_lists_schema_fields` confere, nos endpoints de `CASES`, que cada campo do schema está documentado: o parâmetro explícito da assinatura numa entrada de `Args:`, o filtro de `**kwargs` num bullet com o mesmo nome, sem bullet a mais.

`CASES` não é escrito à mão: sai dos mapas `EXPECTED_COURT_SCHEMAS` e `EXPECTED_AGGREGATOR_SCHEMAS` de `tests/schemas/_registro.py`, um caso por método com `**kwargs`, na classe que o define. `test_metodo_publico_com_kwargs_tem_paridade_registrada` reprova método público com `**kwargs` de qualquer classe na hierarquia de um raspador registrado em `juscraper._SCRAPERS` (inclusive base e mixin) que não esteja em `CASES` nem em `SEM_PARIDADE`. Método novo com schema entra no mapa; `SEM_PARIDADE` é só para quem não tem filtros a conferir, com o motivo. Stubs e `*_download` ficam de fora (estes, com o teste de remissão, abaixo).

`test_docstring_declares_schema_types` aplica aos mesmos casos as regras de "Tipo dos filtros em `**kwargs`".

`test_download_docstring_references_toplevel` exige, em todo método público `*_download` cujo método principal (o mesmo nome sem `_download`) recebe `**kwargs`, a frase de remissão acima, com o texto corrido (a quebra de linha não conta); nos de `DOWNLOAD_SEM_FRASE`, só o `:meth:` para o principal. `test_download_sem_frase_nao_tem_entrada_obsoleta` reprova entrada de `DOWNLOAD_SEM_FRASE` que deixou de ser par. Os pares saem do próprio pacote, em `DOWNLOAD_REFERENCE_CASES`, sem registro manual. `test_parse_cita_o_download` exige, em todo `*_parse` público com `*_download` irmão, o `:meth:` para ele. Se houver necessidade de listar filtros também em um download, justificar a exceção no PR e estender `_casos` para que a lista tenha cobertura de paridade.

Executar `uv run pytest tests/schemas/test_docstring_parity.py` após alterar esses contratos.
