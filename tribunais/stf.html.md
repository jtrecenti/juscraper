# STF: Supremo Tribunal Federal

O que o juscraper coleta do STF: quantas decisões e decisões. Tudo direto no Python, sem abrir o site e copiar resultado por resultado. Comece criando o raspador:

```python
import juscraper as jus

stf = jus.scraper("stf")
```

## O que dá para coletar

Cada caixa do diagrama é um método, ou seja, um comando do raspador. Clique num método para ver todos os parâmetros dele na referência.

``

| Método                                                                                                                  | O que faz                                                                            |
|-------------------------------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------|
| [`contar_decisoes`](../reference/stf.html.md#juscraper.courts.stf.client.STFScraper.contar_decisoes) | Conta os resultados de uma busca e devolve as facetas do portal, numa requisição só. |
| [`listar_decisoes`](../reference/stf.html.md#juscraper.courts.stf.client.STFScraper.listar_decisoes) | Lista acórdãos ou decisões monocráticas da busca de jurisprudência do STF.           |

## O site que o juscraper consulta

Os métodos fazem, por você, a mesma consulta que uma pessoa faria nestas páginas. A diferença é que o resultado já chega organizado numa tabela, pronto para analisar.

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

## Para continuar

- [Exemplo completo](../stf.html.md): código e resultados de verdade, passo a passo.
- [Referência do STF](../reference/stf.html.md): todos os métodos e parâmetros.
- [Filtros](../filtros.html.md): os filtros que cada busca aceita.
- [O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.html.md): cuidados antes de analisar os dados.
