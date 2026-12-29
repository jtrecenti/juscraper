# CNJ: Conselho Nacional de Justiça, os dados e os atos normativos que ele publica

O que o juscraper coleta do CNJ: texto e ficha dos atos, atos normativos, indicadores da base e base do Justiça em Números. Tudo direto no Python, sem abrir o site e copiar resultado por resultado. Comece criando o raspador:

```python
import juscraper as jus

cnj = jus.scraper("cnj")
```

## O que dá para coletar

Cada caixa do diagrama é um método, ou seja, um comando do raspador. Clique num método para ver todos os parâmetros dele na referência.

``

| Método                                                                                                                                           | O que faz                                                                                    |
|--------------------------------------------------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------|
| [`detalhar_atos`](../reference/cnj.html.md#juscraper.aggregators.cnj.client.CNJScraper.detalhar_atos)                         | Traz o texto e a ficha de cada ato normativo, num pedido por ato.                            |
| [`listar_atos`](../reference/cnj.html.md#juscraper.aggregators.cnj.client.CNJScraper.listar_atos)                             | Lista os atos normativos do CNJ: resoluções, recomendações, portarias, provimentos e outros. |
| [`listar_indicadores`](../reference/cnj.html.md#juscraper.aggregators.cnj.client.CNJScraper.listar_indicadores)               | Lista os indicadores do Justiça em Números: a sigla e a descrição de cada coluna da base.    |
| [`listar_justica_em_numeros`](../reference/cnj.html.md#juscraper.aggregators.cnj.client.CNJScraper.listar_justica_em_numeros) | Lista a base do Justiça em Números, com uma linha por tribunal e ano, desde 2009.            |

## Para continuar

- [Exemplo completo](../cnj.html.md): código e resultados de verdade, passo a passo.
- [Referência do CNJ](../reference/cnj.html.md): todos os métodos e parâmetros.
- [Filtros](../filtros.html.md): os filtros que cada busca aceita.
- [O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.html.md): cuidados antes de analisar os dados.
