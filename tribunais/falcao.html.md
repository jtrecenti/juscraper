# Falcao: Falcão, a busca de jurisprudência da Justiça do Trabalho (TST e TRTs)

O que o juscraper coleta do Falcao: quantas por tribunal e período e decisões. Tudo direto no Python, sem abrir o site e copiar resultado por resultado. Comece criando o raspador:

```python
import juscraper as jus

falcao = jus.scraper("falcao")
```

## O que dá para coletar

Cada caixa do diagrama é um método, ou seja, um comando do raspador. Clique num método para ver todos os parâmetros dele na referência.

``

| Método                                                                                                                                     | O que faz                                                                                      |
|--------------------------------------------------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------|
| [`contar_por_tribunal`](../reference/falcao.html.md#juscraper.aggregators.falcao.client.FalcaoScraper.contar_por_tribunal) | Conta os documentos de cada tribunal numa coleção e num período, num pedido só.                |
| [`listar_decisoes`](../reference/falcao.html.md#juscraper.aggregators.falcao.client.FalcaoScraper.listar_decisoes)         | Consulta a jurisprudência da Justiça do Trabalho: acórdãos; os outros tipos, só com `colecao`. |

## O site que o juscraper consulta

Os métodos fazem, por você, a mesma consulta que uma pessoa faria nestas páginas. A diferença é que o resultado já chega organizado numa tabela, pronto para analisar.

### `listar_decisoes`: Decisões

![Pesquisa nacional de jurisprudência da Justiça do Trabalho (Falcão), que o método listar_decisoes faz por você](_static/prints/falcao-listar_decisoes.jpg)
```rst
Pesquisa nacional de jurisprudência da Justiça do Trabalho (Falcão), que o método listar_decisoes faz por você. Captura de 2026-12-22. [Abrir o site](https://jurisprudencia.jt.jus.br/)
```

## Para continuar

- [Exemplo completo](../notebooks/falcao.html.md): código e resultados de verdade, passo a passo.
- [Referência do Falcao](../reference/falcao.html.md): todos os métodos e parâmetros.
- [Filtros](../filtros.html.md): os filtros que cada busca aceita.
- [O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.html.md): cuidados antes de analisar os dados.
