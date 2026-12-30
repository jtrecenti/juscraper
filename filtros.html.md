# Filtros

Além do termo de busca, quase toda busca do juscraper aceita **filtros**: datas, classe processual, assunto, relator, órgão julgador e outros. Esta página lista os filtros de cada método, tribunal por tribunal.

Para cada filtro, você vê:

- o **nome**, que é o que você escreve na chamada;
- o **tipo** de valor aceito (texto, número, data, lista);
- o **padrão**, que vale quando você não passa o filtro;
- o **limite**, quando existe;
- uma **descrição** ou exemplo, quando o tipo não basta.

Passe os filtros pelo nome, depois do termo de busca:

```python
import juscraper as jus

tjsp = jus.scraper("tjsp")
resultados = tjsp.cjsg("dano moral", data_julgamento_inicio="01/01/2024", data_julgamento_fim="31/03/2024")
```

As regras que valem para todos os tribunais, como o formato das datas e os filtros pelo nome da opção do formulário, estão nas [convenções da API](api-conventions.html.md). Os parâmetros principais de cada método, como `pesquisa` (o termo de busca) e `paginas` (quantas páginas de resultado baixar), ficam na [referência](reference/index.html.md).

#### TIP
Errou o nome de um filtro? O juscraper avisa na hora, com um `TypeError`, antes de acessar o site. Um valor no formato errado (uma data impossível, por exemplo) levanta `ValidationError`.

No Python, você também consulta os filtros de um método assim: `jus.scraper("tjsp").INPUT_CJSG.model_fields`.

## Tribunais

<a id="inputcontardecisoesstf"></a>

### STF: `contar_decisoes`

Filtros de `InputContarDecisoesSTF`, passados por `**kwargs`.

* `data_publicacao_inicio`, `data_publicacao_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `data_julgamento_inicio`, `data_julgamento_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `classe` (`str | list[str] | None`, padrão `None`). Siglas das classes, como `Rcl`, [pelo nome da opção](api-conventions.html.md#id1).
* `buscar_em` (`Literal["ementa", "inteiro_teor"]`, padrão `'ementa'`). `ementa` busca nos campos padrão do portal (ementa, texto da decisão, indexação, partes), sem o inteiro teor; `inteiro_teor` soma o inteiro teor, que o STF só tem, em regra, dos acórdãos julgados de 2012 em diante.

<a id="inputlistardecisoesstf"></a>

### STF: `listar_decisoes`

Filtros de `InputListarDecisoesSTF`, passados por `**kwargs`.

* `data_publicacao_inicio`, `data_publicacao_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `data_julgamento_inicio`, `data_julgamento_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `classe` (`str | list[str] | None`, padrão `None`). Siglas das classes, como `Rcl`, [pelo nome da opção](api-conventions.html.md#id1).
* `buscar_em` (`Literal["ementa", "inteiro_teor"]`, padrão `'ementa'`). `ementa` busca nos campos padrão do portal (ementa, texto da decisão, indexação, partes), sem o inteiro teor; `inteiro_teor` soma o inteiro teor, que o STF só tem, em regra, dos acórdãos julgados de 2012 em diante.
* `base` (`Literal["acordaos", "decisoes"]`, padrão `'acordaos'`). `decisoes` são as monocráticas.
* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `tamanho_pagina` (`int`, padrão `250`, de 1 a 250). O máximo é o limite da API.
* `incluir_inteiro_teor` (`bool`, padrão `True`). Traz o texto inteiro de cada acórdão na coluna `inteiro_teor`. `False` o deixa de fora, com os mesmos pedidos e respostas cerca de seis vezes menores. Não muda nada com `base='decisoes'`: o texto das monocráticas já vem em `decisao_texto`.

<a id="inputlistarfacetasstf"></a>

### STF: `listar_facetas`

Filtros de `InputListarFacetasSTF`, passados por `**kwargs`.

* `data_publicacao_inicio`, `data_publicacao_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `data_julgamento_inicio`, `data_julgamento_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `classe` (`str | list[str] | None`, padrão `None`). Siglas das classes, como `Rcl`, [pelo nome da opção](api-conventions.html.md#id1).
* `buscar_em` (`Literal["ementa", "inteiro_teor"]`, padrão `'ementa'`). `ementa` busca nos campos padrão do portal (ementa, texto da decisão, indexação, partes), sem o inteiro teor; `inteiro_teor` soma o inteiro teor, que o STF só tem, em regra, dos acórdãos julgados de 2012 em diante.
* `base` (`Literal["acordaos", "decisoes"]`, padrão `'acordaos'`). `decisoes` são as monocráticas.

<a id="inputlistarnoticiasstf"></a>

### STF: `listar_noticias`

Filtros de `InputListarNoticiasSTF`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `data_publicacao_inicio`, `data_publicacao_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

<a id="inputcjsgtse"></a>

### TSE: `cjsg`

Filtros de `InputCJSGTSE`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `count_only` (`bool`, padrão `False`). Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.
* `data_publicacao_inicio`, `data_publicacao_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `data_julgamento_inicio`, `data_julgamento_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `tribunal` (`str`, padrão `'tse'`). `"tse"`, `"tres"` (os 27 TREs juntos) ou um TRE (`"tre-sp"`).
* `tipo_decisao` (`str | list[str] | None`, padrão `None`). Tipos de decisão, [pelo nome da opção](api-conventions.html.md#id1): Acórdão, Decisão monocrática, Sentença, Resolução, Decisão sem resolução. Sem valor, os que o portal marca por padrão (Acórdão, Resolução, Decisão sem resolução), que deixam de fora as decisões monocráticas e as sentenças.
* `classe` (`str | list[str] | None`, padrão `None`). Nomes ou siglas das classes, [pelo nome da opção](api-conventions.html.md#id1) de :meth:`TSEScraper.listar_classes`. O portal guarda a mesma classe com mais de uma sigla: `Consulta`, `CTA` ou `CtaEl` trazem as três da consulta (`CTA`, `CTA_` e `CtaEl`). Com `tribunal="tres"`, uma sigla pode ser outra classe em algum TRE (`REC`, por exemplo): confira a coluna `classe`.
* `buscar_em` (`Literal["ementa", "inteiro_teor"] | None`, padrão `'ementa'`). `inteiro_teor` soma o texto completo da decisão aos campos da busca padrão, como a caixa “Incluir inteiro teor” do portal; `None` usa o padrão.
* `tamanho_pagina` (`int | None`, padrão `250`, de 1 a 250). Cada página pede um token do captcha; `None` usa o padrão.

<a id="inputcjsgstm"></a>

### STM: `cjsg`

Filtros de `InputCJSGSTM`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `count_only` (`bool`, padrão `False`). Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.
* `data_publicacao_inicio`, `data_publicacao_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `data_julgamento_inicio`, `data_julgamento_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `buscar_em` (`Literal["ementa", "inteiro_teor", "numero"]`, padrão `'ementa'`). `inteiro_teor` inclui a ementa; `numero` busca o número do processo, completo ou parcial.
* `classe` (`str | None`, padrão `None`). Como `APELAÇÃO`, [pelo nome da opção](api-conventions.html.md#id1).
* `relator` (`str | None`, padrão `None`). Como `CARLOS VUYK DE AQUINO`, [pelo nome da opção](api-conventions.html.md#id1).
* `relator_acordao` (`str | None`, padrão `None`). Como `relator`, [pelo nome da opção](api-conventions.html.md#id1).
* `revisor` (`str | None`, padrão `None`). Como `relator`, [pelo nome da opção](api-conventions.html.md#id1).
* `assunto` (`str | None`, padrão `None`). Como `PECULATO`, [pelo nome da opção](api-conventions.html.md#id1).

<a id="inputlistarprocessosstm"></a>

### STM: `listar_processos`

Filtros de `InputListarProcessosSTM`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `meio` (`Literal["ELETRÔNICO", "FÍSICO"] | None`, padrão `None`).
* `cjm` (`str | None`, padrão `None`). Nome inteiro, como `4ª CIRCUNSCRIÇÃO JUDICIÁRIA MILITAR - MG`, [pelo nome da opção](api-conventions.html.md#id1).
* `orgao` (`str | None`, padrão `None`). Como `AUDITORIA DA 10ª CJM`, [pelo nome da opção](api-conventions.html.md#id1), sem o ` - UF` que a coluna `orgao` traz nas Auditorias.
* `conselho` (`str | None`, padrão `None`). Como `CONSELHO PERMANENTE DE JUSTIÇA - EXÉRCITO`, [pelo nome da opção](api-conventions.html.md#id1).
* `classe` (`str | None`, padrão `None`). Como `DESERÇÃO DE PRAÇA`, [pelo nome da opção](api-conventions.html.md#id1).
* `assunto` (`str | None`, padrão `None`). Um assunto do processo, [pelo nome da opção](api-conventions.html.md#id1).
* `situacao` (`str | None`, padrão `None`). Como `ARQUIVADO`, [pelo nome da opção](api-conventions.html.md#id1).

<a id="inputlistarsessoesstm"></a>

### STM: `listar_sessoes`

Filtros de `InputListarSessoesSTM`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `data_julgamento_inicio`, `data_julgamento_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

<a id="inputmovimentacoesstm"></a>

### STM: `movimentacoes`

Filtros de `InputMovimentacoesSTM`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

<a id="inputpautasstm"></a>

### STM: `pautas`

Filtros de `InputPautasSTM`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

<a id="inputcjsgesajpuro"></a>

### TJAC, TJAL, TJAM, TJCE e TJMS: `cjsg`

Filtros de `InputCJSGEsajPuro`, passados por `**kwargs`.

* `data_publicacao_inicio`, `data_publicacao_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `segundo_grau` (`bool`, padrão `True`). `False` deixa de fora as decisões do tribunal. Com `turmas_recursais=False`, levanta `ValidationError`.
* `turmas_recursais` (`bool`, padrão `True`). `False` deixa de fora as turmas recursais dos juizados. Com `segundo_grau=False`, levanta `ValidationError`.
* `classe` (`int | str | list[int | str] | None`, padrão `None`). A coluna `id` de `listar_classes()`; com lista, as de qualquer uma.
* `assunto` (`int | str | list[int | str] | None`, padrão `None`). A coluna `id` de `listar_assuntos()`; com lista, os de qualquer um.
* `relator` (`int | str | list[int | str] | None`, padrão `None`). A coluna `id` de `listar_relatores()`; com lista, as decisões de qualquer um.
* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `count_only` (`bool`, padrão `False`). Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.
* `auto_chunk` (`bool`, padrão `True`). Divide por data a busca que passa do teto do portal e junta as partes, sem repetir linha; `False` mantém a busca inteira, e o teto vale.
* `data_julgamento_inicio`, `data_julgamento_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `tipo_decisao` (`Literal["acordao", "monocratica"]`, padrão `'acordao'`). `"acordao"`, os acórdãos; `"monocratica"`, as decisões monocráticas.
* `ementa` (`str | None`, padrão `None`). Termo exigido na ementa.
* `numero_recurso` (`str | None`, padrão `None`). Número do recurso (a coluna `processo`), com ou sem máscara.
* `comarca` (`int | str | list[int | str] | None`, padrão `None`). A coluna `id` de `listar_comarcas()`; com lista, as de qualquer uma.
* `orgao_julgador` (`int | str | list[int | str] | None`, padrão `None`). A coluna `id` de `listar_orgaos()`; com lista, os de qualquer um.
* `juiz_prolator` (`int | str | list[int | str] | None`, padrão `None`). Juiz de primeiro grau que deu a decisão recorrida: a coluna `id` de `listar_juizes_prolatores()`; com lista, as de qualquer um.
* `origem` (`Literal["T", "R"] | None`, padrão `None`). Deprecado, sai na 0.9.0: `"T"` é `turmas_recursais=False`, e `"R"`, `segundo_grau=False`.

<a id="inputcjsgtjba"></a>

### TJBA: `cjsg`

Filtros de `InputCJSGTJBA`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `count_only` (`bool`, padrão `False`). Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.
* `auto_chunk` (`bool`, padrão `True`). Divide por data a busca que passa do teto do portal e junta as partes, sem repetir linha; `False` mantém a busca inteira, e o teto vale.
* `data_publicacao_inicio`, `data_publicacao_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `segundo_grau` (`bool`, padrão `True`). `False` deixa de fora as decisões do tribunal. Com `turmas_recursais=False`, levanta `ValidationError`.
* `turmas_recursais` (`bool`, padrão `True`). `False` deixa de fora as turmas recursais dos juizados. Com `segundo_grau=False`, levanta `ValidationError`.
* `numero_recurso` (`str | None`, padrão `None`). Número do processo ou do recurso.
* `orgaos` (`int | str | list[int | str] | None`, padrão `None`). Id do órgão julgador, como na coluna `orgao_julgador_id`, ou nome, [pelo nome da opção](api-conventions.html.md#id1), como na coluna `orgao_julgador`; um ou vários, conferidos na lista do portal antes da busca. O nome que o portal repete no 2º grau e nas turmas recursais leva os dois.
* `relatores` (`str | list[str] | None`, padrão `None`). Nome do relator, como na coluna `relator`, [pelo nome da opção](api-conventions.html.md#id1) na lista de relatores do portal, conferida antes da busca; vai à busca como a lista o escreve. O id levanta `ValidationError`.
* `classe` (`int | str | list[int | str] | None`, padrão `None`). Id da classe, como na coluna `classe_id`, ou nome, [pelo nome da opção](api-conventions.html.md#id1), como na coluna `classe`; uma ou várias, conferidas na lista do portal antes da busca. `Apelação` leva a cível (198) e a criminal (417), que têm o mesmo nome.
* `tipo_acordaos` (`bool`, padrão `True`). `False` traz só o que o portal rotula de `DECISAO_MONOCRATICA` em `tipo_decisao_portal`. O padrão traz os acórdãos, as decisões do SAJ, que têm esse rótulo mesmo sendo acórdãos, e, na busca sem termo, também as monocráticas do PJe.
* `tipo_decisoes_monocraticas` (`bool`, padrão `True`). `False` traz só o que o portal rotula de `ACORDAO`. Tira também as decisões do SAJ (Câmaras, publicadas de 2012 a junho de 2022), rotuladas de monocráticas mesmo sendo acórdãos, com `AcordaosDoSajForaWarning` quando o período as alcança. Com `tipo_acordaos=False`, levanta `ValidationError`. Na busca com termo, `True` não traz as monocráticas do PJe: para tê-las, `tipo_acordaos=False`.
* `ordenado_por` (`Literal["dataPublicacao", "relevancia"]`, padrão `'dataPublicacao'`).
* `tamanho_pagina` (`int`, padrão `250`, mínimo 1). Decisões por página. O padrão poupa pedidos ao portal; para uma amostra pequena, use um valor menor com `paginas=1`. Acima de 500, a página pode passar de 20 MB.

<a id="inputcjsgtjdft"></a>

### TJDFT: `cjsg`

Filtros de `InputCJSGTJDFT`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `count_only` (`bool`, padrão `False`). Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.
* `data_publicacao_inicio`, `data_publicacao_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `data_julgamento_inicio`, `data_julgamento_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `sinonimos` (`bool`, padrão `True`). Inclui sinônimos do termo na busca.
* `espelho` (`bool`, padrão `True`). Busca no espelho do acórdão, que traz a ementa.
* `buscar_em` (`Literal["ementa", "inteiro_teor"] | None`, padrão `'ementa'`). `inteiro_teor` soma o inteiro teor ao espelho e amplia o resultado; `None` usa o padrão.
* `tamanho_pagina` (`int | None`, padrão `40`, de 1 a 40). Acima do máximo, a API responde HTTP 400. `None` usa o padrão.

<a id="inputcjpgtjes"></a>

### TJES: `cjpg`

Filtros de `InputCJPGTJES`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `count_only` (`bool`, padrão `False`). Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.
* `data_juntada_inicio`, `data_juntada_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `busca_exata` (`bool`, padrão `False`). Põe o termo entre aspas, como a “Busca Exata” do portal.
* `relator` (`str | None`, padrão `None`). Nome, como na coluna `relator`, [pelo nome da opção](api-conventions.html.md#id1). A lista do portal traz até 100 nomes, os de mais decisões; quando ela chega a 100, o nome fora dela vai como veio, com aviso se a busca não trouxer nada.
* `orgao_julgador` (`str | None`, padrão `None`). Nome, como na coluna `orgao_julgador`, [pelo nome da opção](api-conventions.html.md#id1). A lista do portal traz até 100 nomes, os de mais decisões; quando ela chega a 100, o nome fora dela vai como veio, com aviso se a busca não trouxer nada.
* `classe` (`str | None`, padrão `None`). Nome, como na coluna `classe`, [pelo nome da opção](api-conventions.html.md#id1). A lista do portal traz até 100 nomes, os de mais decisões; quando ela chega a 100, o nome fora dela vai como veio, com aviso se a busca não trouxer nada. No core `turma_recursal_legado` do `cjsg`, o portal não publica a lista: a classe vai como foi escrita.
* `assunto` (`str | None`, padrão `None`). Nome de um assunto, [pelo nome da opção](api-conventions.html.md#id1). A lista do portal traz até 100 nomes, os de mais decisões; quando ela chega a 100, o nome fora dela vai como veio, com aviso se a busca não trouxer nada.
* `comarca` (`str | None`, padrão `None`). Como na coluna `comarca` (`Vitória`), [pelo nome da opção](api-conventions.html.md#id1).
* `ordenacao` (`Literal["dt_juntada desc", "dt_juntada asc", "nr_processo asc", "nr_processo desc"] | None`, padrão `None`). Sem valor, por relevância.

<a id="inputcjsgtjes"></a>

### TJES: `cjsg`

Filtros de `InputCJSGTJES`, passados por `**kwargs`.

* `segundo_grau` (`bool`, padrão `True`). `False` deixa de fora as decisões do tribunal. Com `turmas_recursais=False`, levanta `ValidationError`.
* `turmas_recursais` (`bool`, padrão `True`). `False` deixa de fora as turmas recursais dos juizados. Com `segundo_grau=False`, levanta `ValidationError`.
* `data_julgamento_inicio`, `data_julgamento_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `count_only` (`bool`, padrão `False`). Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.
* `data_juntada_inicio`, `data_juntada_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `busca_exata` (`bool`, padrão `False`). Põe o termo entre aspas, como a “Busca Exata” do portal.
* `relator` (`str | None`, padrão `None`). Nome, como na coluna `relator`, [pelo nome da opção](api-conventions.html.md#id1). A lista do portal traz até 100 nomes, os de mais decisões; quando ela chega a 100, o nome fora dela vai como veio, com aviso se a busca não trouxer nada.
* `orgao_julgador` (`str | None`, padrão `None`). Nome, como na coluna `orgao_julgador`, [pelo nome da opção](api-conventions.html.md#id1). A lista do portal traz até 100 nomes, os de mais decisões; quando ela chega a 100, o nome fora dela vai como veio, com aviso se a busca não trouxer nada.
* `classe` (`str | None`, padrão `None`). Nome, como na coluna `classe`, [pelo nome da opção](api-conventions.html.md#id1). A lista do portal traz até 100 nomes, os de mais decisões; quando ela chega a 100, o nome fora dela vai como veio, com aviso se a busca não trouxer nada. No core `turma_recursal_legado` do `cjsg`, o portal não publica a lista: a classe vai como foi escrita.
* `assunto` (`str | None`, padrão `None`). Nome de um assunto, [pelo nome da opção](api-conventions.html.md#id1). A lista do portal traz até 100 nomes, os de mais decisões; quando ela chega a 100, o nome fora dela vai como veio, com aviso se a busca não trouxer nada.
* `tamanho_pagina` (`int`, padrão `250`, mínimo 1).
* `core` (`Literal["pje2g", "pje2g_mono", "legado", "turma_recursal_legado"]`, padrão `'pje2g'`). `pje2g` traz os acórdãos e `pje2g_mono`, as decisões monocráticas; `legado` e `turma_recursal_legado`, as bases antigas do Tribunal e da Turma Recursal. A data é `data_juntada_*` nos dois primeiros e `data_julgamento_*` nos legados. Outros filtros de cada core: `relator`, `orgao_julgador`, `classe` e `assunto` no `pje2g` e no `pje2g_mono`; `relator` e `orgao_julgador` no `legado`; `relator`, `orgao_julgador` e `classe` no `turma_recursal_legado`.
* `jurisdicao` (`Literal["Tribunal de Justiça", "Turma Recursal"] | None`, padrão `None`). Deprecado, sai na 0.9.0: `Tribunal de Justiça` é `turmas_recursais=False`, e `Turma Recursal`, `segundo_grau=False`.
* `ordenacao` (`Literal["dt_juntada desc", "dt_juntada asc", "nr_processo asc", "nr_processo desc", "data_julgamento desc", "data_julgamento asc", "data_publicacao desc", "data_publicacao asc", "numero_processo_legado asc", "numero_processo_legado desc", "num_processo asc", "num_processo desc"] | None`, padrão `None`). Sem valor, por relevância. Por core, em `asc` ou `desc`: `dt_juntada` e `nr_processo` no `pje2g` e no `pje2g_mono`; `data_julgamento`, `data_publicacao` e `numero_processo_legado` no `legado`; `data_julgamento` e `num_processo` no `turma_recursal_legado`.

<a id="inputcjsgtjgo"></a>

### TJGO: `cjsg`

Filtros de `InputCJSGTJGO`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `count_only` (`bool`, padrão `False`). Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.
* `data_publicacao_inicio`, `data_publicacao_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `segundo_grau` (`bool`, padrão `True`). `False` deixa de fora as decisões do tribunal. Com `turmas_recursais=False`, levanta `ValidationError`.
* `turmas_recursais` (`bool`, padrão `True`). `False` deixa de fora as turmas recursais dos juizados. Com `segundo_grau=False`, levanta `ValidationError`.
* `id_instancia` (`int | str`, padrão `None`). Deprecado, sai na 0.9.0: `15` é `turmas_recursais=False`, `151`, `segundo_grau=False`, e `0`, o padrão.
* `id_area` (`int | str`, padrão `'0'`). `0` todas, `1` cível, `2` criminal. Com `segundo_grau=False`, só `0`, como no formulário.
* `id_serventia_subtipo` (`int | str`, padrão `'0'`). Código do seletor “Órgão” (`14` Câmaras Cíveis, `20` Câmaras Criminais, `66` Turmas Recursais); `0`, todos. Só os que o formulário oferece para a instância e a área. O `6` (Turma Recursal Cível e Criminal), que o formulário oferece, voltou vazio (23/12/2026).
* `numero_processo` (`str | None`, padrão `None`). Número CNJ do processo.
* `tamanho_pagina` (`int`, padrão `50`, mínimo 1). Itens por página (`qtdeItensPagina`), até 50, o máximo do formulário.

<a id="inputcjpgtjmg"></a>

### TJMG: `cjpg`

Filtros de `InputCJPGTJMG`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `count_only` (`bool`, padrão `False`). Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.
* `data_publicacao_inicio`, `data_publicacao_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `modo_busca` (`Literal["todas", "qualquer", "frase"]`, padrão `'todas'`). `todas` as palavras, `qualquer` uma delas ou a `frase` exata.
* `tamanho_pagina` (`Literal[10, 20, 50]`, padrão `50`). Sentenças por página. O padrão, o máximo do portal, poupa pedidos e captchas; para uma amostra pequena, use `10` com `paginas=1`.
* `comarca` (`str | None`, padrão `None`). Nome, [pelo nome da opção](api-conventions.html.md#id1), como `Uberlândia`.
* `orgao_julgador` (`str | None`, padrão `None`). Nome da vara, [pelo nome da opção](api-conventions.html.md#id1), depois de escolhida a `comarca`, que o formulário exige.
* `relator` (`str | None`, padrão `None`). Nome do juiz, [pelo nome da opção](api-conventions.html.md#id1), ou como na coluna `relator`.

<a id="inputcjsgtjmg"></a>

### TJMG: `cjsg`

Filtros de `InputCJSGTJMG`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `count_only` (`bool`, padrão `False`). Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.
* `auto_chunk` (`bool`, padrão `True`). Divide por data a busca que passa do teto do portal e junta as partes, sem repetir linha; `False` mantém a busca inteira, e o teto vale.
* `data_publicacao_inicio`, `data_publicacao_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `data_julgamento_inicio`, `data_julgamento_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `base` (`Literal["acordaos", "monocraticas", "vice_presidencia", "turmas_recursais", "turmas_recursais_pje"]`, padrão `'acordaos'`). Qual busca do portal: os acórdãos do 2º grau, as decisões monocráticas, as decisões da Vice-Presidência, as das turmas recursais (quase nada desde 2023) ou as das turmas recursais no PJe. Cada uma tem os seus filtros; o que ela não tem é recusado.
* `modo_busca` (`Literal["todas", "qualquer", "frase"]`, padrão `'todas'`). Fora dos acórdãos: `todas` as palavras, `qualquer` uma delas (não no PJe) ou a `frase` exata.
* `numero_processo` (`str | None`, padrão `None`). Número CNJ, com ou sem a máscara: traz todos os acórdãos do processo. É outra pesquisa do portal, que não aceita termo nem outro filtro; passe `pesquisa=""`. `tamanho_pagina` e `auto_chunk` não têm efeito nela.
* `comarca` (`str | None`, padrão `None`). Só nas turmas recursais: nome, [pelo nome da opção](api-conventions.html.md#id1), como `Uberlândia`.
* `pesquisar_por` (`Literal["ementa", "acordao"]`, padrão `'ementa'`). `acordao` busca no inteiro teor.
* `order_by` (`Literal[0, 1, 2, "0", "1", "2"]`, padrão `2`). `2` data de julgamento, `1` data de publicação, `0` precisão.
* `tamanho_pagina` (`Literal[10, 20, 50]`, padrão `50`). Decisões por página. O padrão, o máximo do portal, poupa pedidos e captchas; para uma amostra pequena, use `10` com `paginas=1`.
* `orgao_julgador` (`str | list[str] | None`, padrão `None`). Nome, [pelo nome da opção](api-conventions.html.md#id1), como `1ª CÂMARA CÍVEL`; a lista traz os de qualquer um. Nas turmas recursais, um só, da `comarca` informada; as outras bases não o têm.
* `relator` (`str | list[str] | None`, padrão `None`). Nome, [pelo nome da opção](api-conventions.html.md#id1), ou como na coluna `relator`, com ou sem `Des.(a)`, como `Newton Teixeira Carvalho`; sem `(JD Convocado)`, traz também a opção com ele. Fora dos acórdãos, um só, e o nome com mais de uma opção é recusado.
* `classe` (`str | list[str] | None`, padrão `None`). Nome, [pelo nome da opção](api-conventions.html.md#id1), como na coluna `tipo_ato` (`Apelação Cível`).
* `assunto` (`str | list[str] | None`, padrão `None`). Caminho, [pelo nome da opção](api-conventions.html.md#id1), como `CIVIL > Responsabilidade Civil > Indenização por Dano Moral`, ou só o último nível, se ele não se repete.

<a id="inputcposgtjmg"></a>

### TJMG: `cposg`

Filtros de `InputCPOSGTJMG`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

<a id="inputcjpgesaj"></a>

### TJMS: `cjpg`

Filtros de `InputCJPGEsaj`, passados por `**kwargs`.

* `classe` (`int | str | list[int | str] | None`, padrão `None`). A coluna `id` de `listar_classes(grau="1")`; com lista, as de qualquer uma.
* `assunto` (`int | str | list[int | str] | None`, padrão `None`). A coluna `id` de `listar_assuntos(grau="1")`; com lista, os de qualquer um.
* `relator` (`int | str | list[int | str] | None`, padrão `None`). Magistrado que deu a sentença: a coluna `id` de `listar_relatores(grau="1")`; com lista, as decisões de qualquer um.
* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `count_only` (`bool`, padrão `False`). Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.
* `auto_chunk` (`bool`, padrão `True`). Divide por data a busca que passa do teto do portal e junta as partes, sem repetir linha; `False` mantém a busca inteira, e o teto vale.
* `data_disponibilizacao_inicio`, `data_disponibilizacao_fim` (`str | date | None`, padrão `None`). Data da disponibilização da sentença (a coluna `data_disponibilizacao`), que pode vir dias depois da data em que ela foi dada. Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `vara` (`int | str | list[int | str] | None`, padrão `None`). A coluna `id` de `listar_varas()` (ex.: `"1-1-1"`); com lista, as de qualquer uma.
* `id_processo` (`str | None`, padrão `None`). Número CNJ, com ou sem máscara: as decisões de um processo.
* `max_passadas` (`int`, padrão `3`, de 1 a 10). O portal embaralha as decisões entre as páginas, e uma passada pode perder algumas. Na busca inteira (sem `paginas`, `retomada` nem `count_only`), se as decisões distintas não chegam ao total anunciado, a busca é percorrida de novo, até `max_passadas` vezes contando a primeira, ou até uma passada não trazer nada novo. `1` desliga.
* `tentativas_no_zero` (`int`, padrão `5`, de 1 a 10). Máximo de consultas à busca que volta sem resultados, contando a primeira. A segunda confirma o zero; as seguintes só saem enquanto ele demora 25 s ou mais, com pausas crescentes (10 s, depois 30, 60, 90 s), depois de um aviso (`BuscaVaziaRepetidaWarning`); se o último zero ainda é demorado (o tempo estourado do portal), emite `UserWarning`. `1` desliga a confirmação do zero.

<a id="inputcjsgtjmt"></a>

### TJMT: `cjsg`

Filtros de `InputCJSGTJMT`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `count_only` (`bool`, padrão `False`). Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.
* `auto_chunk` (`bool`, padrão `True`). Divide por data a busca que passa do teto do portal e junta as partes, sem repetir linha; `False` mantém a busca inteira, e o teto vale.
* `data_publicacao_inicio`, `data_publicacao_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `tipo_consulta` (`Literal["Acordao", "DecisaoMonocratica"]`, padrão `'Acordao'`).
* `relator` (`str | None`, padrão `None`). Nome exato, [sem conferência do nome](api-conventions.html.md#id2); acento, caixa e espaços repetidos não importam. Sem vírgula, que a API lê como separador.
* `orgao_julgador` (`str | None`, padrão `None`). Nome exato, como na coluna `orgao_julgador` (`PRIMEIRA CÂMARA DE DIREITO PRIVADO`), [sem conferência do nome](api-conventions.html.md#id2); normalizado como `relator`. Sem vírgula.
* `tipo_processo` (`Literal["Criminal", "Civel", "Cível"] | None`, padrão `None`). `Civel` e `Cível` são o mesmo.
* `classe` (`str | list[str] | None`, padrão `None`). Nome exato, como na coluna `classe` (`Apelação` e `Apelação Cível` são classes distintas), [sem conferência do nome](api-conventions.html.md#id2): o que não existe devolve zero resultados. A lista soma as classes e ignora, sem aviso, a que não existe. Classe com vírgula no nome vai dentro de uma lista.
* `thesaurus` (`bool`, padrão `False`). Amplia a busca com sinônimos.
* `tamanho_pagina` (`int`, padrão `10`, de 1 a 10.000).

<a id="inputcjsgtjpa"></a>

### TJPA: `cjsg`

Filtros de `InputCJSGTJPA`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `count_only` (`bool`, padrão `False`). Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.
* `auto_chunk` (`bool`, padrão `True`). Divide por data a busca que passa do teto do portal e junta as partes, sem repetir linha; `False` mantém a busca inteira, e o teto vale.
* `data_publicacao_inicio`, `data_publicacao_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `data_julgamento_inicio`, `data_julgamento_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `segundo_grau` (`bool`, padrão `True`). `False` deixa de fora as decisões do tribunal. Com `turmas_recursais=False`, levanta `ValidationError`.
* `turmas_recursais` (`bool`, padrão `True`). `False` deixa de fora as turmas recursais dos juizados. Com `segundo_grau=False`, levanta `ValidationError`.
* `relator` (`str | None`, padrão `None`). Um relator do catálogo de filtros do portal, [pelo nome da opção](api-conventions.html.md#id1).
* `orgao_julgador_colegiado` (`str | None`, padrão `None`). Um órgão julgador colegiado do catálogo de filtros do portal, [pelo nome da opção](api-conventions.html.md#id1).
* `classe` (`str | None`, padrão `None`). Uma classe do catálogo de filtros do portal, como `apelação cível`, [pelo nome da opção](api-conventions.html.md#id1).
* `assunto` (`str | None`, padrão `None`). Um assunto, com os acentos e os espaços como o portal os escreve; maiúsculas não contam. Vai como foi escrito, [sem conferência do nome](api-conventions.html.md#id2): o catálogo do portal traz só os 250 primeiros assuntos em ordem alfabética, e o portal filtra também pelos que ficam fora dele (`indenização por dano moral`).
* `origem` (`str | list[str] | None`, padrão `None`). Deprecado, sai na 0.9.0: `tribunal de justiça do estado do pará` é `turmas_recursais=False`, e `turmas recursais dos juizados especiais`, `segundo_grau=False`.
* `tipo` (`str | list[str] | None`, padrão `None`). `acórdão` ou `decisão monocrática` (sem valor, os dois), [pelo nome da opção](api-conventions.html.md#id1).
* `sort_order` (`Literal["asc", "desc"]`, padrão `'desc'`).
* `sort_by` (`Literal["datajulgamento", "datapublicacao", "relevancia"]`, padrão `'datajulgamento'`). O índice tem datas de julgamento impossíveis, como o ano 8201, que vêm primeiro em `datajulgamento` decrescente; `data_julgamento_fim` as exclui.

<a id="inputcjsgtjpb"></a>

### TJPB: `cjsg`

Filtros de `InputCJSGTJPB`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `count_only` (`bool`, padrão `False`). Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.
* `auto_chunk` (`bool`, padrão `True`). Divide por data a busca que passa do teto do portal e junta as partes, sem repetir linha; `False` mantém a busca inteira, e o teto vale.
* `data_julgamento_inicio`, `data_julgamento_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `numero_processo` (`str | None`, padrão `None`). Número CNJ do processo.
* `id_classe` (`int | str | None`, padrão `None`). Id interno da classe no PJe, o campo `id_classe_judicial` de https://pje-jurisprudencia.tjpb.jus.br/api/pje/classes/list. Não é o código do CNJ, que a lista traz entre parênteses: a Apelação Cível (198) é `50`. O nome levanta erro, e o id fora da lista, aviso.
* `id_orgao_julgador` (`int | str | None`, padrão `None`). Nome do órgão julgador, [pelo nome da opção](api-conventions.html.md#id1), ou o id interno dele no PJe, o campo `id_orgao_julgador_colegiado` de https://pje-jurisprudencia.tjpb.jus.br/api/pje/orgaosJulgadores/list. A lista não traz todos os órgãos: os que faltam (em 26/12/2026, os de id `3`, `4`, `11` e `12`) só vão pelo id. O nome fora dela levanta erro, e o id, aviso.
* `id_relator` (`int | str | None`, padrão `None`). Nome do relator, [pelo nome da opção](api-conventions.html.md#id1), ou o id interno dele no PJe, o campo `id_relator` de https://pje-jurisprudencia.tjpb.jus.br/api/pje/relatores/list. O nome vale com ou sem o gabinete e o título que a lista põe antes dele. O que tem mais de um id, como `João Batista Barbosa`, levanta erro com eles. O nome fora da lista também levanta erro, e o id, aviso.
* `id_origem` (`Literal["8", "2", "8,2"]`, padrão `'8,2'`). `8` turmas recursais, `2` Tribunal Pleno e câmaras, `8,2` as duas. O índice quase não marca a origem das turmas (13 decisões com `8` em 17/12/2026): para elas, use `id_orgao_julgador`.
* `decisoes` (`bool | Literal["todas"]`, padrão `False`). `True` traz só as decisões monocráticas, sem os acórdãos (o seletor `Decisões Monocráticas` do portal); `"todas"`, os dois tipos, uma busca para cada, primeiro a dos acórdãos, e `paginas` vale para cada uma.

<a id="inputcjsgtjpe"></a>

### TJPE: `cjsg`

Filtros de `InputCJSGTJPE`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `count_only` (`bool`, padrão `False`). Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.
* `auto_chunk` (`bool`, padrão `True`). Divide por data a busca que passa do teto do portal e junta as partes, sem repetir linha; `False` mantém a busca inteira, e o teto vale.
* `data_julgamento_inicio`, `data_julgamento_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `relator` (`str | None`, padrão `None`). Nome inteiro, [pelo nome da opção](api-conventions.html.md#id1).
* `classe` (`str | None`, padrão `None`). Código CNJ da classe, como na lista do formulário (`"198"` é apelação cível).
* `assunto` (`str | None`, padrão `None`). Código CNJ do assunto, como na lista do formulário.
* `meio_tramitacao` (`Literal["FISICO", "ELETRONICO"] | None`, padrão `None`). Sem valor, busca os dois meios.
* `tipo_decisao` (`Literal["acordaos", "monocraticas", "todos"]`, padrão `'acordaos'`).
* `numero_processo` (`str | None`, padrão `None`). Número CNJ ou, nos processos físicos, o antigo, da coluna `numero_antigo` (`411707900`), com ou sem a máscara. Vale junto com os outros filtros; só por ele, passe `pesquisa=""`. As monocráticas do processo só vêm com `tipo_decisao="todos"`.

<a id="inputcpopgtrf"></a>

### TJPE e TRF5: `cpopg`

Filtros de `InputCpopgTRF`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

<a id="inputcjsgtjpi"></a>

### TJPI: `cjsg`

Filtros de `InputCJSGTJPI`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `count_only` (`bool`, padrão `False`). Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.
* `data_publicacao_inicio`, `data_publicacao_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `tipo` (`Literal["", "Acórdão", "Decisão Terminativa", "Súmula", "Tese de Turma de Uniformização"] | None`, padrão `None`). Valor do formulário, com acento; vazio ou `None` busca todos.
* `relator` (`str | None`, padrão `None`). Nome, [pelo nome da opção](api-conventions.html.md#id1) do formulário.
* `classe` (`str | None`, padrão `None`). Nome, [pelo nome da opção](api-conventions.html.md#id1) do formulário.
* `orgao` (`str | None`, padrão `None`). Órgão julgador, [pelo nome da opção](api-conventions.html.md#id1) do formulário.

<a id="inputcjsgtjpr"></a>

### TJPR: `cjsg`

Filtros de `InputCJSGTJPR`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `count_only` (`bool`, padrão `False`). Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.
* `data_publicacao_inicio`, `data_publicacao_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `data_julgamento_inicio`, `data_julgamento_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `buscar_em` (`Literal["ementa", "inteiro_teor"] | None`, padrão `'ementa'`). `inteiro_teor` procura no texto da decisão e na ementa, e é o que acha as monocráticas sem ementa; `None` usa o padrão.
* `numero_processo` (`str | None`, padrão `None`). Número CNJ, com ou sem a máscara, ou o antigo, como na coluna `processo` (`138114-2`). Vale junto com os outros filtros; só por ele, passe `pesquisa=""`.
* `incluir_corte_idh` (`bool`, padrão `False`). Mantém os precedentes da Corte IDH que o portal mistura à tabela; neles, os filtros de data não valem. Só no `cjsg`.
* `incluir_inteiro_teor` (`bool`, padrão `False`). Traz o texto inteiro de cada decisão na coluna `inteiro_teor`, que vem no mesmo pedido das ementas completas.

<a id="inputcjsgtjrj"></a>

### TJRJ: `cjsg`

Filtros de `InputCJSGTJRJ`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `count_only` (`bool`, padrão `False`). Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.
* `segundo_grau` (`bool`, padrão `True`). `False` deixa de fora as decisões do tribunal. Com `turmas_recursais=False`, levanta `ValidationError`.
* `turmas_recursais` (`bool`, padrão `True`). `False` deixa de fora as turmas recursais dos juizados. Com `segundo_grau=False`, levanta `ValidationError`.
* `ano_inicio` (`str | int | None`, padrão `None`). Primeiro ano de julgamento, o único filtro de data do portal. Sem valor, o mais antigo que o formulário da origem oferece (1975): sem `ano_inicio` nem `ano_fim`, a busca é em todos os anos.
* `ano_fim` (`str | int | None`, padrão `None`). Último ano de julgamento. Sem valor, o mais recente da origem (o corrente, ou 1998 nos Tribunais de Alçada).
* `competencia` (`Literal["1", "2", "3"] | Literal[1, 2, 3] | None`, padrão `None`). `1` cível, `2` criminal, `3` fazendária (só na Turma Recursal, e a busca deixa a 2ª instância de fora, com aviso). Sem valor, todas as da origem, uma busca para cada; o Conselho da Magistratura não tem competência.
* `origem` (`Literal["1", "2", "3", "4", "5"] | Literal[1, 2, 3, 4, 5] | None`, padrão `None`). Uma origem só do formulário, no lugar de `segundo_grau` e `turmas_recursais`: `1` 2ª instância, `2` Tribunal de Alçada Cível, `3` Tribunal de Alçada Criminal, `4` Turma Recursal, `5` Conselho da Magistratura.
* `tipo_acordao` (`bool`, padrão `True`). Inclui os acórdãos. `False` com `tipo_monocratica=False` levanta `ValidationError`.
* `tipo_monocratica` (`bool`, padrão `True`). Inclui as decisões monocráticas. `False` com `tipo_acordao=False` levanta `ValidationError`.
* `magistrado_codigo` (`str | None`, padrão `None`). Nome do magistrado, [pelo nome da opção](api-conventions.html.md#id1), com ou sem o título (`Des(a).`, `Juiz(a)`, `JDS. DES.`), ou o código dele: o `value` da opção no combo `cmbMagistrado` do [formulário](https://www3.tjrj.jus.br/ejuris/ConsultarJurisprudencia.aspx). Para mais de um, separe com `;`; a vírgula levanta `ValidationError`. O código que não existe dá zero decisões, com aviso quando a busca inteira vem vazia.
* `orgao_codigo` (`str | None`, padrão `None`). Nome do órgão julgador, [pelo nome da opção](api-conventions.html.md#id1), ou o código, separados por `;` como em `magistrado_codigo`: o `value` da opção no combo `cmbOrgaoJulgador`. O nome é procurado nas competências e nas instâncias da busca. O das câmaras criminais e das turmas recursais criminais e fazendárias, que o formulário só mostra com a competência escolhida, custa de um a três pedidos a mais, uma vez por raspador; o código, nenhum.

<a id="inputcjsgtjrn"></a>

### TJRN: `cjsg`

Filtros de `InputCJSGTJRN`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `count_only` (`bool`, padrão `False`). Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.
* `data_julgamento_inicio`, `data_julgamento_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `numero_processo` (`str | None`, padrão `None`). Número CNJ do processo.
* `classe` (`str | None`, padrão `None`). Nome, como `APELAÇÃO CÍVEL`, [pelo nome da opção](api-conventions.html.md#id1). A lista do portal não tem todos os nomes do SAJ: o que está fora dela vai como veio, com aviso se a busca não trouxer nada, e o escrito de outro jeito vai junto do que está nela.
* `orgao_julgador` (`str | None`, padrão `None`). Nome, como `Gabinete 2 da 3ª Turma Recursal`, [pelo nome da opção](api-conventions.html.md#id1). A lista do portal não tem todos os nomes do SAJ: o que está fora dela vai como veio, com aviso se a busca não trouxer nada, e o escrito de outro jeito vai junto do que está nela.
* `relator` (`str | None`, padrão `None`). Nome, como `PAULO LUCIANO MAIA MARQUES`, [pelo nome da opção](api-conventions.html.md#id1). A lista do portal não tem todos os nomes do SAJ: o que está fora dela vai como veio, com aviso se a busca não trouxer nada, e o escrito de outro jeito vai junto do que está nela. O portal compara com o `magistrado` do índice, que no 2º grau do SAJ quase nunca é o relator: lá, o nome do relator traz 0 decisões.
* `colegiado` (`str | None`, padrão `None`). Nome, como `Primeira Câmara Cível`, [pelo nome da opção](api-conventions.html.md#id1). A lista do portal não tem todos os nomes do SAJ: o que está fora dela vai como veio, com aviso se a busca não trouxer nada, e o escrito de outro jeito vai junto do que está nela.
* `sistema` (`Literal["", "PJE", "SAJ"] | None`, padrão `None`). Vazio busca todos.
* `decisoes` (`Literal["", "Decisão", "Acórdão", "Sentença"] | None`, padrão `None`). `Decisão` são as monocráticas, dos dois graus; `Acórdão`, as colegiadas, do 2º; `Sentença`, as do 1º. Vazio busca todas.
* `jurisdicoes` (`Literal["", "TJ", "TR"] | None`, padrão `None`). `TJ` (órgãos do Tribunal) ou `TR` (Turmas Recursais e de Uniformização), só do 2º grau e só do PJe: `TJ` deixa de fora as decisões do Tribunal no SAJ, que o portal não marca. Vazio busca todas; para separar as duas sem perder o SAJ, use a coluna `instancia`.
* `grau` (`Literal["", "1", "2"] | None`, padrão `None`). Vazio busca os dois.
* `buscar_em` (`Literal["ementa", "inteiro_teor"]`, padrão `'ementa'`). `inteiro_teor` busca no texto integral, que acórdãos, monocráticas e sentenças têm; no portal, só os acórdãos têm ementa.

<a id="inputcjsgtjro"></a>

### TJRO: `cjsg`

Filtros de `InputCJSGTJRO`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `count_only` (`bool`, padrão `False`). Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.
* `auto_chunk` (`bool`, padrão `True`). Divide por data a busca que passa do teto do portal e junta as partes, sem repetir linha; `False` mantém a busca inteira, e o teto vale.
* `data_julgamento_inicio`, `data_julgamento_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `tipo` (`str | list[str] | None`, padrão `['EMENTA', 'ACÓRDÃO']`). Tipos de documento, [pelo nome da opção](api-conventions.html.md#id1): `EMENTA`, `ACÓRDÃO`, `DECISÃO`, `SENTENÇA` e `VOTO`; sem valor, `["EMENTA", "ACÓRDÃO"]`. Os tipos que não são `EMENTA` trazem o documento inteiro, na coluna `inteiro_teor`; só as ementas, `["EMENTA"]`.
* `numero_processo` (`str | None`, padrão `None`). Número CNJ, com ou sem a máscara.
* `relator` (`str | None`, padrão `None`). Nome inteiro, como na coluna `relator` (`ROBERTO GIL DE OLIVEIRA`), [pelo nome da opção](api-conventions.html.md#id1).
* `orgao_julgador` (`int | str | None`, padrão `None`). Nome, como na coluna `orgao_julgador` (`1ª Turma Recursal - Gabinete 02`), [pelo nome da opção](api-conventions.html.md#id1), ou ID do órgão julgador, também conferido.
* `orgao_julgador_colegiado` (`int | str | None`, padrão `None`). Nome, como na coluna `orgao_julgador_colegiado` (`1ª Câmara Cível`), [pelo nome da opção](api-conventions.html.md#id1), ou ID do órgão colegiado. O portal não publica a lista dos IDs: o que não existe devolve zero resultados, sem erro.
* `classe` (`str | None`, padrão `None`). Nome inteiro, como na coluna `classe`, como `APELAÇÃO CÍVEL`, [pelo nome da opção](api-conventions.html.md#id1). A lista do portal traz as 300 classes de mais documentos: a que está fora dela vai como veio, com aviso se a busca não trouxer nada.
* `instancia` (`list | None`, padrão `None`). Como `[2]` ou `[1, 2]`. Com o `tipo` padrão, só de 2º grau, `[1]` devolve zero resultados sem `SENTENÇA`.
* `termo_exato` (`bool`, padrão `False`). Põe `pesquisa` entre aspas; termo que já traz aspas vai como veio.

<a id="inputcjsgtjrr"></a>

### TJRR: `cjsg`

Filtros de `InputCJSGTJRR`, passados por `**kwargs`.

* `diretorio` (`str | Path | None`, padrão `None`).
* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `count_only` (`bool`, padrão `False`). Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.
* `data_publicacao_inicio`, `data_publicacao_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `data_julgamento_inicio`, `data_julgamento_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `relator` (`str | list[str] | None`, padrão `None`). Nome regimental, [pelo nome da opção](api-conventions.html.md#id1), como na coluna `relator` (`"ALMIRO PADILHA"`); vale para as listas de 2º grau, da Turma Recursal e dos aposentados e ex-convocados.
* `orgao_julgador` (`str | list[str] | None`, padrão `None`). Nome, [pelo nome da opção](api-conventions.html.md#id1) (`"Primeira Turma Cível"`), ou código (`"PRIMEIRA_TURMA_CIVEL"`).
* `classe` (`str | None`, padrão `None`). Espécie de recurso, [pelo nome da opção](api-conventions.html.md#id1), como `Apelação Cível`, que a coluna `classe` traz como `AC - Apelação Cível`.
* `numero_processo` (`str | None`, padrão `None`). CNJ (20 dígitos) ou SISCOM (13), com ou sem máscara.

<a id="inputcjsgtjrs"></a>

### TJRS: `cjsg`

Filtros de `InputCJSGTJRS`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `count_only` (`bool`, padrão `False`). Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.
* `data_publicacao_inicio`, `data_publicacao_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `data_julgamento_inicio`, `data_julgamento_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `buscar_em` (`Literal["ementa", "inteiro_teor"] | None`, padrão `'ementa'`). `inteiro_teor` procura no texto completo, que inclui a ementa, mas o portal não acha assim as decisões do eproc: de 2020 em diante, faltam cada vez mais, e quase todas as de 2024 para cá (ver [Condutas dos sistemas](condutas-dos-sistemas.html.md)); `None` usa o padrão.
* `classe` (`int | str | None`, padrão `None`). Código do portal, como na coluna `cod_classe_cnj`, ou nome, [pelo nome da opção](api-conventions.html.md#id1). A lista do portal não traz todas as classes: `Recurso Inominado`, por exemplo, só vai pelo código, `460`. O nome que vale para mais de uma, como `Apelação`, levanta erro com os códigos. O código não é conferido: com um que não existe, a busca volta vazia.
* `assunto` (`int | str | None`, padrão `None`). Código do portal, como na coluna `cod_assunto_cnj`. Um nome levanta erro; com um código que não existe, a busca volta vazia.
* `orgao_julgador` (`int | str | None`, padrão `None`). Código do portal, como na coluna `cod_org_julg`, ou nome, [pelo nome da opção](api-conventions.html.md#id1). O código não é conferido: com um que não existe, a busca volta vazia.
* `relator` (`int | str | None`, padrão `None`). Código do portal, como na coluna `cod_relator`, ou nome, [pelo nome da opção](api-conventions.html.md#id1); casa com o relator ou com o redator do acórdão. O código não é conferido: com um que não existe, a busca volta vazia.
* `tipo_processo` (`str | None`, padrão `None`). Nome, como na coluna `tipo_processo`, [pelo nome da opção](api-conventions.html.md#id1). O que não está na lista do portal vai como veio, com aviso, porque ela não traz todos.
* `secao` (`str | None`, padrão `None`). Caixa e acento não importam (`Cível` vale); sem valor, as duas.
* `numero_processo` (`str | None`, padrão `None`). Número como o portal o guarda, com ou sem a máscara: o CNJ nas decisões do eproc e, nas do sistema anterior, o Themis, o antigo, da coluna `numero_themis` (`70068814219`). O CNJ de um processo do Themis dá zero decisões, com aviso. Vale junto com os outros filtros; só por ele, passe `pesquisa=""`.

<a id="inputcjsgtjsc"></a>

### TJSC: `cjsg`

Filtros de `InputCJSGTJSC`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `count_only` (`bool`, padrão `False`). Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.
* `data_publicacao_inicio`, `data_publicacao_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `data_julgamento_inicio`, `data_julgamento_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `segundo_grau` (`bool`, padrão `True`). `False` deixa de fora as decisões do tribunal. Com `turmas_recursais=False`, levanta `ValidationError`.
* `turmas_recursais` (`bool`, padrão `True`). `False` deixa de fora as turmas recursais dos juizados. Com `segundo_grau=False`, levanta `ValidationError`.
* `buscar_em` (`Literal["ementa", "inteiro_teor"] | None`, padrão `'ementa'`). `inteiro_teor` inclui a ementa; `None` usa o padrão.
* `processo` (`str | None`, padrão `None`).
* `tipo_documento` (`str | list[str] | None`, padrão `None`). Tipos de documento, [pelo nome da opção](api-conventions.html.md#id1): Acórdãos do Tribunal de Justiça, Decisões Monocráticas do Tribunal de Justiça, Despachos/Decisões da Vice-Presidência, Acórdãos das Turmas Recursais, Decisões Monocráticas das Turmas Recursais, Acórdãos das Turmas de Uniformização, Decisões Monocráticas das Turmas de Uniformização, Acórdãos do Conselho da Magistratura, Sentenças, Despachos/Decisões do Primeiro Grau, Termos de Audiência do Primeiro Grau. Sem valor, todos os das instâncias pedidas; não combina com `segundo_grau` nem `turmas_recursais`. As monocráticas, os despachos e os documentos do primeiro grau quase nunca têm ementa, e só aparecem com `buscar_em="inteiro_teor"`.

<a id="inputlistardiariotjsc"></a>

### TJSC: `listar_diario`

Filtros de `InputListarDiarioTJSC`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `edicao` (`int | None`, padrão `None`). Número da edição.
* `caderno` (`str | list[str] | None`, padrão `None`). Cadernos do diário, [pelo nome da opção](api-conventions.html.md#id1): Caderno Único (de 03/07/2006 a 14/08/2016), Caderno Jurisdicional do Tribunal de Justiça (de 15/08/2016 a 28/01/2022), Caderno Jurisdicional das Turmas de Recursos e de Uniformização (de 15/08/2016 a 28/01/2022), Caderno Jurisdicional das Comarcas (de 15/08/2016 a 28/01/2022), Caderno Jurisdicional do Poder Judiciário (desde 29/01/2022), Caderno Administrativo do Poder Judiciário (desde 15/08/2016). Sem valor, todos.
* `data_disponibilizacao_inicio`, `data_disponibilizacao_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

<a id="inputcjpgtjsp"></a>

### TJSP: `cjpg`

Filtros de `InputCJPGTJSP`, passados por `**kwargs`.

* `fonte` (`Literal["esaj", "eproc", "ambos"]`, padrão `'esaj'`). Onde buscar: no eSAJ, no eproc ou nos dois, um depois do outro, sem tirar a decisão que estiver nos dois. Com `"eproc"` ou `"ambos"`, o filtro que só o eSAJ entende (os ids de `listar_*` e `ementa`) levanta `ValidationError` antes de qualquer pedido, e também a busca sem `pesquisa`, número nem data de julgamento. Os filtros só do eproc (os `*_eproc`) pedem `fonte="eproc"`.
* `assunto_eproc` (`str | list[str] | None`, padrão `None`). No eproc (`fonte="eproc"`), o assunto principal, [pelo nome da opção](api-conventions.html.md#id1): um nome ou uma lista, que traz as decisões de qualquer um. O mesmo tema costuma ter vários nomes; os que existem, com as contagens, saem de `listar_facetas_eproc()`.
* `classe_eproc` (`str | list[str] | None`, padrão `None`). No eproc, a classe, [pelo nome da opção](api-conventions.html.md#id1), como `assunto_eproc`.
* `relator_eproc` (`str | list[str] | None`, padrão `None`). No eproc, o magistrado que assina a decisão (a coluna `relator`), [pelo nome da opção](api-conventions.html.md#id1), como `assunto_eproc`.
* `classe` (`int | str | list[int | str] | None`, padrão `None`). A coluna `id` de `listar_classes(grau="1")`; com lista, as de qualquer uma.
* `assunto` (`int | str | list[int | str] | None`, padrão `None`). A coluna `id` de `listar_assuntos(grau="1")`; com lista, os de qualquer um.
* `relator` (`int | str | list[int | str] | None`, padrão `None`). Magistrado que deu a sentença: a coluna `id` de `listar_relatores(grau="1")`; com lista, as decisões de qualquer um.
* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `count_only` (`bool`, padrão `False`). Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.
* `auto_chunk` (`bool`, padrão `True`). Divide por data a busca que passa do teto do portal e junta as partes, sem repetir linha; `False` mantém a busca inteira, e o teto vale.
* `data_julgamento_inicio`, `data_julgamento_fim` (`str | date | None`, padrão `None`). Só do eproc: a data do julgamento. Com `fonte="esaj"`, é o nome antigo de `data_disponibilizacao_*` e sai na 0.9.0. Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `id_processo` (`str | None`, padrão `None`). Número CNJ, com ou sem máscara: as decisões de um processo. No eproc, vai em `txtProcesso`.
* `vara_eproc` (`str | list[str] | None`, padrão `None`). No eproc, a vara (a coluna `orgao_julgador`), [pelo nome da opção](api-conventions.html.md#id1), como `assunto_eproc`.
* `tipo_decisao` (`Literal["sentenca", "monocratica"] | None`, padrão `None`). No eproc, `"sentenca"` ou `"monocratica"` (as demais decisões do juiz); `None`, as duas. Só com `fonte="eproc"`.
* `data_disponibilizacao_inicio`, `data_disponibilizacao_fim` (`str | date | None`, padrão `None`). Só do eSAJ: a data da disponibilização da sentença (a coluna `data_disponibilizacao`), que pode vir dias depois da data em que ela foi dada. Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `vara` (`int | str | list[int | str] | None`, padrão `None`). A coluna `id` de `listar_varas()` (ex.: `"1-1-1"`); com lista, as de qualquer uma.
* `max_passadas` (`int`, padrão `3`, de 1 a 10). O portal embaralha as decisões entre as páginas, e uma passada pode perder algumas. Na busca inteira (sem `paginas`, `retomada` nem `count_only`), se as decisões distintas não chegam ao total anunciado, a busca é percorrida de novo, até `max_passadas` vezes contando a primeira, ou até uma passada não trazer nada novo. `1` desliga.
* `tentativas_no_zero` (`int`, padrão `5`, de 1 a 10). Máximo de consultas à busca que volta sem resultados, contando a primeira. A segunda confirma o zero; as seguintes só saem enquanto ele demora 25 s ou mais, com pausas crescentes (10 s, depois 30, 60, 90 s), depois de um aviso (`BuscaVaziaRepetidaWarning`); se o último zero ainda é demorado (o tempo estourado do portal), emite `UserWarning`. `1` desliga a confirmação do zero.

<a id="inputcjsgtjsp"></a>

### TJSP: `cjsg`

Filtros de `InputCJSGTJSP`, passados por `**kwargs`.

* `fonte` (`Literal["esaj", "eproc", "ambos"]`, padrão `'esaj'`). Onde buscar: no eSAJ, no eproc ou nos dois, um depois do outro, sem tirar a decisão que estiver nos dois. Com `"eproc"` ou `"ambos"`, o filtro que só o eSAJ entende (os ids de `listar_*` e `ementa`) levanta `ValidationError` antes de qualquer pedido, e também a busca sem `pesquisa`, número nem data de julgamento. Os filtros só do eproc (os `*_eproc`) pedem `fonte="eproc"`.
* `segundo_grau` (`bool`, padrão `True`). `False` deixa de fora as decisões do tribunal. Com `turmas_recursais=False`, levanta `ValidationError`.
* `turmas_recursais` (`bool`, padrão `True`). `False` deixa de fora as turmas recursais dos juizados. Com `segundo_grau=False`, levanta `ValidationError`.
* `assunto_eproc` (`str | list[str] | None`, padrão `None`). No eproc (`fonte="eproc"`), o assunto principal, [pelo nome da opção](api-conventions.html.md#id1): um nome ou uma lista, que traz as decisões de qualquer um. O mesmo tema costuma ter vários nomes; os que existem, com as contagens, saem de `listar_facetas_eproc()`.
* `classe_eproc` (`str | list[str] | None`, padrão `None`). No eproc, a classe, [pelo nome da opção](api-conventions.html.md#id1), como `assunto_eproc`.
* `relator_eproc` (`str | list[str] | None`, padrão `None`). No eproc, o magistrado que assina a decisão (a coluna `relator`), [pelo nome da opção](api-conventions.html.md#id1), como `assunto_eproc`.
* `classe` (`int | str | list[int | str] | None`, padrão `None`). A coluna `id` de `listar_classes()`; com lista, as de qualquer uma.
* `assunto` (`int | str | list[int | str] | None`, padrão `None`). A coluna `id` de `listar_assuntos()`; com lista, os de qualquer um.
* `relator` (`int | str | list[int | str] | None`, padrão `None`). A coluna `id` de `listar_relatores()`; com lista, as decisões de qualquer um.
* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `count_only` (`bool`, padrão `False`). Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.
* `auto_chunk` (`bool`, padrão `True`). Divide por data a busca que passa do teto do portal e junta as partes, sem repetir linha; `False` mantém a busca inteira, e o teto vale.
* `data_julgamento_inicio`, `data_julgamento_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `numero_recurso` (`str | None`, padrão `None`). Número do recurso (a coluna `processo`), com ou sem máscara. No eproc, vai em `txtProcesso`, em que o recurso guarda o número do processo de origem.
* `tipo_decisao` (`Literal["acordao", "monocratica"]`, padrão `'acordao'`). `"acordao"`, os acórdãos; `"monocratica"`, as decisões monocráticas.
* `orgao_julgador_eproc` (`str | list[str] | None`, padrão `None`). No eproc, o órgão julgador (a coluna `orgao_julgador`), [pelo nome da opção](api-conventions.html.md#id1), como `assunto_eproc`.
* `ementa` (`str | None`, padrão `None`). Termo exigido na ementa.
* `comarca` (`int | str | list[int | str] | None`, padrão `None`). A coluna `id` de `listar_comarcas()`; com lista, as de qualquer uma.
* `orgao_julgador` (`int | str | list[int | str] | None`, padrão `None`). A coluna `id` de `listar_orgaos()`; com lista, os de qualquer um.
* `juiz_prolator` (`int | str | list[int | str] | None`, padrão `None`). Juiz de primeiro grau que deu a decisão recorrida: a coluna `id` de `listar_juizes_prolatores()`; com lista, as de qualquer um.
* `baixar_sg` (`bool | None`, padrão `None`). Deprecado, sai na 0.9.0: `True` é `turmas_recursais=False`, e `False`, `segundo_grau=False`.

<a id="inputcjpgtjto"></a>

### TJTO: `cjpg`

Filtros de `InputCJPGTJTO`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `count_only` (`bool`, padrão `False`). Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.

<a id="inputcjsgtjto"></a>

### TJTO: `cjsg`

Filtros de `InputCJSGTJTO`, passados por `**kwargs`.

* `segundo_grau` (`bool`, padrão `True`). `False` deixa de fora as decisões do tribunal. Com `turmas_recursais=False`, levanta `ValidationError`.
* `turmas_recursais` (`bool`, padrão `True`). `False` deixa de fora as turmas recursais dos juizados. Com `segundo_grau=False`, levanta `ValidationError`.
* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `count_only` (`bool`, padrão `False`). Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.
* `data_julgamento_inicio`, `data_julgamento_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `ordenacao` (`Literal["ASC", "DESC", "RELEV"]`, padrão `'DESC'`). `DESC` mais recentes, `ASC` mais antigos, `RELEV` mais relevantes.
* `numero_processo` (`str | None`, padrão `None`). Número CNJ do processo.
* `soementa` (`bool`, padrão `False`). Busca só no texto da ementa.
* `tipo_documento` (`Literal["acordaos", "decisoes", "sentencas"]`, padrão `'acordaos'`). `decisoes` são as monocráticas; `sentencas`, as poucas que o portal guarda nas turmas recursais.

<a id="inputcpopgtrf1"></a>

### TRF1: `cpopg`

Filtros de `InputCpopgTRF1`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

<a id="inputcposgtrf1"></a>

### TRF1: `cposg`

Filtros de `InputCposgTRF1`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

<a id="inputcjsgtrf2"></a>

### TRF2: `cjsg`

Filtros de `InputCJSGTRF2`, passados por `**kwargs`.

* `segundo_grau` (`bool`, padrão `True`). `False` deixa de fora as decisões do tribunal. Com `turmas_recursais=False`, levanta `ValidationError`.
* `turmas_recursais` (`bool`, padrão `True`). `False` deixa de fora as turmas recursais dos juizados. Com `segundo_grau=False`, levanta `ValidationError`.
* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `count_only` (`bool`, padrão `False`). Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.
* `data_publicacao_inicio`, `data_publicacao_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `data_julgamento_inicio`, `data_julgamento_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `processo` (`str | None`, padrão `None`). Número do processo, com ou sem a máscara.
* `classe` (`str | list[str] | None`, padrão `None`). Classe, ou lista delas, [pelo nome da opção](api-conventions.html.md#id1), conferido na lista do formulário. O portal repete nomes que só diferem na caixa ou no acento: escrito exatamente como um deles, vai só ele; de outro jeito, vão todos.
* `relator` (`str | list[str] | None`, padrão `None`). Relator (no primeiro grau, o magistrado), ou lista deles, [pelo nome da opção](api-conventions.html.md#id1), conferido na lista do formulário.
* `orgao_julgador` (`str | list[str] | None`, padrão `None`). Órgão julgador, ou lista deles, [pelo nome da opção](api-conventions.html.md#id1), conferido na lista do formulário.
* `buscar_em` (`Literal["inteiro_teor", "ementa", "caput"] | None`, padrão `'inteiro_teor'`). `inteiro_teor` inclui a ementa; `caput` é só o começo da ementa, com as palavras-chave. Fora do inteiro teor, faltam os documentos que o portal mostra sem ementa: quase todas as monocráticas e as decisões da Vice-Presidência e, no TRF4, quase todos os acórdãos das turmas recursais. `None` usa o padrão.
* `tipo_documento` (`str | list[str] | None`, padrão `None`). Tipos de documento, [pelo nome da opção](api-conventions.html.md#id1): Acórdão, Decisão monocrática, Súmula, Despacho/Decisão da Vice-Presidência, Sentença. Sem valor, todos. O portal não tinha nenhuma súmula em 26/12/2026, e as sentenças são as poucas que ele guarda junto das turmas recursais.
* `so_precedentes_relevantes` (`bool`, padrão `False`). Só os documentos que o tribunal marcou como precedente relevante.
* `agrupar_resultados` (`bool`, padrão `False`). Junta os documentos que o portal considera repetidos, e mostra um de cada grupo. No site, a opção vem marcada, e a contagem do navegador sai menor que a daqui. A busca agrupada não se divide por data.

<a id="inputcjsgtrf3"></a>

### TRF3: `cjsg`

Filtros de `InputCJSGTRF3`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `count_only` (`bool`, padrão `False`). Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.
* `data_publicacao_inicio`, `data_publicacao_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `data_julgamento_inicio`, `data_julgamento_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `segundo_grau` (`bool`, padrão `True`). `False` deixa de fora as decisões do tribunal. Com `turmas_recursais=False`, levanta `ValidationError`.
* `turmas_recursais` (`bool`, padrão `True`). `False` deixa de fora as turmas recursais dos juizados. Com `segundo_grau=False`, levanta `ValidationError`.
* `base` (`Literal["acordaos", "turmas_recursais", "monocraticas", "monocraticas_turmas_recursais"]`, padrão `'acordaos'`). `acordaos` ou `monocraticas`, do TRF3 e das Turmas Recursais dos JEFs. Deprecados, saem na 0.9.0: `turmas_recursais` e `monocraticas_turmas_recursais`, as mesmas duas com `segundo_grau=False`.
* `numero_processo` (`str | None`, padrão `None`). Com ou sem máscara.
* `relator` (`str | None`, padrão `None`). Nome do relator ou do relator para o acórdão, como no formulário (`NERY JUNIOR`), [sem conferência do nome](api-conventions.html.md#id2): o portal casa nomes parciais.
* `classe` (`str | None`, padrão `None`). Classe como no formulário, com a sigla (`AI - AGRAVO DE INSTRUMENTO`), [sem conferência do nome](api-conventions.html.md#id2).
* `orgao_julgador` (`str | None`, padrão `None`). Rótulo da opção (`3ª Turma`) ou nome indexado (`TERCEIRA TURMA`), [pelo nome da opção](api-conventions.html.md#id1); o valor da coluna `orgao_julgador` do resultado também serve. A busca manda o rótulo e o nome indexado, como o navegador, e traz os documentos gravados com qualquer dos dois. O nome diz a instância, e a busca só vai a ela. Rótulo de mais de uma opção (`5ª Turma` nos acórdãos) levanta `ValueError`; texto que não casa com nenhuma opção vai como está. Não existe nas bases de monocráticas.
* `ementa` (`str | None`, padrão `None`). Texto pesquisado só na ementa. Não existe nas bases de monocráticas.
* `indexacao` (`str | None`, padrão `None`). Texto pesquisado na indexação (“Objeto do Processo” nas Turmas Recursais). Não existe nas bases de monocráticas.
* `numero_classe` (`str | None`, padrão `None`). Número do processo dentro da classe (`1708075` em `Ap - APELAÇÃO CÍVEL - 1708075`, nos acórdãos antigos). Só nos acórdãos do TRF3.
* `sistema_interamericano` (`int | str | None`, padrão `None`). Caso da Corte IDH no campo “Sistema Interamericano”: o ID da opção (texto só de dígitos também vale) ou um trecho do nome (`Gomes Lund`), que tem de casar com uma só opção, senão `ValueError` com as opções. Nome sem letra nem dígito levanta `ValidationError` antes de qualquer pedido. Só nos acórdãos do TRF3.
* `legislacao` (`str | None`, padrão `None`). Texto pesquisado nas referências legislativas (`LEI-8080`, `LEI PELÉ FED LEI 9615 1998`). Só nos acórdãos do TRF3.
* `tamanho_pagina` (`Literal[10, 30, 50]`, padrão `50`).

<a id="inputcpopgtrf3"></a>

### TRF3: `cpopg`

Filtros de `InputCpopgTRF3`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

<a id="inputcposgtrf3"></a>

### TRF3: `cposg`

Filtros de `InputCposgTRF3`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

<a id="inputcjpgtrf4"></a>

### TRF4: `cjpg`

Filtros de `InputCJPGTRF4`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `count_only` (`bool`, padrão `False`). Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.
* `data_publicacao_inicio`, `data_publicacao_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `data_julgamento_inicio`, `data_julgamento_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `processo` (`str | None`, padrão `None`). Número do processo, com ou sem a máscara.
* `classe` (`str | list[str] | None`, padrão `None`). Classe, ou lista delas, [pelo nome da opção](api-conventions.html.md#id1), conferido na lista do formulário. O portal repete nomes que só diferem na caixa ou no acento: escrito exatamente como um deles, vai só ele; de outro jeito, vão todos.
* `relator` (`str | list[str] | None`, padrão `None`). Relator (no primeiro grau, o magistrado), ou lista deles, [pelo nome da opção](api-conventions.html.md#id1), conferido na lista do formulário.
* `orgao_julgador` (`str | list[str] | None`, padrão `None`). Órgão julgador, ou lista deles, [pelo nome da opção](api-conventions.html.md#id1), conferido na lista do formulário.

<a id="inputcjsgtrf4"></a>

### TRF4: `cjsg`

Filtros de `InputCJSGTRF4`, passados por `**kwargs`.

* `segundo_grau` (`bool`, padrão `True`). `False` deixa de fora as decisões do tribunal. Com `turmas_recursais=False`, levanta `ValidationError`.
* `turmas_recursais` (`bool`, padrão `True`). `False` deixa de fora as turmas recursais dos juizados. Com `segundo_grau=False`, levanta `ValidationError`.
* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `count_only` (`bool`, padrão `False`). Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.
* `data_publicacao_inicio`, `data_publicacao_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `data_julgamento_inicio`, `data_julgamento_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `processo` (`str | None`, padrão `None`). Número do processo, com ou sem a máscara.
* `classe` (`str | list[str] | None`, padrão `None`). Classe, ou lista delas, [pelo nome da opção](api-conventions.html.md#id1), conferido na lista do formulário. O portal repete nomes que só diferem na caixa ou no acento: escrito exatamente como um deles, vai só ele; de outro jeito, vão todos.
* `relator` (`str | list[str] | None`, padrão `None`). Relator (no primeiro grau, o magistrado), ou lista deles, [pelo nome da opção](api-conventions.html.md#id1), conferido na lista do formulário.
* `orgao_julgador` (`str | list[str] | None`, padrão `None`). Órgão julgador, ou lista deles, [pelo nome da opção](api-conventions.html.md#id1), conferido na lista do formulário.
* `buscar_em` (`Literal["inteiro_teor", "ementa", "caput"] | None`, padrão `'inteiro_teor'`). `inteiro_teor` inclui a ementa; `caput` é só o começo da ementa, com as palavras-chave. Fora do inteiro teor, faltam os documentos que o portal mostra sem ementa: quase todas as monocráticas e as decisões da Vice-Presidência e, no TRF4, quase todos os acórdãos das turmas recursais. `None` usa o padrão.
* `tipo_documento` (`str | list[str] | None`, padrão `None`). Tipos de documento, [pelo nome da opção](api-conventions.html.md#id1): Acórdão, Decisão monocrática, Despacho/Decisão da Vice-Presidência. Sem valor, todos.
* `so_precedentes_relevantes` (`bool`, padrão `False`). Só os documentos que o tribunal marcou como precedente relevante.
* `agrupar_resultados` (`bool`, padrão `False`). Junta os documentos que o portal considera repetidos, e mostra um de cada grupo. No site, a opção vem marcada, e a contagem do navegador sai menor que a daqui. A busca agrupada não se divide por data.

<a id="inputcpopgtrf6"></a>

### TRF6: `cpopg`

Filtros de `InputCpopgTRF6`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

## Agregadores

<a id="inputlistaratoscnj"></a>

### CNJ: `listar_atos`

Filtros de `InputListarAtosCNJ`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `tipo` (`str | list[str] | None`, padrão `None`). Tipo do ato, [pelo nome da opção](api-conventions.html.md#id1): `Resolução`, `Recomendação`, `Portaria`, `Provimento`…
* `numero` (`int | None`, padrão `None`). Só o número do ato, sem o ano.
* `ano` (`int | None`, padrão `None`).
* `situacao` (`str | None`, padrão `None`). Situação de hoje, [pelo nome da opção](api-conventions.html.md#id1): `Vigente`, `Alterado`, `Revogado`…
* `origem` (`str | None`, padrão `None`). Quem editou o ato, [pelo nome da opção](api-conventions.html.md#id1): `Presidência`, `Corregedoria`…
* `tema` (`str | None`, padrão `None`). Tema, [pelo nome da opção](api-conventions.html.md#id1), como `Gestão de Pessoas`. Muitos atos não têm tema.

<a id="inputlistarjusticaemnumeroscnj"></a>

### CNJ: `listar_justica_em_numeros`

Filtros de `InputListarJusticaEmNumerosCNJ`, passados por `**kwargs`.

* `atualizar` (`bool`, padrão `True`). `False` lê a cópia que já está em `cache_path`, sem nenhum pedido.
* `totais` (`bool`, padrão `False`). Traz também as linhas em que o CNJ soma o ramo inteiro, com a sigla `TJ`, `TRF`, `TRT`, `TRE`, `TJM` ou `JMU`. Sem `totais`, a pedida em `tribunal` vem assim mesmo.

<a id="inputlistarcomunicacoescomunicacnj"></a>

### ComunicaCNJ: `listar_comunicacoes`

Filtros de `InputListarComunicacoesComunicaCNJ`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `auto_chunk` (`bool`, padrão `True`). Divide por data a busca que passa do teto do portal e junta as partes, sem repetir linha; `False` mantém a busca inteira, e o teto vale.
* `numero_processo` (`str | None`, padrão `None`). Com ou sem máscara; vai à API (`numeroProcesso`) só com os dígitos. Para as comunicações de um processo, use este filtro: o termo livre não acha o processo pelo número. Obrigatório sem `pesquisa`; sem dígitos, conta como ausente.
* `sigla_tribunal` (`str | None`, padrão `None`). Sigla do tribunal de origem, como a coluna `siglaTribunal` a traz (`"TRT2"`, `"TJSP"`, `"TRE-SP"`), [pelo nome da opção](api-conventions.html.md#id1); vai à API como `siglaTribunal`. Restringe a busca e não dispensa `pesquisa` nem `numero_processo`.
* `data_disponibilizacao_inicio`, `data_disponibilizacao_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `itens_por_pagina` (`int`, padrão `1000`, de 5 a 1.000). Abaixo de 5, a API serve 5 por página assim mesmo.

<a id="inputcontarprocessosdatajud"></a>

### Datajud: `contar_processos`

Filtros de `InputContarProcessosDataJud`, passados por `**kwargs`.

* `numero_processo` (`str | list[str] | None`, padrão `None`). Um número CNJ ou uma lista deles; sem `tribunal`, o índice vem dos dígitos de justiça e tribunal do número (`4.01.38xx`, da Justiça Federal de Minas, vai ao TRF1 e ao TRF6).
* `tribunal` (`str | None`, padrão `None`). Sigla que escolhe o índice, como `"TJSP"`, `"TRT2"` ou `"TRE-SP"`.
* `ano_ajuizamento` (`int | None`, padrão `None`). Não combina com `data_ajuizamento_inicio` nem `data_ajuizamento_fim`.
* `classe` (`str | None`, padrão `None`). Código da classe processual na TPU do CNJ, como `"436"`. Só casa o código exato: o de uma classe que tem outras abaixo dela não traz os processos dessas.
* `assunto` (`list[str | int] | None`, padrão `None`). Códigos de assunto na TPU do CNJ, cada um exato, como em `classe`.
* `data_ajuizamento_inicio`, `data_ajuizamento_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `tipos_movimentacao` (`str | list[str] | None`, padrão `None`). Categorias de movimentação, [pelo nome da opção](api-conventions.html.md#id1): `decisao` (o ramo 3, Decisão, da TPU, sem os despachos); `sentenca` (os códigos de `julgamento` que registram sentença, sem recursos nem embargos de declaração); `julgamento` (o ramo 193, Julgamento: sentenças e acórdãos, com e sem resolução do mérito); `tutela` (tutela provisória e liminar, concedidas, negadas, revogadas, ratificadas ou prejudicadas: 332, 889, 785, 347, 339, 892, 792, 348, 12207, 12211, 12209, 12359); `transito_julgado` (848). O processo entra se tiver ao menos um dos códigos, somados aos de `movimentos_codigo`, que aceita qualquer outro, como o despacho (11009) e o mero expediente (11010). Os tribunais usam os códigos de sentença também nas ações originárias, como o habeas corpus; a coluna `grau` de `listar_processos` as separa. A lista inteira, com o nome de cada código na TPU do CNJ, está em `juscraper.aggregators.datajud.movimentos`.
* `movimentos_codigo` (`list[int | str] | None`, padrão `None`). Códigos TPU de movimentos.
* `orgao_julgador` (`str | None`, padrão `None`). Nome do órgão julgador, como `"Vara Civel de Brasilia"`, buscado como expressão: as palavras na ordem dada, sem distinguir maiúsculas, [sem conferência do nome](api-conventions.html.md#id2).
* `query` (`dict[str, Any] | None`, padrão `None`). Query Elasticsearch que vai literalmente na chave `query` do payload, no formato de https://datajud-wiki.cnj.jus.br/api-publica/: dá o que a requisição direta a `/<alias>/_search` dá (`must_not`, `should` com `minimum_should_match`, `range` em qualquer campo, `wildcard`, `nested`…). Não combina com os demais filtros e exige `tribunal`; a paginação (`size`, `sort`, `_source`, `search_after`) continua com a biblioteca.

<a id="inputlistarprocessosdatajud"></a>

### Datajud: `listar_processos`

Filtros de `InputListarProcessosDataJud`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `numero_processo` (`str | list[str] | None`, padrão `None`). Um número CNJ ou uma lista deles; sem `tribunal`, o índice vem dos dígitos de justiça e tribunal do número (`4.01.38xx`, da Justiça Federal de Minas, vai ao TRF1 e ao TRF6).
* `tribunal` (`str | None`, padrão `None`). Sigla que escolhe o índice, como `"TJSP"`, `"TRT2"` ou `"TRE-SP"`.
* `ano_ajuizamento` (`int | None`, padrão `None`). Não combina com `data_ajuizamento_inicio` nem `data_ajuizamento_fim`.
* `classe` (`str | None`, padrão `None`). Código da classe processual na TPU do CNJ, como `"436"`. Só casa o código exato: o de uma classe que tem outras abaixo dela não traz os processos dessas.
* `assunto` (`list[str | int] | None`, padrão `None`). Códigos de assunto na TPU do CNJ, cada um exato, como em `classe`.
* `data_ajuizamento_inicio`, `data_ajuizamento_fim` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `tipos_movimentacao` (`str | list[str] | None`, padrão `None`). Categorias de movimentação, [pelo nome da opção](api-conventions.html.md#id1): `decisao` (o ramo 3, Decisão, da TPU, sem os despachos); `sentenca` (os códigos de `julgamento` que registram sentença, sem recursos nem embargos de declaração); `julgamento` (o ramo 193, Julgamento: sentenças e acórdãos, com e sem resolução do mérito); `tutela` (tutela provisória e liminar, concedidas, negadas, revogadas, ratificadas ou prejudicadas: 332, 889, 785, 347, 339, 892, 792, 348, 12207, 12211, 12209, 12359); `transito_julgado` (848). O processo entra se tiver ao menos um dos códigos, somados aos de `movimentos_codigo`, que aceita qualquer outro, como o despacho (11009) e o mero expediente (11010). Os tribunais usam os códigos de sentença também nas ações originárias, como o habeas corpus; a coluna `grau` de `listar_processos` as separa. A lista inteira, com o nome de cada código na TPU do CNJ, está em `juscraper.aggregators.datajud.movimentos`.
* `movimentos_codigo` (`list[int | str] | None`, padrão `None`). Códigos TPU de movimentos.
* `orgao_julgador` (`str | None`, padrão `None`). Nome do órgão julgador, como `"Vara Civel de Brasilia"`, buscado como expressão: as palavras na ordem dada, sem distinguir maiúsculas, [sem conferência do nome](api-conventions.html.md#id2).
* `query` (`dict[str, Any] | None`, padrão `None`). Query Elasticsearch que vai literalmente na chave `query` do payload, no formato de https://datajud-wiki.cnj.jus.br/api-publica/: dá o que a requisição direta a `/<alias>/_search` dá (`must_not`, `should` com `minimum_should_match`, `range` em qualquer campo, `wildcard`, `nested`…). Não combina com os demais filtros e exige `tribunal`; a paginação (`size`, `sort`, `_source`, `search_after`) continua com a biblioteca.
* `mostrar_movs` (`bool`, padrão `False`). Inclui `movimentos` e `movimentacoes` em cada processo; sem eles, a paginação é mais leve. `tipos_movimentacao` e `movimentos_codigo` escolhem os processos, mas não mostram as movimentações: para ver a que casou com o filtro, e a data dela, use `mostrar_movs=True`.
* `tamanho_pagina` (`int`, padrão `5000`, de 10 a 10.000). Processos por requisição (`size`). No `HTTP 504` ou no timeout, o cliente repete o pedido com `size // 4`, com `UserWarning`, e passa a buscar cada página em pedaços desse tamanho; `paginas` continua contando páginas de `tamanho_pagina`. Valores perto do teto da API são instáveis.

<a id="inputcontarportribunalfalcao"></a>

### Falcao: `contar_por_tribunal`

Filtros de `InputContarPorTribunalFalcao`, passados por `**kwargs`.

* `colecao` (`str`, padrão `'acordaos'`). Uma de `acordaos`, `sentencas`, `decisoesmonocraticas`, `precedentes`, `recursorevista`.
* `data_juntada_inicio` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `data_juntada_fim` (`str | date | None`, padrão `None`). As duas datas não valem em `precedentes`, que não tem data de juntada.

<a id="inputlistardecisoesfalcao"></a>

### Falcao: `listar_decisoes`

Filtros de `InputListarDecisoesFalcao`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `auto_chunk` (`bool`, padrão `True`). Divide por data a busca que passa do teto do portal e junta as partes, sem repetir linha; `False` mantém a busca inteira, e o teto vale.
* `colecao` (`str`, padrão `'acordaos'`). Uma de `acordaos`, `sentencas`, `decisoesmonocraticas`, `precedentes`, `recursorevista`; `precedentes` traz enunciados (súmulas, OJs), e não decisões, e `recursorevista`, a decisão do TRT que admite ou não o recurso de revista, e não o julgamento dele no TST, que está em `acordaos`.
* `tamanho_pagina` (`int`, padrão `10`). Só `5` ou `10`, os tamanhos que o backend libera sem login.
* `tribunais` (`str | list[str] | None`, padrão `None`). Siglas, como `TST` ou `TRT3`, [pelo nome da opção](api-conventions.html.md#id1); `STF` e `STJ` só têm documentos em `precedentes`. Um valor, uma lista ou valores separados por vírgula.
* `relator` (`str | list[str] | None`, padrão `None`). O nome como no site, [pelo nome da opção](api-conventions.html.md#id1). Um valor, uma lista ou valores separados por vírgula.
* `orgao_julgador` (`str | list[str] | None`, padrão `None`). O nome como no site, [pelo nome da opção](api-conventions.html.md#id1). Um valor, uma lista ou valores separados por vírgula. `5ª Turma` leva também a `05ª Turma` do TRT3, se a lista do site a traz; para a de um tribunal só, some `tribunais`. O tribunal que a escreve por extenso (`Quinta Turma`) fica de fora.
* `classe` (`str | list[str] | None`, padrão `None`). Siglas da classe, como `ROT` ou `ATOrd`, as da coluna `classe_sigla` ([pelo nome da opção](api-conventions.html.md#id1)), e não o nome por extenso; não vale em `precedentes`. Um valor, uma lista ou valores separados por vírgula.
* `fase_processual` (`str | list[str] | None`, padrão `None`). Só com `colecao="sentencas"`: `CO` (Conhecimento), `EX` (Execução), `LIQ` (Liquidação), `ARQ` (Arquivado), `FASE PROCESSUAL - SEM INFORMAÇÃO` (Sem informação), pela sigla ou [pelo nome da opção](api-conventions.html.md#id1). Um valor, uma lista ou valores separados por vírgula.
* `prioridade` (`str | list[str] | None`, padrão `None`). O nome como no site, [pelo nome da opção](api-conventions.html.md#id1). Um valor, uma lista ou valores separados por vírgula. Não vale em `precedentes`.
* `tem_ementa` (`bool | None`, padrão `None`). `True`, só os documentos com ementa, e só com `colecao="acordaos"`; `False`, só os sem ementa.
* `somente_ementa` (`bool | None`, padrão `None`). Busca o termo só nas ementas, e então só nos documentos com ementa; só com `colecao="acordaos"`, e não combina com `tem_ementa=False`.
* `ordenacao` (`str | None`, padrão `None`). Uma de `mais_relevante`, `mais_recente`, `menos_recente`. Sem ela, `menos_recente` na coleta de todas as páginas e com `retomada`, salvo em `precedentes`; nos demais casos, a relevância do backend.
* `data_juntada_inicio` (`str | date | None`, padrão `None`). Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.
* `data_juntada_fim` (`str | date | None`, padrão `None`). Sem o início, a busca envia `dataInicio=1900-01-01`, porque o backend recusa `dataFim` sozinho; fim anterior a essa data é recusado.

<a id="inputauthjusbr"></a>

### JusBR: `auth`

Filtros de `InputAuthJusBR`, passados por `**kwargs`.

Sem filtros fora da assinatura.

<a id="inputauthgovbrjusbr"></a>

### JusBR: `auth_govbr`

Filtros de `InputAuthGovbrJusBR`, passados por `**kwargs`.

Sem filtros fora da assinatura.

<a id="inputcpopgjusbr"></a>

### JusBR: `cpopg`

Filtros de `InputCPOPGJusBR`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

<a id="inputdownloaddocumentsjusbr"></a>

### JusBR: `download_documents`

Filtros de `InputDownloadDocumentsJusBR`, passados por `**kwargs`.

* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `with_binary` (`bool`, padrão `False`). `True` baixa também o arquivo original de cada peça (em geral, o PDF), em bytes, na coluna `_raw_binary_api`: um pedido a mais por documento. O texto não depende dele.

<a id="inputauthgovbrpdpj"></a>

### PDPJ: `auth_govbr`

Filtros de `InputAuthGovbrPdpj`, passados por `**kwargs`.

Sem filtros fora da assinatura.

<a id="inputcontarpdpj"></a>

### PDPJ: `contar`

Filtros de `InputContarPdpj`, passados por `**kwargs`.

* `numero_processo` (`str | None`, padrão `None`).
* `numero_processo_sintetico` (`str | None`, padrão `None`).
* `id` (`str | None`, padrão `None`). Identificador interno do processo no Data Lake.
* `id_fonte_dados_codex` (`str | None`, padrão `None`). Campo `idFonteDadosCodex` da API.
* `cpf_cnpj_parte` (`str | None`, padrão `None`). CPF ou CNPJ da parte, com ou sem formatação.
* `nome_parte` (`str | None`, padrão `None`).
* `outro_nome_parte` (`str | None`, padrão `None`).
* `polo_parte` (`str | None`, padrão `None`). Um de `ASSISTENTE_DESINTERESSADO_AMICUS_CURAE`, `ATIVO`, `FISCAL_LEI`, `NAO_VINCULADOS`, `OUTROS_PARTICIPANTES`, `PASSIVO`, `TERCEIRO`, `TESTEMUNHA_JUIZO`, `VITIMA`, [pelo nome da opção](api-conventions.html.md#id1).
* `situacao_parte` (`str | None`, padrão `None`). Situação da parte, como `ATIVO` ou `BAIXADO`, [sem conferência do nome](api-conventions.html.md#id2).
* `nome_representante` (`str | None`, padrão `None`).
* `oab_representante` (`str | None`, padrão `None`). OABs separadas por vírgula, como `GO64656,SP12345`.
* `cpf_representante` (`str | None`, padrão `None`). CPF do representante, com ou sem formatação.
* `href` (`str | None`, padrão `None`). Caminho da pessoa, como `/pessoas/1fe353ba-98a2-5ba7-889b-324e2e901d09`.
* `id_assunto_judicial` (`str | None`, padrão `None`). Códigos numéricos de assunto separados por vírgula.
* `id_classe` (`str | None`, padrão `None`). Códigos numéricos de classe separados por vírgula.
* `id_orgao_julgador` (`int | str | list[int | str] | None`, padrão `None`). O cliente junta a lista por vírgula. Id vazio é recusado; texto em branco não filtra.
* `instancia` (`str | None`, padrão `None`). Um de `PRIMEIRO_GRAU`, `SEGUNDO_GRAU`, `TERCEIRO_GRAU`, `QUARTO_GRAU`, [pelo nome da opção](api-conventions.html.md#id1).
* `segmento_justica` (`str | None`, padrão `None`). Um de `JUSTICA_MILITAR_UNIAO`, `JUSTICA_MILITAR_ESTADUAL`, `JUSTICA_TRABALHO`, `JUSTICA_ELEITORAL`, `JUSTICA_FEDERAL`, `JUSTICA_ESTADUAL`, `SUPERIOR_TRIBUNAL_JUSTICA`, `SUPREMO_TRIBUNAL_FEDERAL`, `CONSELHO_NACIONAL_JUSTICA`, [pelo nome da opção](api-conventions.html.md#id1).
* `tribunal` (`str | None`, padrão `None`). Até cinco siglas separadas por vírgula, [sem conferência do nome](api-conventions.html.md#id2).
* `numero_historico` (`str | None`, padrão `None`). Número histórico da tramitação no STF, como `HC-244185`.
* `data_atualizacao_inicio`, `data_atualizacao_fim` (`str | None`, padrão `None`). Formato `yyyy-MM-dd'T'HH:mm:ss.SSS`.
* `data_primeiro_ajuizamento_inicio`, `data_primeiro_ajuizamento_fim` (`str | None`, padrão `None`). Formato `yyyy-MM-dd'T'HH:mm:ss.SSS`.

<a id="inputpesquisapdpj"></a>

### PDPJ: `pesquisa`

Filtros de `InputPesquisaPdpj`, passados por `**kwargs`.

* `numero_processo` (`str | None`, padrão `None`).
* `numero_processo_sintetico` (`str | None`, padrão `None`).
* `id` (`str | None`, padrão `None`). Identificador interno do processo no Data Lake.
* `id_fonte_dados_codex` (`str | None`, padrão `None`). Campo `idFonteDadosCodex` da API.
* `cpf_cnpj_parte` (`str | None`, padrão `None`). CPF ou CNPJ da parte, com ou sem formatação.
* `nome_parte` (`str | None`, padrão `None`).
* `outro_nome_parte` (`str | None`, padrão `None`).
* `polo_parte` (`str | None`, padrão `None`). Um de `ASSISTENTE_DESINTERESSADO_AMICUS_CURAE`, `ATIVO`, `FISCAL_LEI`, `NAO_VINCULADOS`, `OUTROS_PARTICIPANTES`, `PASSIVO`, `TERCEIRO`, `TESTEMUNHA_JUIZO`, `VITIMA`, [pelo nome da opção](api-conventions.html.md#id1).
* `situacao_parte` (`str | None`, padrão `None`). Situação da parte, como `ATIVO` ou `BAIXADO`, [sem conferência do nome](api-conventions.html.md#id2).
* `nome_representante` (`str | None`, padrão `None`).
* `oab_representante` (`str | None`, padrão `None`). OABs separadas por vírgula, como `GO64656,SP12345`.
* `cpf_representante` (`str | None`, padrão `None`). CPF do representante, com ou sem formatação.
* `href` (`str | None`, padrão `None`). Caminho da pessoa, como `/pessoas/1fe353ba-98a2-5ba7-889b-324e2e901d09`.
* `id_assunto_judicial` (`str | None`, padrão `None`). Códigos numéricos de assunto separados por vírgula.
* `id_classe` (`str | None`, padrão `None`). Códigos numéricos de classe separados por vírgula.
* `id_orgao_julgador` (`int | str | list[int | str] | None`, padrão `None`). O cliente junta a lista por vírgula. Id vazio é recusado; texto em branco não filtra.
* `instancia` (`str | None`, padrão `None`). Um de `PRIMEIRO_GRAU`, `SEGUNDO_GRAU`, `TERCEIRO_GRAU`, `QUARTO_GRAU`, [pelo nome da opção](api-conventions.html.md#id1).
* `segmento_justica` (`str | None`, padrão `None`). Um de `JUSTICA_MILITAR_UNIAO`, `JUSTICA_MILITAR_ESTADUAL`, `JUSTICA_TRABALHO`, `JUSTICA_ELEITORAL`, `JUSTICA_FEDERAL`, `JUSTICA_ESTADUAL`, `SUPERIOR_TRIBUNAL_JUSTICA`, `SUPREMO_TRIBUNAL_FEDERAL`, `CONSELHO_NACIONAL_JUSTICA`, [pelo nome da opção](api-conventions.html.md#id1).
* `tribunal` (`str | None`, padrão `None`). Até cinco siglas separadas por vírgula, [sem conferência do nome](api-conventions.html.md#id2).
* `numero_historico` (`str | None`, padrão `None`). Número histórico da tramitação no STF, como `HC-244185`.
* `data_atualizacao_inicio`, `data_atualizacao_fim` (`str | None`, padrão `None`). Formato `yyyy-MM-dd'T'HH:mm:ss.SSS`.
* `data_primeiro_ajuizamento_inicio`, `data_primeiro_ajuizamento_fim` (`str | None`, padrão `None`). Formato `yyyy-MM-dd'T'HH:mm:ss.SSS`.
* `retomada` (`str | Path | None`, padrão `None`). Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
* `fase` (`str | None`, padrão `None`). Um de `CONHECIMENTO`, `EXECUÇÃO`, `INVÁLIDO`, `INVESTIGATÓRIA`, `NÃO INFORMADO`, `OUTRO`, `PRÉ-PROCESSUAL`, [pelo nome da opção](api-conventions.html.md#id1).
* `situacao_atual` (`str | None`, padrão `None`). Um de `Arquivado definitivamente`, `Arquivado provisoriamente`, `Audiência conciliatória designada`, `Audiência não conciliatória designada`, `Baixado definitivamente`, `Concluso`, `Distribuição cancelada`, `Tramitando`, `Recurso interno iniciado`, `Remetido`, `Sessão do juri designada`, `Suspenso/sobrestado por despacho judicial`, `Suspenso/sobrestado por decisão judicial`, `Suspenso/Sobrestado por IRDR`, `Suspenso/sobrestado por Recurso Repetitivo`, `Suspenso/sobrestado por Repercussão Geral`, `Perícia agendada`, `Perícia designada`, `Perícia reagendada`, `Concluso para despacho`, `Concluso para decisão`, `Concluso para julgamento`, `Concluso para admissibilidade recursal`, `Audiência conciliatória redesignada`, `Audiência não conciliatória redesignada`, `Sessão do juri redesignada`, `Pendente`, `Suspenso/sobrestado por Ação de Controle Concentrado de Constitucionalidade`, `Suspenso/sobrestado por Controvérsia`, `Suspenso/sobrestado por Grupo de Representativos`, `Suspenso/sobrestado por IAC`, `Suspenso/sobrestado por Recurso de Revista Repetitiva`, `Supenso/Sobrestado por SIRDR`, `Remetido para outra instância`, `Suspenso/sobrestado por prejudicialidade de RE`, `Sessão Restaurativa designada`, `Sessão Restaurativa redesignada`, `Redistribuído para outro Tribunal`, `Denúncia/queixa recebida`, `Distribuído`, `Execução não criminal iniciada`, `Recebido pelo Tribunal`, `Fase processual iniciada`, `Classe evoluída para ação penal`, `Liquidação iniciada`, `Ato infracional iniciado`, `Classe evoluída para ato infracional`, `Execução não criminal`, `Remetido em grau de recurso`, [pelo nome da opção](api-conventions.html.md#id1).
* `tipo_operacao` (`str | None`, padrão `None`). Um de `Alteração de documentos`, `Alteração de metadados`, `Alteração de movimentos`, `Alteração de partes`, `Exclusão de processo`, `Identificação de petição inicial`, `Inserção de processo`, [pelo nome da opção](api-conventions.html.md#id1).
* `campo_ordenacao` (`str | None`, padrão `None`). A data da ordem decrescente; sem ele, `dataHoraUltimoMovimento`. Um de `dataHoraUltimoMovimento`, `dataHoraAtualizacao`, `dataHoraPrimeiroAjuizamento`, `dataHoraUltimoAjuizamento`, [pelo nome da opção](api-conventions.html.md#id1).
* `itens_por_pagina` (`int`, padrão `100`, mínimo 1). A API ignora o valor enviado em `maxElementsSize`. Use `paginas` para limitar a coleta.
