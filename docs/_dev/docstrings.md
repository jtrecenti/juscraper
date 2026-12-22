# Docstrings de métodos públicos com kwargs

Parte do guia de desenvolvimento. O índice das áreas está em `CONTRIBUTING.md` > **Antes de mexer em**.

Métodos públicos que recebem filtros em `**kwargs` precisam documentá-los, pois `inspect.signature` não mostra os campos aceitos pelo schema. Escrever docstrings em português, no estilo Google (`Args:`, `Returns:`, `Raises:`), seguindo o método `EsajSearchScraper.cjsg` em `src/juscraper/courts/_esaj/base.py`. Para override com schema próprio, usar `TJSPScraper.cjsg` como referência.

Toda docstring do pacote segue o estilo Google, inclusive em funções de módulo e métodos sem filtros em `**kwargs`. O estilo numpy, com o título da seção sublinhado por traços (`Parameters` seguido de `----------` e entradas como `orgao : str`), sai quebrado na referência: o quartodoc lê as docstrings com o parser Google do griffe (`parser: google` em `docs/_quarto.yml`), que não reconhece essas seções e as publica como texto corrido, sem a tabela de parâmetros e com o tipo escrito à mão no lugar da anotação. O `quartodoc build` passa assim mesmo. O Ruff, configurado com `convention = "google"`, acusa `Returns` e `Raises` sublinhados como D416, por falta dos dois-pontos, mas não `Parameters` nem `Notes`, que não são nomes de seção do estilo Google; a correção é converter a docstring, não dispensar a regra. Quem reprova é `tests/test_docstring_griffe.py`, que recusa, em qualquer docstring do pacote, uma linha de texto seguida de uma linha só de `-` (três ou mais), inclusive com título próprio, como `Aliases deprecados`, e título em Markdown sublinhado.

O nome das seções que o estilo Google reconhece fica em inglês, porque é por ele que o griffe, parser usado pelo quartodoc, identifica a seção; `tests/test_docstring_secoes.py` reprova o nome traduzido, como `Argumentos:` ou `Retorno:`. Na seção de exemplos, escrever `Examples: Exemplo`: `Examples` faz o griffe ler as linhas `>>>` como código, e `Exemplo`, depois dos dois-pontos, é o título que a referência publica. Escrita só como `Exemplo:`, a seção vira texto livre, o Pandoc lê cada `>>>` como três citações aninhadas e o código sai colado num parágrafo, com aspas tipográficas. `tests/test_docstring_griffe.py` reprova linha `>>>` fora dessa seção.

Em `Args:` e `Raises:`, a primeira linha de cada entrada traz o nome inteiro até os dois-pontos; nessas seções e em `Returns:`, as linhas de continuação levam recuo a mais. Em `Raises:`, uma exceção por entrada, repetindo a descrição quando ela for a mesma: numa entrada só, várias exceções separadas por vírgula viram um tipo único e, partidas em duas linhas, se perdem: o griffe guarda só a última ou descarta a seção inteira. Em `Returns:`, cada linha no recuo do item vira um retorno novo, e um único `pd.DataFrame` sai na referência como tabela de várias linhas; mais de um item só cabe em função que devolve `tuple`, um por elemento.

A entrada de `Returns:` traz só a descrição: o tipo vem da anotação de retorno da assinatura. Escrito antes dos dois-pontos, como em `pd.DataFrame: ...` ou `str: ...`, ele sai repetido na tabela. Só quando a assinatura não anota o retorno, escrever o tipo entre parênteses, como em `(dict[str, str]): ...`; numa função anotada, os parênteses sobrepõem a anotação. Sem anotação e sem parênteses, a referência sai sem tipo.

Em `Args:`, o parâmetro anotado na assinatura leva só o nome e a descrição, como em `pesquisa: Termo de busca livre.`: a referência mostra o tipo da anotação. Escrito entre parênteses, como em `pesquisa (str): ...`, ele se sobrepõe à anotação e passa a divergir dela na primeira mudança da assinatura. O tipo entre parênteses fica só para parâmetro sem anotação. Parâmetros anotados não se agrupam numa entrada (`inicio, fim: ...`): o griffe não acha o nome agrupado na assinatura e a referência sai sem tipo; escrever uma entrada para cada um. A descrição continua citando os valores aceitos, inclusive os deprecados, porque a anotação de um `Literal` aparece pelo nome do alias (`TipoDecisao`).

O `quartodoc build` passa em todos esses casos; quem reprova é `tests/test_docstring_griffe.py`.

Na API publicada (as classes de `quartodoc.sections` e os métodos públicos que a página delas mostra), todo parâmetro da assinatura tem entrada em `Args:`, inclusive `*args` e `**kwargs`, e todo retorno anotado, exceto `None`, tem seção `Returns:`: sem eles, a tabela da referência sai sem a linha, e o `quartodoc build` não avisa. Em `Raises:`, descreva as condições em que o usuário precisa tratar o erro. A presença de `**kwargs` por si só não exige repetir `TypeError`. Todo método principal publicado (fora stub, `*_download` e `*_parse`, que remetem a ele) traz `Examples: Exemplo`, com uma chamada curta e plausível, pelos nomes canônicos e sem depender de rede para fazer sentido (CNJ de exemplo como `"0000000-00.0000.0.00.0000"`, token como `"eyJhbGciOi..."`). Ficam de fora o stub (corpo só com a docstring e `raise NotImplementedError`) e o `*_download` com método principal, que remete a ele com `:meth:` (ver "Métodos de download"): neste, os parâmetros que a docstring do principal documenta, numa entrada de `Args:` ou num bullet de `**kwargs`, ficam documentados lá. Quem reprova é `tests/test_docs_secoes_publicadas.py`, que lê o pacote pelo griffe, como o quartodoc; o helper `tests/_api_publicada.py` diz o que a referência publica.

Na API publicada, a docstring é em português e com acento, inclusive a da classe (`"""Raspador do Tribunal de Justiça do Acre, ..."""`). `tests/test_docs_lingua.py` olha o texto corrido, fora de código entre crases, papel Sphinx, valor entre aspas, `Literal[...]`, nome de entrada de `Args:` e linhas `>>>`, e reprova palavra em inglês (`the`, `and`, `with`...), palavra que sem acento não existe em português (`nao`, `pagina`, `decisao`, a lista `SEM_ACENTO`, e todo final `-ao`, `-aos` e `-oes`) e alguns contextos de palavra que existe com e sem acento (`não e`, `não esta`, `API publica`). A lista é heurística: palavra nova que aparecer sem acento entra em `SEM_ACENTO`. Para acentuar em lote, partir das exclusões do próprio teste (`texto_corrido`, `_IDENTIFICADOR`): a primeira passada da acentuação de 28/11/2026 (#415) mudou nomes de parâmetro e valores de `Literal`. Também ficam de fora hosts (`jurisprudencia.tjpi.jus.br`), siglas com duas maiúsculas (`TREs` virou "Três") e ênclise (`conferi-la` virou "conferi-lá"); antes do regex, trocar `"""` por um marcador, senão o padrão de valor entre aspas engole a docstring de uma linha. Palavra que existe com e sem acento (`e`/`é`, `esta`, `publica`, `tem`/`têm`) só se decide pelo contexto, à mão. Rodar `tests/schemas/test_docstring_parity.py` logo depois do script. O stub publicado diz no resumo que o endpoint não está implementado e lista o `NotImplementedError` em `Raises:`:

```text
"""Consulta processual de primeiro grau: não implementada para o TJBA.

Raises:
    NotImplementedError: Sempre; o endpoint ainda não existe neste raspador.
"""
```

As docstrings fora da API publicada (módulos internos, funções de `parse.py` e `download.py`) ainda não seguem essa regra, e o teste não as cobre (#415).

## Filtros e aliases

O schema pydantic é a fonte única dos filtros de `**kwargs`. A página [Filtros](../filtros.qmd) tem uma seção por schema `Input*` de método com `**kwargs`, com os campos fora da assinatura do método, o tipo aceito, o padrão, o limite (`ge`/`le`) e a descrição. Quem a gera é `docs/_filtros.py`, que tira os pares (raspador, método, schema) do registro dos testes (`EXPECTED_COURT_SCHEMAS` e `EXPECTED_AGGREGATOR_SCHEMAS` de `tests/schemas/_registro.py`): schema novo no registro já ganha a seção. A âncora é o nome do schema (`filtros.qmd#InputCJSGTJSP`), e não o raspador, porque o método herdado, como o `cjsg` dos cinco eSAJ-puros, tem uma docstring só.

Na docstring, a entrada `**kwargs` remete à seção e cita o schema, e o método fica com o que é próprio da chamada (combinação recusada, o que o portal faz com o filtro, efeito no download):

```text
**kwargs: [Filtros](../filtros.qmd#InputCJSGTJSP) de :class:`InputCJSGTJSP`.
```

No schema valem os itens 2, 3 e 6 de "Estado-alvo e definição de pronto", abaixo. A descrição indica o nome do campo no backend quando isso explica por que o filtro exige ids internos, e o significado de `None` quando o padrão, que a página mostra, não basta.

Enquanto um endpoint aceitar alias deprecado, listá-lo na docstring, em seção própria (`Aliases deprecados:`), informando o `DeprecationWarning`.

O método que ainda não migrou mantém a lista manual, até ela sumir: em `**kwargs`, um bullet por filtro do schema, com os mesmos nomes e tipos (ver "Tipo dos filtros em `**kwargs`" abaixo), e o schema em `See Also:`, com A maiúsculo, porque é o nome de seção que a regra D405 do Ruff aceita. Ao migrar, a descrição de cada bullet que diz mais do que o tipo vai para a `Field(description=...)`, e o que é da chamada fica no método.

Estrutura para o método principal, adaptando parâmetros explícitos e exceções ao endpoint:

```text
"""Pesquisa jurisprudência de segundo grau do tribunal.

<Efeitos específicos, como delegação e limpeza de downloads.>

Args:
    pesquisa: <Semântica e restrições da busca; o tipo vem da assinatura.>
    paginas: Páginas 1-based; None busca todas.
    **kwargs: [Filtros](../filtros.qmd#<InputDoEndpoint>) de :class:`<InputDoEndpoint>`.
        <Particularidades da chamada, se houver.>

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
"""
```

Avisos que o método emite com `warnings.warn` vão em `Avisos:`, em texto livre e só quando houver o que documentar. Não usar `Warns:`, a seção do estilo Google para isso: o quartodoc, até a 0.11.1, não a renderiza, o `quartodoc build` termina em `NotImplementedError: Unsupported type: ...DocstringSectionWarns` e o site deixa de ser publicado. `Avisos:` sai na referência como cabeçalho seguido do texto da seção, como `Aliases deprecados:`. Para conferir antes do PR: `uv sync --extra dev --extra docs` e `cd docs && uv run quartodoc build`. O `quarto render` local não serve para conferir: em 28/11/2026 (Quarto 1.10.18) terminou em menos de 1 s, sem gerar `_site/`, e acrescentou `**/*.quarto_ipynb` ao `docs/.gitignore`. Ler os `.qmd` gerados em `docs/reference/` (os papéis Sphinx aparecem crus ali, porque o `sphinx_roles.lua` só roda no render; apagar antes os que sobraram de outras branches, ignorados pelo git) e, para o HTML final, o site publicado, que o workflow `Docs - Publish` refaz a cada push na `main`.

Uma lista em Markdown (itens com `*` ou `-`) só sai como lista se tiver linha em branco antes ou abrir uma seção que o griffe reconhece; colada a uma linha de texto, o Pandoc a junta ao parágrafo, com os `*` no meio da frase. Por isso o título da seção de aliases é exatamente `Aliases deprecados:`, sozinho na linha e sem linha em branco logo abaixo (com ela, o griffe também não abre a seção): com texto a mais, como `Aliases deprecados (popados com DeprecationWarning):`, o griffe não o reconhece e a lista de aliases sai como texto corrido. Pelo mesmo motivo de título publicado, a seção de remissões é `See Also:`, com A maiúsculo: o título da página copia o da docstring, e `See also:` sairia diferente das demais. `tests/test_docstring_griffe.py` reprova a lista colada ao texto, em texto livre e em seção como `Aliases deprecados:` e `Avisos:`, e qualquer título `Nome:` que o griffe deixa de abrir como seção por causa de linha em branco abaixo dele ou da falta dela acima (o griffe registra o caso em DEBUG como "Possible section skipped" ou "Possible admonition skipped"); `tests/test_docs_interlinks.py` reprova `See also:`. A lista manual de filtros dentro da entrada `**kwargs:` de `Args:` sai como texto corrido, porque o quartodoc publica cada parâmetro numa célula de tabela, que não comporta lista: é um dos motivos da página de filtros.

Em `See Also:`, o quartodoc transforma cada papel Sphinx, como `` :class:`InputCJSGTJMG` ``, em link Markdown, e quem resolve esse link é o filtro `interlinks`, guardado em `docs/_extensions/interlinks/` e declarado em `docs/_quarto.yml` depois de `quarto`. Com o nome curto, que é a convenção, o papel sai na referência como código, sem link, exceto `:meth:`, descrito abaixo. Um nome com dígito, como `InputCJSGTRF5`, fica fora da conversão do quartodoc e passa pelo `docs/sphinx_roles.lua`, descrito abaixo, com o mesmo resultado. O título `See Also:` ocupa a linha sozinho, com linha em branco acima e o conteúdo recuado logo abaixo; fora disso o griffe lê o bloco como texto e a seção não aparece na referência. `tests/test_docs_interlinks.py` reprova o título fora do formato e o `docs/_quarto.yml` sem o filtro; o CI roda esses testes no workflow `Testes`.

Fora de `See Also:`, e dentro dela quando o nome tem dígito, o quartodoc deixa o papel como está, e o Markdown o publicaria cru, `:meth:` seguido do nome em código. É o caso do `:class:` da entrada `**kwargs` do modelo acima, da referência ao método principal nos pares de download e do texto livre. Quem converte esses papéis é `docs/sphinx_roles.lua`, filtro do projeto declarado em `docs/_quarto.yml` entre `quarto` e `interlinks`: ele escreve o mesmo link que o quartodoc escreve em See Also, então as duas seções saem iguais, e aceita nome com dígito. O filtro reconhece só os papéis da tabela `ROLES` dele, sem letra ASCII, dígito ou sublinhado colado antes; fora disso o papel sai cru. O nome também não pode ter título explícito, como `` :meth:`texto <alvo>` ``, nem dois-pontos, porque o `interlinks` não os interpreta e a página mostra código com o texto errado ou vazio. `tests/test_docs_papeis_sphinx.py` reprova esses casos em qualquer docstring do pacote, de módulo, classe, função ou atributo, e o `docs/_quarto.yml` sem o filtro ou com ele fora de ordem. As pernas da suíte offline rodam esse gate sem o Quarto e pulam o teste que executa o filtro real; a perna `pytest (filtro Lua no Quarto)` do workflow `Testes` o roda com o Quarto do `docs.yml` (ver `testes.md` > **Rodar os testes localmente**). Quem alterar `docs/sphinx_roles.lua` pode rodar antes `uv run pytest tests/test_docs_papeis_sphinx.py` com o Quarto instalado.

O `:meth:` com nome curto, como `` :meth:`cjsg` ``, vira link para o método da classe que a página documenta, nas duas seções, porque o filtro qualifica o nome pela classe antes de o `interlinks` procurá-lo. Isso só funciona quando o método é público e definido na própria classe, que é o que o quartodoc documenta; herdado ou privado sai como código, sem aviso no build, e `tests/test_docs_papeis_sphinx.py` reprova esse caso nas classes publicadas. O nome curto é, então, a forma certa de citar outro método da mesma classe, inclusive o método principal num par `*_download`. Método de outra classe pede o caminho completo, `` :meth:`juscraper.courts.tjsp.client.TJSPScraper.cjsg` ``, e só vira link se a classe estiver na referência (com `~` na frente, o texto do link mostra só o nome do método); nome com ponto mas sem o caminho completo, como `` :meth:`EsajSearchScraper.cjsg` ``, sai como código.

## Tipo dos filtros em `**kwargs`

O tipo de cada filtro, na página e na lista manual, é o que o schema aceita, lido por `tipo_de_entrada` de `docs/_filtros.py`:

- o `json_schema_input_type` do validador do campo, quando ele o declara: no `BeforeValidator` do `Annotated` (`IdFiltro`: `int | str | list[int | str] | None`) ou no `field_validator(mode="before")` (TJRS `secao`: `str | None`);
- senão, a anotação do campo, com `| None` quando o campo aceita `None` (`str | None`, `bool`, `Literal["T", "R"]`).

Campo que aceita mais do que a anotação declara o tipo aceito no próprio schema, com `json_schema_input_type`, e não numa tabela dos testes: o validador que converte (o `int` que o TJRJ converte em `str`, a lista de códigos do DataJud) declara o tipo de entrada nele mesmo, e a data que o raspador converte de `date`/`datetime` antes do pydantic usa `DataConvertida` (`juscraper.schemas`), que declara `str | date | None`. É o mesmo tipo que o `model_json_schema()` do schema publica.

Na lista manual, `Literal` curto vai por extenso, em aspas duplas: `Literal["ementa", "inteiro_teor"]`. Quando ele não cabe na linha do bullet, escrever o nome do alias definido no módulo do schema ou do scraper e listar os valores na descrição. Valores deprecados não entram no tipo.

## Métodos de download

O `*_download` remete ao principal com `` :meth:`cjsg` ``, por exemplo, e documenta só as diferenças de parâmetros, erros e retorno. Se recusar opções do principal, como `download_pecas` ou `diretorio`, explicite a restrição. O `*_parse` cita com `:meth:` o download que produz sua entrada. Os exemplos ficam no método principal.

## Cobertura de paridade

`tests/schemas/test_docstring_parity.py::test_docstring_lists_schema_fields` confere cada método com `**kwargs` e schema. Com a remissão (`../filtros.qmd#`), a docstring cita o schema com `:class:` e a âncora `(../filtros.qmd#<Schema>)` de uma seção que existe, sem bullets de filtro. Sem ela, cada campo de `**kwargs` tem um bullet com o mesmo nome, sem bullet a mais. Nos dois casos, o parâmetro explícito da assinatura que é campo do schema tem entrada em `Args:`. Na perna `pytest (filtro Lua no Quarto)` do workflow `Testes`, `tests/test_docs_referencia.py::test_filtros_publicados` lê o HTML gerado: cada seção da página traz os campos do schema, e cada remissão de docstring vira, na referência do raspador, link para uma seção que existe.

`CASES` não é escrito à mão: sai dos mapas `EXPECTED_COURT_SCHEMAS` e `EXPECTED_AGGREGATOR_SCHEMAS` de `tests/schemas/_registro.py`, um caso por método com `**kwargs`, na classe que o define. `test_metodo_publico_com_kwargs_tem_paridade_registrada` reprova método público com `**kwargs` de qualquer classe na hierarquia de um raspador registrado em `juscraper._SCRAPERS` (inclusive base e mixin) que não esteja em `CASES` nem em `SEM_PARIDADE`. Método novo com schema entra no mapa; `SEM_PARIDADE` é só para quem não tem filtros a conferir, com o motivo. Stubs e `*_download` ficam de fora (estes, com o teste de remissão, abaixo).

`test_docstring_declares_schema_types` aplica as regras de "Tipo dos filtros em `**kwargs`" aos bullets da lista manual.

`test_metodo_cita_o_irmao` confere a remissão de cada download ao principal com `**kwargs` e de cada parse ao download correspondente. Os pares saem do próprio pacote.

Executar `uv run pytest tests/schemas/test_docstring_parity.py` após alterar esses contratos.

## Estado-alvo e definição de pronto

O schema é a fonte única do filtro e da coluna; o método documenta a chamada e o resultado. A área está pronta quando cada item abaixo vale no pacote inteiro (tribunais, eSAJ, TRFs e agregadores), e cada item diz quem o confere.

1. **Docstring de modelo numa linha.** Vale para todo modelo pydantic do pacote: `Input*`, `Output*`, bases e mixins. O schema registrado em `tests/schemas/_registro.py` diz de que método são os filtros ou as colunas: começa com `Filtros de :meth:` ou `Colunas de :meth:` e cita com `:meth:` cada método do registro, como em `"""Filtros de :meth:`TJMTScraper.cjsg`."""` e `"""Colunas de :meth:`TJMTScraper.cjsg`."""`. A classe do primeiro `:meth:` é a do raspador (`TRF1Scraper`) ou a que define o método (`PJeAPIScraper`); os demais métodos podem vir só pelo nome (`:meth:`cpopg``), quando o caminho não cabe na linha. A entrada de método que não é busca (consulta por CNJ, `auth`, download em lote) também diz `Filtros de`, o nome que a página e a linha `**kwargs` usam. A base e o mixin dizem o que reúnem; os de nome `Input*` começam com `Filtro`, e os de nome `Output*`, com `Coluna`. O resto tem lugar próprio: o que vale para um filtro vai na `Field(description=...)` dele, que a página de filtros publica; o que vale para uma coluna vai no `Returns:` do método, que a referência publica (a docstring do schema não sai no site); o que explica a implementação vai num comentário junto ao código. Guarda: `tests/schemas/test_docstring_schemas.py`, em `test_docstring_de_modelo_tem_uma_linha`, `test_linha_do_schema_registrado_diz_o_metodo` e `test_linha_da_base_diz_filtros_ou_colunas`.
2. **Field description só sobre a entrada.** Diz o formato, um exemplo, o que o portal faz com o valor ou a combinação que ele recusa. Não repete o nome, o tipo (`date` ou `datetime`, "sempre como texto"), o padrão nem os limites, que a página mostra ao lado, nem a regra comum que já tem fonte única: a descrição do tipo compartilhado, como a de `DataConvertida` para as datas, e as seções de `docs/api-conventions.qmd`, como a de filtro pelo nome da opção (item 4). Guarda: o limite numérico, no item 3; o tipo, em `test_descricao_nao_repete_o_tipo`, que reprova ``` ``date`` ``` ou ``` ``datetime`` ``` em qualquer ponto da descrição e a descrição que abre com o nome de um tipo (`Lista`, `String`, `Inteiro`, `Booleano`, ``` ``str`` ```...); o resto fica com a revisão (ver Limites conhecidos).
3. **Limites vindos do schema.** O limite numérico é restrição do campo, `Field(ge=1, le=MAX_TAMANHO_PAGINA)`, com a constante e a medição ao lado. `docs/_filtros.py` escreve o limite na página a partir da restrição (`de 1 a 250`, `mínimo 1`), e a descrição não repete o número: se a constante muda, a página muda junto. Guarda: `test_descricao_nao_repete_limite` reprova descrição com "de N a M", "mínimo N" ou "máximo N", e `test_pagina_escreve_o_limite` confere a linha da página.
4. **Regra comum por remissão.** O filtro que segue a regra inteira de **Filtros pelo nome da opção** (os nomes resolvidos por `utils/opcoes.py::Opcoes`, com a recusa que sugere os nomes parecidos) remete à seção em vez de repeti-la. Na docstring do método, `[pelo nome da opção](../api-conventions.qmd#filtros-pelo-nome-da-opcao)`; na `Field(description=...)`, que sai em `docs/filtros.qmd`, na raiz do site, a constante `PELO_NOME_DA_OPCAO` de `utils/opcoes.py`, com o link sem `../`. O título da seção leva o id explícito (`{#filtros-pelo-nome-da-opcao}`), para a remissão não quebrar se o título mudar. O filtro que só normaliza o nome, sem a recusa (o `relator` do TJMT, a `secao` do TJRS, o `orgao_julgador` do TRF3, cujo texto sem opção vai como está), descreve o que faz. Guarda: `test_remissao_as_convencoes_aponta_para_secao_que_existe` confere que o id citado existe, explícito ou gerado do título; escolher entre remissão e descrição fica com a revisão.
5. **Linha `**kwargs`.** `**kwargs: [Filtros](../filtros.qmd#<Schema>) de :class:`<Schema>`.`, seguida só das particularidades da chamada, sem bullet por filtro (ver "Filtros e aliases"). Guarda: `tests/schemas/test_docstring_parity.py`.
6. **A descrição que depende de uma tabela do código sai dela.** Quando o filtro vale em parte dos casos e o código guarda os casos numa tabela (os campos e as ordenações por core do TJES, `CAMPOS_POR_CORE` e `ORDENACOES_POR_CORE`; as coleções, ordenações e tamanhos do Falcão; as categorias de `TIPOS_MOVIMENTACAO` do DataJud; o catálogo do TJPA), a `Field(description=...)` é montada da tabela, e não escrita à mão.
7. **Schemas em português e com acento.** A docstring de módulo e de modelo dos schemas e a `Field(description=...)`, que sai na página de filtros, seguem a regra de língua da API publicada (ver o começo deste documento). Guarda: `tests/test_docs_lingua.py::test_schemas_em_portugues_com_acento`.

Limite conhecido:

- **Item 2 sem guarda completa.** A guarda pega o tipo de data e o nome de tipo no começo da descrição, os dois casos que têm forma fixa. Repetir o tipo com outras palavras ou a regra comum fica com a revisão, porque as mesmas palavras descrevem o valor: "Texto pesquisado só na ementa" (TRF3) abre com o nome de um tipo e diz onde a busca procura; "Um número CNJ ou uma lista deles" (DataJud) diz o que é cada item da lista; "``None`` usa o padrão" (TJDFT, TJSC) repete a regra de `NoneUsaOPadrao`, mas é a única frase da página que diz o que o `None` faz, porque a página mostra o tipo (`str | None`) e o padrão, e não a regra.
