# STF: Supremo Tribunal Federal

O que o juscraper coleta do STF: PDF de uma peça, PDFs das peças, quantas decisões, decisões e lista de peças dos autos. Tudo direto no Python, sem abrir o site e copiar resultado por resultado. Comece criando o raspador:

```python
import juscraper as jus

stf = jus.scraper("stf")
```

## O que dá para coletar

Cada caixa do diagrama é um método, ou seja, um comando do raspador. Clique num método para ver todos os parâmetros dele na referência.

``

| Método                                                                                                                  | O que faz                                                                                |
|-------------------------------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------|
| [`baixar_peca`](../reference/stf.html.md#juscraper.courts.stf.client.STFScraper.baixar_peca)         | Baixa o PDF de uma peça dos autos, a de uma linha do `listar_pecas`.                     |
| [`baixar_pecas`](../reference/stf.html.md#juscraper.courts.stf.client.STFScraper.baixar_pecas)       | Baixa o PDF de cada linha do `listar_pecas`; ver `baixar_peca`.                          |
| [`contar_decisoes`](../reference/stf.html.md#juscraper.courts.stf.client.STFScraper.contar_decisoes) | Conta os resultados de uma busca e devolve as facetas do portal, numa requisição só.     |
| [`listar_decisoes`](../reference/stf.html.md#juscraper.courts.stf.client.STFScraper.listar_decisoes) | Lista acórdãos ou decisões monocráticas da busca de jurisprudência do STF.               |
| [`listar_pecas`](../reference/stf.html.md#juscraper.courts.stf.client.STFScraper.listar_pecas)       | Lista as peças dos autos eletrônicos de cada processo, com o título que o STF dá a elas. |

## O site que o juscraper consulta

Os métodos fazem, por você, a mesma consulta que uma pessoa faria nestas páginas. A diferença é que o resultado já chega organizado numa tabela, pronto para analisar.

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

![Pesquisa de jurisprudência do STF: o método contar_decisoes devolve quantas decisões a busca encontra, sem baixar a lista](_static/prints/stf-listar_decisoes.jpg)
```rst
Pesquisa de jurisprudência do STF: o método contar_decisoes devolve quantas decisões a busca encontra, sem baixar a lista. Captura de 2026-12-22. [Abrir o site](https://jurisprudencia.stf.jus.br/pages/search)
```

### `listar_decisoes`: Decisões

![Pesquisa de jurisprudência do STF, que o método listar_decisoes faz por você, página a página](_static/prints/stf-listar_decisoes.jpg)
```rst
Pesquisa de jurisprudência do STF, que o método listar_decisoes faz por você, página a página. Captura de 2026-12-22. [Abrir o site](https://jurisprudencia.stf.jus.br/pages/search)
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
