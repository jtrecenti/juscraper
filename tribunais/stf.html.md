# STF: Supremo Tribunal Federal

O que o juscraper coleta do STF: PDFs de acórdãos, um documento de audiência pública, documentos de audiências públicas, PDF de uma peça, PDFs das peças, partes, andamentos e decisões, quantas decisões, audiências públicas, decisões, estatísticas oficiais, quantas por classe, ministro e UF, julgados dos Informativos, notícias do tribunal e lista de peças dos autos. Tudo direto no Python, sem abrir o site e copiar resultado por resultado. Comece criando o raspador:

```python
import juscraper as jus

stf = jus.scraper("stf")
```

## O que dá para coletar

Cada caixa do diagrama é um método, ou seja, um comando do raspador. Clique num método para ver todos os parâmetros dele na referência.

``

| Método                                                                                                                                            | O que faz                                                                                                |
|---------------------------------------------------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------|
| [`baixar_acordaos`](../reference/stf.html.md#juscraper.courts.stf.client.STFScraper.baixar_acordaos)                           | Baixa o PDF do inteiro teor de cada linha do `listar_decisoes`.                                          |
| [`baixar_documento_audiencia`](../reference/stf.html.md#juscraper.courts.stf.client.STFScraper.baixar_documento_audiencia)     | Baixa um documento de audiência pública, o de uma linha do `listar_audiencias`.                          |
| [`baixar_documentos_audiencias`](../reference/stf.html.md#juscraper.courts.stf.client.STFScraper.baixar_documentos_audiencias) | Baixa o documento de cada linha do `listar_audiencias`; ver `baixar_documento_audiencia`.                |
| [`baixar_peca`](../reference/stf.html.md#juscraper.courts.stf.client.STFScraper.baixar_peca)                                   | Baixa o PDF de uma peça dos autos, a de uma linha do `listar_pecas`.                                     |
| [`baixar_pecas`](../reference/stf.html.md#juscraper.courts.stf.client.STFScraper.baixar_pecas)                                 | Baixa o PDF de cada linha do `listar_pecas`; ver `baixar_peca`.                                          |
| [`consultar_processos`](../reference/stf.html.md#juscraper.courts.stf.client.STFScraper.consultar_processos)                   | Consulta o acompanhamento processual de cada processo no portal do STF.                                  |
| [`contar_decisoes`](../reference/stf.html.md#juscraper.courts.stf.client.STFScraper.contar_decisoes)                           | Conta os resultados de uma busca, separados por tipo de documento, numa requisição só.                   |
| [`listar_audiencias`](../reference/stf.html.md#juscraper.courts.stf.client.STFScraper.listar_audiencias)                       | Lista as audiências públicas do STF, desde a primeira, de 2007, com os arquivos de cada uma.             |
| [`listar_decisoes`](../reference/stf.html.md#juscraper.courts.stf.client.STFScraper.listar_decisoes)                           | Lista os acórdãos da busca de jurisprudência do STF ou, com `base="decisoes"`, as decisões monocráticas. |
| [`listar_estatisticas`](../reference/stf.html.md#juscraper.courts.stf.client.STFScraper.listar_estatisticas)                   | Lista as estatísticas oficiais do STF por ano, uma série por chamada, num pedido só.                     |
| [`listar_facetas`](../reference/stf.html.md#juscraper.courts.stf.client.STFScraper.listar_facetas)                             | Conta os acórdãos ou as monocráticas de uma busca por classe, ministro, UF e órgão, numa requisição só.  |
| [`listar_informativos`](../reference/stf.html.md#juscraper.courts.stf.client.STFScraper.listar_informativos)                   | Lista os julgados de todos os Informativos do STF, desde o nº 1, de agosto de 1995.                      |
| [`listar_noticias`](../reference/stf.html.md#juscraper.courts.stf.client.STFScraper.listar_noticias)                           | Lista as notícias do portal do STF, com o texto inteiro, da mais nova para a mais antiga.                |
| [`listar_pecas`](../reference/stf.html.md#juscraper.courts.stf.client.STFScraper.listar_pecas)                                 | Lista as peças dos autos eletrônicos de cada processo, com o título que o STF dá a elas.                 |

## O site que o juscraper consulta

Os métodos fazem, por você, a mesma consulta que uma pessoa faria nestas páginas. A diferença é que o resultado já chega organizado numa tabela, pronto para analisar.

### `baixar_acordaos`: PDFs de acórdãos

![Pesquisa de jurisprudência do STF, de onde sai o endereço do PDF que o método baixar_acordaos baixa](_static/prints/stf-listar_decisoes.jpg)
```rst
Pesquisa de jurisprudência do STF, de onde sai o endereço do PDF que o método baixar_acordaos baixa. Captura de 2026-12-22. [Abrir o site](https://jurisprudencia.stf.jus.br/pages/search)
```

### `baixar_peca`: PDF de uma peça

![Visualizador de autos do STF: o método baixar_peca baixa em PDF uma peça da árvore](_static/prints/stf-listar_pecas.jpg)
```rst
Visualizador de autos do STF: o método baixar_peca baixa em PDF uma peça da árvore. Captura de 2026-12-23. [Abrir o site](https://redir.stf.jus.br/estfvisualizadorpub/jsp/consultarprocessoeletronico/ConsultarProcessoEletronico.jsf?seqobjetoincidente=2224694)
```

### `baixar_pecas`: PDFs das peças

![Visualizador de autos do STF: o método baixar_pecas baixa em PDF as peças escolhidas da árvore](_static/prints/stf-listar_pecas.jpg)
```rst
Visualizador de autos do STF: o método baixar_pecas baixa em PDF as peças escolhidas da árvore. Captura de 2026-12-23. [Abrir o site](https://redir.stf.jus.br/estfvisualizadorpub/jsp/consultarprocessoeletronico/ConsultarProcessoEletronico.jsf?seqobjetoincidente=2224694)
```

### `contar_decisoes`: Quantas decisões

![Pesquisa de jurisprudência do STF: o método contar_decisoes devolve quantos acórdãos e quantas monocráticas a busca encontra, sem baixar a lista](_static/prints/stf-listar_decisoes.jpg)
```rst
Pesquisa de jurisprudência do STF: o método contar_decisoes devolve quantos acórdãos e quantas monocráticas a busca encontra, sem baixar a lista. Captura de 2026-12-22. [Abrir o site](https://jurisprudencia.stf.jus.br/pages/search)
```

### `listar_decisoes`: Decisões

![Pesquisa de jurisprudência do STF, que o método listar_decisoes faz por você, página a página](_static/prints/stf-listar_decisoes.jpg)
```rst
Pesquisa de jurisprudência do STF, que o método listar_decisoes faz por você, página a página. Captura de 2026-12-22. [Abrir o site](https://jurisprudencia.stf.jus.br/pages/search)
```

### `listar_facetas`: Quantas por classe, ministro e UF

![Pesquisa de jurisprudência do STF: o método listar_facetas devolve os números que o portal mostra ao lado dos filtros, por classe, ministro, UF e órgão](_static/prints/stf-listar_decisoes.jpg)
```rst
Pesquisa de jurisprudência do STF: o método listar_facetas devolve os números que o portal mostra ao lado dos filtros, por classe, ministro, UF e órgão. Captura de 2026-12-22. [Abrir o site](https://jurisprudencia.stf.jus.br/pages/search)
```

### `listar_pecas`: Lista de peças dos autos

![Visualizador de autos do STF, com a árvore de peças do processo que o método listar_pecas organiza numa tabela](_static/prints/stf-listar_pecas.jpg)
```rst
Visualizador de autos do STF, com a árvore de peças do processo que o método listar_pecas organiza numa tabela. Captura de 2026-12-23. [Abrir o site](https://redir.stf.jus.br/estfvisualizadorpub/jsp/consultarprocessoeletronico/ConsultarProcessoEletronico.jsf?seqobjetoincidente=2224694)
```

## Para continuar

- [Exemplo completo](../stf.html.md): código e resultados de verdade, passo a passo.
- [Referência do STF](../reference/stf.html.md): todos os métodos e parâmetros.
- [Filtros](../filtros.html.md): os filtros que cada busca aceita.
- [O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.html.md): cuidados antes de analisar os dados.
