# Referência da API

Esta parte lista tudo o que o juscraper oferece, método por método, com cada parâmetro, o que ele devolve e os erros possíveis. Ela é gerada a partir do próprio código, então está sempre de acordo com a versão publicada.

Se você está começando, prefira a [página de cada tribunal](../tribunais.html.md), que explica com exemplos e imagens.

## Função principal

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['tjac'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [TJACScraper](tjac.html.md#juscraper.courts.tjac.client.TJACScraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['tjal'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [TJALScraper](tjal.html.md#juscraper.courts.tjal.client.TJALScraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['tjam'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [TJAMScraper](tjam.html.md#juscraper.courts.tjam.client.TJAMScraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['tjce'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [TJCEScraper](tjce.html.md#juscraper.courts.tjce.client.TJCEScraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['tjms'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [TJMSScraper](tjms.html.md#juscraper.courts.tjms.client.TJMSScraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['tjsp'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [TJSPScraper](tjsp.html.md#juscraper.courts.tjsp.client.TJSPScraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['tjdft'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [TJDFTScraper](tjdft.html.md#juscraper.courts.tjdft.client.TJDFTScraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['tjrs'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [TJRSScraper](tjrs.html.md#juscraper.courts.tjrs.client.TJRSScraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['tjba'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [TJBAScraper](tjba.html.md#juscraper.courts.tjba.client.TJBAScraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['tjpr'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [TJPRScraper](tjpr.html.md#juscraper.courts.tjpr.client.TJPRScraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['tjpa'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [TJPAScraper](tjpa.html.md#juscraper.courts.tjpa.client.TJPAScraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['tjpe'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [TJPEScraper](tjpe.html.md#juscraper.courts.tjpe.client.TJPEScraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['tjmt'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [TJMTScraper](tjmt.html.md#juscraper.courts.tjmt.client.TJMTScraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['tjes'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [TJESScraper](tjes.html.md#juscraper.courts.tjes.client.TJESScraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['tjto'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [TJTOScraper](tjto.html.md#juscraper.courts.tjto.client.TJTOScraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['tjpb'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [TJPBScraper](tjpb.html.md#juscraper.courts.tjpb.client.TJPBScraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['tjpi'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [TJPIScraper](tjpi.html.md#juscraper.courts.tjpi.client.TJPIScraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['tjrn'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [TJRNScraper](tjrn.html.md#juscraper.courts.tjrn.client.TJRNScraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['tjro'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [TJROScraper](tjro.html.md#juscraper.courts.tjro.client.TJROScraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['tjrr'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [TJRRScraper](tjrr.html.md#juscraper.courts.tjrr.client.TJRRScraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['tjsc'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [TJSCScraper](tjsc.html.md#juscraper.courts.tjsc.client.TJSCScraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['tjrj'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [TJRJScraper](tjrj.html.md#juscraper.courts.tjrj.client.TJRJScraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['tjgo'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [TJGOScraper](tjgo.html.md#juscraper.courts.tjgo.client.TJGOScraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['tjmg'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [TJMGScraper](tjmg.html.md#juscraper.courts.tjmg.client.TJMGScraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['trf1'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [TRF1Scraper](trf1.html.md#juscraper.courts.trf1.client.TRF1Scraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['trf3'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [TRF3Scraper](trf3.html.md#juscraper.courts.trf3.client.TRF3Scraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['trf5'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [TRF5Scraper](trf5.html.md#juscraper.courts.trf5.client.TRF5Scraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['trf6'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [TRF6Scraper](trf6.html.md#juscraper.courts.trf6.client.TRF6Scraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['stf'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [STFScraper](stf.html.md#juscraper.courts.stf.client.STFScraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['tse'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [TSEScraper](tse.html.md#juscraper.courts.tse.client.TSEScraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['stm'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [STMScraper](stm.html.md#juscraper.courts.stm.client.STMScraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['datajud'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [DatajudScraper](datajud.html.md#juscraper.aggregators.datajud.client.DatajudScraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['jusbr'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [JusbrScraper](jusbr.html.md#juscraper.aggregators.jusbr.client.JusbrScraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['pdpj'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [PdpjScraper](pdpj.html.md#juscraper.aggregators.pdpj.client.PdpjScraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['comunica_cnj'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [ComunicaCNJScraper](comunica_cnj.html.md#juscraper.aggregators.comunica_cnj.client.ComunicaCNJScraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['falcao'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [FalcaoScraper](falcao.html.md#juscraper.aggregators.falcao.client.FalcaoScraper)

### juscraper.scraper(sigla: [str](https://docs.python.org/3/builtins/stdtypes.html#str), \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [Any](https://docs.python.org/3/library/typing.html#typing.Any)

Devolve o raspador do tribunal ou agregador indicado pela sigla.

* **Parâmetros:**
  * **sigla** – Sigla do tribunal ou agregador, como `"tjsp"` ou `"datajud"`;
    maiúsculas e minúsculas são equivalentes.
  * **\*args** – Repassados ao construtor do raspador.
  * **\*\*kwargs** – Repassados ao construtor do raspador, como `politica`;
    os aceitos variam de raspador para raspador.
* **Retorna:**
  Uma instância do raspador da sigla, como
  : [`TJSPScraper`](tjsp.html.md#juscraper.courts.tjsp.client.TJSPScraper) para `"tjsp"`.
* **Levanta:**
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Quando a sigla não corresponde a nenhum raspador. Para
        tribunal sem raspador por captcha do portal (TJAP, TJMA, TJSE, TRF2, TRF4), a
        mensagem diz o motivo.
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando o construtor do raspador não aceita um dos
        argumentos repassados.

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjsp = jus.scraper("tjsp")
>>> jusbr = jus.scraper("jusbr")
```

## Busca em vários tribunais

### juscraper.cjsg(tribunais, pesquisa, `*`, paginas=None, data_julgamento_inicio=None, data_julgamento_fim=None, data_publicacao_inicio=None, data_publicacao_fim=None, retomada=None)

Busca jurisprudência em vários tribunais e junta os resultados numa tabela.

Chama o `cjsg` de cada tribunal, um por vez, na ordem pedida, com os
mesmos parâmetros, e junta as tabelas. A coluna `tribunal` diz de onde
veio cada linha. Cada portal mantém o próprio escopo de decisões, o próprio
tamanho de página e a própria sintaxe de `pesquisa`: veja a página
[Buscar em vários tribunais](../varios-tribunais.html).

Só os parâmetros que querem dizer o mesmo em todo tribunal são aceitos.
`classe`, `relator` e `orgao_julgador` ficam de fora: o mesmo nome
recebe o código de uma lista no eSAJ, o nome em outros portais e uma lista
de nomes no TJMG. Para eles, chame o `cjsg` de cada tribunal e junte as
tabelas com `pd.concat`.

O TJGO e o TSE abrem o Chrome da máquina; `jus.cjsg` o fecha ao fim da
vez de cada um. Com `"todos"`, os dois entram, no fim da busca.

Antes do primeiro pedido, a chamada é conferida em todos os tribunais pelo
schema de cada um: o filtro que algum tribunal não tem, o termo que o
portal exige, o formato e a ordem das datas. As regras que o raspador só
confere na hora de baixar (no eSAJ, o período de publicação de até 1 ano
e `paginas` com período de julgamento de mais de 1 ano; a página além do
teto do portal) saem na vez do tribunal, antes do pedido dele, como falha
desse tribunal.

* **Parâmetros:**
  * **tribunais** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *Iterable* *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Siglas de [`scraper()`](#juscraper.scraper) dos raspadores com `cjsg`, como
    `"tjsp"` ou `["tjsp", "tjrj"]`, ou `"todos"`, todos os
    raspadores com `cjsg`, na ordem de [`scraper()`](#juscraper.scraper), com os que
    abrem o Chrome no fim. O STF e o Falcão buscam jurisprudência
    por `listar_decisoes` e ficam de fora. Com `"todos"`, o
    tribunal sem um dos filtros informados, ou cujo schema recusa a
    chamada, sai da busca, e um `UserWarning` diz quais e por quê;
    o `ValueError` só sai quando nenhum tribunal aceita a chamada.
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Termo de busca, enviado a cada portal como ele o recebe.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *np.integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based de cada tribunal; `None` baixa todas. A
    página tem tamanho diferente em cada portal.
  * **data_julgamento_inicio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *date* *|* *None*) – Início do período de julgamento. O TJBA, o
    TJGO, o TJMT e o TJRJ não têm o filtro.
  * **data_julgamento_fim** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *date* *|* *None*) – Fim do período de julgamento.
  * **data_publicacao_inicio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *date* *|* *None*) – Início do período de publicação; o TJSP e
    outros não têm o filtro.
  * **data_publicacao_fim** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *date* *|* *None*) – Fim do período de publicação.
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *Path* *|* *None*) – Pasta da coleta retomável. Cada tribunal grava na subpasta
    com a sigla dele (`<retomada>/tjsp`); repetida a mesma chamada
    com a mesma pasta, cada tribunal baixa só o que falta.
* **Retorna:**
  Uma linha por decisão, de todos os tribunais. Abrem a tabela, nesta
  : ordem, `tribunal` (a sigla em maiúsculas, como `"TJSP"`),
    `processo`, `data_julgamento`, `data_publicacao`, `classe`,
    `assunto`, `orgao_julgador`, `relator` e `ementa`, presentes mesmo quando
    nenhum tribunal as traz; seguem as demais colunas de cada tribunal,
    vazias nas linhas dos outros. No TJRS, `nome_tribunal`, como
    no `cjsg` do TJRS, separa o Tribunal de Justiça, as Turmas
    Recursais e o antigo Tribunal de Alçada.
* **Levanta:**
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Antes de qualquer pedido: sigla desconhecida, raspador sem
        `cjsg`, filtro que algum tribunal pedido não tem (a mensagem diz
        quais) ou chamada que o schema de algum tribunal recusa.
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – `tribunais` vazio ou com item que não é texto.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Algum tribunal falhou. Os demais são coletados
        mesmo assim; `.resultado` traz a tabela dos que deram certo e o
        parcial do que falhou no meio, e `.falhas` traz o erro de cada
        tribunal, com a sigla numa nota.
* **Tipo de retorno:**
  pd.DataFrame

### Exemplo

```pycon
>>> import juscraper as jus
>>> df = jus.cjsg(["tjsp", "tjrj", "tjpr"], "dano moral", paginas=1)
>>> df = jus.cjsg("todos", "dano moral", paginas=1)
```

### juscraper.cjpg(tribunais, pesquisa, `*`, paginas=None, data_julgamento_inicio=None, data_julgamento_fim=None, retomada=None)

Busca sentenças de primeiro grau em vários tribunais e junta os resultados numa tabela.

Faz com o `cjpg` o que [`cjsg()`](#juscraper.cjsg) faz com o `cjsg`: chama o de cada
tribunal, um por vez, na ordem pedida, com os mesmos parâmetros, e junta
as tabelas, com a coluna `tribunal`. Cada portal mantém o próprio escopo
e a própria sintaxe de `pesquisa`: veja a página
[Buscar em vários tribunais](../varios-tribunais.html).

Só os parâmetros que todo `cjpg` aceita estão aqui. Para os filtros
próprios de cada tribunal (`classe`, `vara`, `comarca`, a fonte
`"eproc"` do TJSP), chame o `cjpg` dele e junte as tabelas com
`pd.concat`. A chamada é conferida em todos os tribunais antes do
primeiro pedido, como em [`cjsg()`](#juscraper.cjsg).

* **Parâmetros:**
  * **tribunais** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *Iterable* *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Siglas de [`scraper()`](#juscraper.scraper) dos raspadores com `cjpg`
    (TJSP, TJMS, TJES, TJMG e TJTO), como `["tjsp", "tjes"]`, ou
    `"todos"`, com a mesma regra de [`cjsg()`](#juscraper.cjsg).
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Termo de busca, enviado a cada portal como ele o recebe.
    O eSAJ (TJSP e TJMS) recusa a busca sem termo e sem data.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *np.integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based de cada tribunal; `None` baixa todas. A
    página tem tamanho diferente em cada portal.
  * **data_julgamento_inicio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *date* *|* *None*) – Início do período. Cada portal o aplica à
    data que tem: a da sentença no TJTO e no eproc do TJSP, a da
    juntada no TJES, a da publicação no TJMG e a do campo “Data” da
    busca no eSAJ.
  * **data_julgamento_fim** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *date* *|* *None*) – Fim do período.
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *Path* *|* *None*) – Pasta da coleta retomável. Cada tribunal grava na subpasta
    com a sigla dele (`<retomada>/tjsp`).
* **Retorna:**
  Uma linha por decisão, de todos os tribunais. Abrem a tabela, nesta
  : ordem, `tribunal`, `processo`, `data_julgamento`, `classe`,
    `assunto`, `orgao_julgador` (a vara), `relator` (o
    magistrado), `comarca` e `inteiro_teor` (a sentença inteira),
    presentes mesmo quando nenhum tribunal as traz; seguem as demais
    colunas de cada tribunal, vazias nas linhas dos outros. O eSAJ não
    dá a data da sentença, só `data_disponibilizacao`, e o TJES, só
    `dt_juntada`, e o TJMG, só `data_publicacao`: neles,
    `data_julgamento` fica vazia. No TJMG, `inteiro_teor` também: o
    texto sai com o `baixar_sentencas` dele. O
    `cjpg` do TJTO traz por padrão os acórdãos das turmas recursais,
    com o texto em `ementa` e `inteiro_teor` vazio; as sentenças
    dele vêm só com `tipo_documento="sentencas"`, no `cjpg` do
    TJTO.
* **Levanta:**
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Antes de qualquer pedido: sigla desconhecida, raspador sem
        `cjpg` ou chamada que o schema de algum tribunal recusa.
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – `tribunais` vazio ou com item que não é texto.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Algum tribunal falhou, como em [`cjsg()`](#juscraper.cjsg).
* **Tipo de retorno:**
  pd.DataFrame

### Exemplo

```pycon
>>> import juscraper as jus
>>> df = jus.cjpg(["tjsp", "tjes", "tjto"], "dano moral",
...               data_julgamento_inicio="01/01/2025", data_julgamento_fim="31/01/2025")
>>> df = jus.cjpg("todos", "dano moral", paginas=1)
```

## Raspadores de tribunais

- [STF](stf.html.md): `STFScraper`
- [TSE](tse.html.md): `TSEScraper`
- [STM](stm.html.md): `STMScraper`
- [TJAC](tjac.html.md): `TJACScraper`
- [TJAL](tjal.html.md): `TJALScraper`
- [TJAM](tjam.html.md): `TJAMScraper`
- [TJBA](tjba.html.md): `TJBAScraper`
- [TJCE](tjce.html.md): `TJCEScraper`
- [TJDFT](tjdft.html.md): `TJDFTScraper`
- [TJES](tjes.html.md): `TJESScraper`
- [TJGO](tjgo.html.md): `TJGOScraper`
- [TJMG](tjmg.html.md): `TJMGScraper`
- [TJMS](tjms.html.md): `TJMSScraper`
- [TJMT](tjmt.html.md): `TJMTScraper`
- [TJPA](tjpa.html.md): `TJPAScraper`
- [TJPB](tjpb.html.md): `TJPBScraper`
- [TJPE](tjpe.html.md): `TJPEScraper`
- [TJPI](tjpi.html.md): `TJPIScraper`
- [TJPR](tjpr.html.md): `TJPRScraper`
- [TJRJ](tjrj.html.md): `TJRJScraper`
- [TJRN](tjrn.html.md): `TJRNScraper`
- [TJRO](tjro.html.md): `TJROScraper`
- [TJRR](tjrr.html.md): `TJRRScraper`
- [TJRS](tjrs.html.md): `TJRSScraper`
- [TJSC](tjsc.html.md): `TJSCScraper`
- [TJSP](tjsp.html.md): `TJSPScraper`
- [TJTO](tjto.html.md): `TJTOScraper`
- [TRF1](trf1.html.md): `TRF1Scraper`
- [TRF3](trf3.html.md): `TRF3Scraper`
- [TRF5](trf5.html.md): `TRF5Scraper`
- [TRF6](trf6.html.md): `TRF6Scraper`

## Raspadores de agregadores

- [ComunicaCNJ](comunica_cnj.html.md): `ComunicaCNJScraper`
- [Datajud](datajud.html.md): `DatajudScraper`
- [Falcao](falcao.html.md): `FalcaoScraper`
- [JusBR](jusbr.html.md): `JusbrScraper`
- [PDPJ](pdpj.html.md): `PdpjScraper`

## Erros

- [Exceções](excecoes.html.md): os erros que o juscraper levanta e quando.
