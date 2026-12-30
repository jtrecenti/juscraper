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

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['trf2'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [TRF2Scraper](trf2.html.md#juscraper.courts.trf2.client.TRF2Scraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['trf3'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [TRF3Scraper](trf3.html.md#juscraper.courts.trf3.client.TRF3Scraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['trf4'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [TRF4Scraper](trf4.html.md#juscraper.courts.trf4.client.TRF4Scraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['trf5'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [TRF5Scraper](trf5.html.md#juscraper.courts.trf5.client.TRF5Scraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['trf6'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [TRF6Scraper](trf6.html.md#juscraper.courts.trf6.client.TRF6Scraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['stf'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [STFScraper](stf.html.md#juscraper.courts.stf.client.STFScraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['tse'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [TSEScraper](tse.html.md#juscraper.courts.tse.client.TSEScraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['stm'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [STMScraper](stm.html.md#juscraper.courts.stm.client.STMScraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['datajud'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [DatajudScraper](datajud.html.md#juscraper.aggregators.datajud.client.DatajudScraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['jusbr'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [JusbrScraper](jusbr.html.md#juscraper.aggregators.jusbr.client.JusbrScraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['pdpj'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [PdpjScraper](pdpj.html.md#juscraper.aggregators.pdpj.client.PdpjScraper)

### juscraper.scraper(sigla: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['cnj'], \*args: [Any](https://docs.python.org/3/library/typing.html#typing.Any), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [CNJScraper](cnj.html.md#juscraper.aggregators.cnj.client.CNJScraper)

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
        tribunal sem raspador por captcha do portal (TJAP, TJMA, TJSE), a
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

### juscraper.cjsg(tribunais, pesquisa, `*`, paginas=None, data_julgamento_inicio=None, data_julgamento_fim=None, data_publicacao_inicio=None, data_publicacao_fim=None, retomada=None, count_only=False)

Busca jurisprudência em vários tribunais e junta os resultados numa tabela.

Chama o `cjsg` de cada tribunal, um por vez, na ordem pedida, com os
mesmos parâmetros, e junta as tabelas. A coluna `tribunal` diz de onde
veio cada linha.

As contagens por tribunal não são comparáveis no padrão. Cada portal mantém o
próprio escopo: uns trazem só acórdãos, outros também monocráticas; uns
procuram o termo na ementa, outros no texto inteiro; com duas palavras, uns
exigem as duas, e outros, qualquer uma. Um
[`EscoposDiferentesWarning`](excecoes.html.md#juscraper.common.exceptions.EscoposDiferentesWarning) por chamada diz o
que muda entre os tribunais pedidos, e a página
[Buscar em vários tribunais](../varios-tribunais.html) traz a tabela completa.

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
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Termo de busca, enviado a cada portal como ele o recebe. Com
    mais de uma palavra, uns portais exigem todas e outros, qualquer uma;
    a frase entre aspas vale na maioria deles.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *np.integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based de cada tribunal; `None` baixa todas. A
    página tem tamanho diferente em cada portal.
  * **data_julgamento_inicio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *date* *|* *None*) – Início do período de julgamento. O TJBA, o
    TJES, o TJGO, o TJMT, o TJPI e o TJRJ não têm o filtro (o TJES só o
    tem nas bases antigas, pelo `cjsg` dele).
  * **data_julgamento_fim** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *date* *|* *None*) – Fim do período de julgamento.
  * **data_publicacao_inicio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *date* *|* *None*) – Início do período de publicação; o TJSP e
    outros não têm o filtro.
  * **data_publicacao_fim** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *date* *|* *None*) – Fim do período de publicação.
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *Path* *|* *None*) – Pasta da coleta retomável. Cada tribunal grava na subpasta
    com a sigla dele (`<retomada>/tjsp`); repetida a mesma chamada
    com a mesma pasta, cada tribunal baixa só o que falta.
  * **count_only** ([*bool*](https://docs.python.org/3/builtins/functions.html#bool)) – Só conta os resultados de cada tribunal, sem baixar as
    páginas. `paginas` e `retomada` são ignorados, com aviso.
* **Retorna:**
  Uma linha por decisão, de todos os tribunais. Abrem a tabela, nesta
  : ordem, `tribunal` (a sigla em maiúsculas, como `"TJSP"`),
    `processo`, `data_julgamento`, `data_publicacao`, `classe`,
    `assunto`, `orgao_julgador`, `instancia`, `tipo_decisao`,
    `relator` e `ementa`, presentes mesmo quando
    nenhum tribunal as traz; seguem as demais colunas de cada tribunal,
    vazias nas linhas dos outros. `instancia` diz de quem é a decisão,
    `"segundo_grau"` ou `"turma_recursal"`, em todos menos o STM e o
    TSE, que não têm turma recursal; sai vazia quando não é de nenhuma
    das duas ou o portal não diz, como em toda linha do TJPB.
    `tipo_decisao` é `"acordao"`, `"monocratica"`,
    `"sentenca"` ou outro valor da lista comum a todos os
    tribunais (`"sumula"`, `"resolucao"`, `"ementa"`…; ver “Buscar
    em vários tribunais” na documentação), pelo que o portal declara,
    sem dedução pela classe nem pelo texto. Sai vazia em toda linha do
    TJGO e do STM, que não dizem o tipo, e onde o rótulo do portal não
    basta, como na “monocrática” do TJBA que veio do SAJ.
    Com `count_only=True`, uma linha por tribunal, com `tribunal`,
    `total`, `limite` e `ressalva`. `limite` diz o que o total
    vale diante das linhas que a coleta completa traria: `"exato"`,
    `"minimo"`, `"maximo"` ou `"aproximado"`; `ressalva`, por
    quê, e sai vazia no exato.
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
>>> totais = jus.cjsg(["tjsp", "tjrj", "tjpr"], "dano moral", count_only=True)
```

### juscraper.cjpg(tribunais, pesquisa, `*`, paginas=None, data_inicio=None, data_fim=None, retomada=None, count_only=False)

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
  * **data_inicio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *date* *|* *None*) – Início do período. O nome não diz de que data porque
    cada portal filtra a que tem: a do julgamento no TJTO, a da
    juntada no TJES, a da publicação no TJMG e a da disponibilização
    no eSAJ (TJSP e TJMS). Os avisos de cada tribunal citam o nome do
    filtro no `cjpg` dele, como `data_disponibilizacao_inicio`.
  * **data_fim** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *date* *|* *None*) – Fim do período.
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *Path* *|* *None*) – Pasta da coleta retomável. Cada tribunal grava na subpasta
    com a sigla dele (`<retomada>/tjsp`).
  * **count_only** ([*bool*](https://docs.python.org/3/builtins/functions.html#bool)) – Só conta os resultados de cada tribunal, como em
    [`cjsg()`](#juscraper.cjsg). Aqui os totais também não são comparáveis: cada
    portal filtra o período por uma data diferente.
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
    texto sai com o `baixar_sentencas` dele. Com
    `count_only=True`, a tabela de contagens de [`cjsg()`](#juscraper.cjsg).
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
...               data_inicio="01/01/2025", data_fim="31/01/2025")
>>> df = jus.cjpg("todos", "dano moral", paginas=1)
```

## Processos de vários tribunais

### juscraper.cpopg(processos, `*`, retomada=None, download_pecas=False, diretorio=None)

Consulta processos de primeiro grau de vários tribunais, cada um no tribunal do número.

O tribunal sai do próprio número CNJ (segmento e tribunal, `J.TR`):
cada número vai ao `cpopg` do raspador desse tribunal, um tribunal por
vez, na ordem em que aparece, e as saídas, que têm formas diferentes em
cada portal, viram as mesmas tabelas. Veja a página
[Consultar processos de vários tribunais](../processos-varios-tribunais.html).

Têm `cpopg` o TJAC, o TJAL, o TJAM, o TJCE, o TJMS e o TJSP (eSAJ), o
TJPE e o TRF5 (consulta pública do PJe), o TRF1 e o TRF3 (API do PJe) e o
TRF6 (eproc). O número de outro tribunal, e o inválido, não é pedido:
sai em `processos` com `motivo_falha` `sem_consulta` ou
`entrada_invalida`, e um `UserWarning` os lista. No TJSP, a consulta é
a do eSAJ: o processo que corre no eproc sai `nao_encontrado`. O da
Justiça Federal de Minas anterior ao TRF6 (`4.01.38xx`) é consultado no
TRF6, para onde quase todos foram em 2022, e, se ele não o tem, no TRF1.

* **Parâmetros:**
  * **processos** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *Iterable* *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Número CNJ ou coleção deles (lista, tupla, a coluna de um
    DataFrame), de tribunais quaisquer, com ou sem máscara.
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *Path* *|* *None*) – Pasta da coleta retomável. Cada tribunal grava na subpasta
    com a sigla dele (`<retomada>/tjsp`); repetida a mesma chamada
    com a mesma pasta, cada tribunal consulta só o que falta.
  * **download_pecas** ([*bool*](https://docs.python.org/3/builtins/functions.html#bool)) – Baixa também as peças de cada processo, onde o
    raspador do tribunal oferece. Exige `diretorio`.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *Path* *|* *None*) – Onde gravar as peças, numa subpasta com a sigla de cada
    tribunal (`<diretorio>/trf1`). Só com `download_pecas=True`.
* **Retorna:**
  Dicionário de tabelas, ligadas por `tribunal`, `id_cnj` (o número
  : pedido, com máscara), `processo` (o número que o tribunal
    devolveu) e `pagina` (1, 2… entre as páginas que o número
    trouxe: o eSAJ traz uma por processo e incidente do mesmo
    número). `processos` tem os números pedidos, e só eles, uma
    linha por página, com `tribunal`, `id_cnj`, `processo`,
    `pagina`, `motivo_falha` (`None` no processo lido), `classe`,
    `assunto`, `orgao_julgador` e `data_distribuicao` na frente,
    seguidas das demais colunas de cada tribunal. `partes` tem uma
    linha por parte, com `polo`, `tipo`, `nome`, `documento` e
    `advogados` (lista de `{"nome", "oab"}`); `movimentacoes`,
    uma por movimentação, com `data`, `data_hora`, `movimento`
    (o andamento) e `observacao` (o complemento). As listas que só
    parte dos tribunais tem viram tabelas com o nome delas
    (`documentos`, `audiencias`, `incidentes`, as `pecas`…).
* **Levanta:**
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Antes de qualquer pedido: `download_pecas` sem
        `diretorio` (ou o contrário), ou `download_pecas` com número
        de tribunal cujo `cpopg` não baixa peças (o TRF6, aonde vão
        também os números `4.01.38xx`).
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – `processos` não é texto nem coleção de textos.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Algum tribunal falhou. Os demais são consultados
        mesmo assim; `.resultado` traz o dicionário de tabelas, com os
        números do tribunal que falhou em `processos`, com o motivo, e
        `.falhas` traz o erro de cada tribunal, com a sigla numa nota.
* **Tipo de retorno:**
  [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), pd.DataFrame]

### Exemplo

```pycon
>>> import juscraper as jus
>>> res = jus.cpopg(["1000149-71.2024.8.26.0346", "0800123-45.2023.4.05.8300"])
>>> res["processos"][["tribunal", "processo", "classe", "motivo_falha"]]
```

### juscraper.cposg(processos, `*`, retomada=None, download_pecas=False, diretorio=None)

Consulta processos de segundo grau de vários tribunais, cada um no tribunal do número.

Como [`cpopg()`](#juscraper.cpopg), com o `cposg` de cada raspador: o do eSAJ
(TJSP, TJAC, TJAL, TJAM, TJCE e TJMS), o do TJMG e o do TRF1 e do TRF3
(API do PJe). No TJMG, o número pedido traz todos os recursos dele, uma
página de `processos` por recurso, com o número do recurso em
`processo`; no eSAJ, os que a busca do número lista. Os números da Justiça Federal de Minas
(`4.01.38xx`) vão ao TRF1, que avisa que eles passaram ao TRF6, cujo 2º
grau o juscraper não consulta.

* **Parâmetros:**
  * **processos** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *Iterable* *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Número CNJ ou coleção deles (lista, tupla, a coluna de um
    DataFrame), de tribunais quaisquer, com ou sem máscara.
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *Path* *|* *None*) – Pasta da coleta retomável. Cada tribunal grava na subpasta
    com a sigla dele (`<retomada>/tjsp`); repetida a mesma chamada
    com a mesma pasta, cada tribunal consulta só o que falta.
  * **download_pecas** ([*bool*](https://docs.python.org/3/builtins/functions.html#bool)) – Baixa também as peças de cada processo, onde o
    raspador do tribunal oferece. Exige `diretorio`.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *Path* *|* *None*) – Onde gravar as peças, numa subpasta com a sigla de cada
    tribunal (`<diretorio>/trf1`). Só com `download_pecas=True`.
* **Retorna:**
  As tabelas de [`cpopg()`](#juscraper.cpopg). Do `cposg` do eSAJ vêm também
  : `decisoes`, `composicao`, `primeira_inst` e `historico`.
* **Levanta:**
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Antes de qualquer pedido: `download_pecas` sem
        `diretorio` (ou o contrário), ou `download_pecas` com número
        de tribunal cujo `cposg` não baixa peças (os do eSAJ e o TJMG).
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – `processos` não é texto nem coleção de textos.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Algum tribunal falhou; como em [`cpopg()`](#juscraper.cpopg).
* **Tipo de retorno:**
  [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), pd.DataFrame]

### Exemplo

```pycon
>>> import juscraper as jus
>>> res = jus.cposg(["0022175-24.2003.8.26.0344", "5000344-57.2025.8.13.0461"])
>>> res["partes"]
```

### juscraper.vinculos(processos, `*`, retomada=None)

Lista os recursos, cumprimentos de sentença e outros processos ligados a cada número, de vários tribunais.

Cada número vai ao `vinculos` do raspador do tribunal dele, que sai do
próprio número, como em [`cpopg()`](#juscraper.cpopg) (também na escolha entre o TRF6 e o
TRF1 dos números de Minas), um tribunal por vez, e as tabelas,
que têm as mesmas colunas em todos, viram uma só. O que cada portal
mostra, e o que fica de fora, está na página
[Processos ligados](../vinculos.html).

Têm `vinculos` o TJAC, o TJAL, o TJAM, o TJCE, o TJMS e o TJSP (eSAJ), o
TJMG, o TJPE, o TRF1, o TRF3 e o TRF5 (PJe) e o TRF6 (eproc). O número de
outro tribunal, e o inválido, não é pedido: sai com `motivo_falha`
`sem_consulta` ou `entrada_invalida`, e um `UserWarning` os lista.

A busca segue um nível só: para ver os embargos de um agravo, chame de
novo com o número do agravo. O cumprimento de sentença nos mesmos autos
não aparece, porque o número do processo não muda.

* **Parâmetros:**
  * **processos** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *Iterable* *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Número CNJ ou coleção deles (lista, tupla, a coluna de um
    DataFrame), de tribunais quaisquer, com ou sem máscara.
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *Path* *|* *None*) – Pasta da coleta retomável. Cada tribunal grava na subpasta
    com a sigla dele (`<retomada>/tjsp`); repetida a mesma chamada
    com a mesma pasta, cada tribunal consulta só o que falta. Não use
    a pasta de [`cpopg()`](#juscraper.cpopg) nem de [`cposg()`](#juscraper.cposg).
* **Retorna:**
  Uma linha por vínculo ou, sem nenhum, uma por fonte consultada, na
  : ordem dos pedidos: todo número pedido aparece. As colunas são
    `id_cnj` (o número pedido, com máscara), `tribunal`, `fonte`
    (`cpopg` ou `cposg`), `situacao` (`vinculado`,
    `sem_vinculo`, que só diz que aquela fonte declara não haver, ou
    `nao_informado`), `sentido` (o que o outro processo é:
    `derivado`, `principal` ou `relacionado`), `tipo`
    (`cumprimento`, `recurso` ou `outro`),
    `processo_vinculado`, `id_vinculado`, `classe`, `relacao`,
    `data` e `motivo_falha`. `fonte` fica vazia no número que
    não chegou a ser consultado, e `tribunal`, no inválido.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – `processos` não é texto nem coleção de textos.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Algum tribunal falhou. Os demais são consultados
        mesmo assim; `.resultado` traz a tabela, com os números do
        tribunal que falhou como `nao_informado`, com o motivo, e
        `.falhas` traz o erro de cada tribunal, com a sigla numa nota.
* **Tipo de retorno:**
  pd.DataFrame

### Exemplo

```pycon
>>> import juscraper as jus
>>> df = jus.vinculos(["1000149-71.2024.8.26.0346", "1008828-35.2021.4.01.3502"])
>>> df[["id_cnj", "tribunal", "fonte", "situacao", "sentido", "tipo", "processo_vinculado"]]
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
- [TRF2](trf2.html.md): `TRF2Scraper`
- [TRF3](trf3.html.md): `TRF3Scraper`
- [TRF4](trf4.html.md): `TRF4Scraper`
- [TRF5](trf5.html.md): `TRF5Scraper`
- [TRF6](trf6.html.md): `TRF6Scraper`

## Raspadores de agregadores

- [CNJ](cnj.html.md): `CNJScraper`
- [ComunicaCNJ](comunica_cnj.html.md): `ComunicaCNJScraper`
- [Datajud](datajud.html.md): `DatajudScraper`
- [Falcao](falcao.html.md): `FalcaoScraper`
- [JusBR](jusbr.html.md): `JusbrScraper`
- [PDPJ](pdpj.html.md): `PdpjScraper`

## Erros

- [Exceções](excecoes.html.md): os erros que o juscraper levanta e quando.
