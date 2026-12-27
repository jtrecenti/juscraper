# TSE: Tribunal Superior Eleitoral

O que o juscraper coleta do TSE: jurisprudência (acórdãos), inteiro teor de uma decisão e inteiros teores. Tudo direto no Python, sem abrir o site e copiar resultado por resultado. Comece criando o raspador:

```python
import juscraper as jus

tse = jus.scraper("tse")
```

## O que dá para coletar

Cada caixa do diagrama é um método, ou seja, um comando do raspador. Clique num método para ver todos os parâmetros dele na referência.

``

| Método                                                                                                                                | O que faz                                                                                        |
|---------------------------------------------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------|
| [`cjsg`](../reference/tse.html.md#juscraper.courts.tse.client.TSEScraper.cjsg)                                     | Busca acórdãos e resoluções do TSE; monocráticas, só com `tipo_decisao`, e TREs, com `tribunal`. |
| [`baixar_inteiro_teor`](../reference/tse.html.md#juscraper.courts.tse.client.TSEScraper.baixar_inteiro_teor)       | Baixa o PDF do inteiro teor de uma decisão do TSE ou de um TRE.                                  |
| [`baixar_inteiros_teores`](../reference/tse.html.md#juscraper.courts.tse.client.TSEScraper.baixar_inteiros_teores) | Baixa o PDF do inteiro teor de várias decisões, uma linha por decisão.                           |

## O site que o juscraper consulta

Os métodos fazem, por você, a mesma consulta que uma pessoa faria nestas páginas. A diferença é que o resultado já chega organizado numa tabela, pronto para analisar.

### `baixar_inteiro_teor`: Inteiro teor de uma decisão

![Portal de jurisprudência do TSE, onde fica o inteiro teor que o método baixar_inteiro_teor baixa em PDF](_static/prints/tse-baixar_inteiro_teor.jpg)
```rst
Portal de jurisprudência do TSE, onde fica o inteiro teor que o método baixar_inteiro_teor baixa em PDF. Captura de 2026-12-22. [Abrir o site](https://jurisprudencia.tse.jus.br/)
```

### `baixar_inteiros_teores`: Inteiros teores

![Portal de jurisprudência do TSE: o método baixar_inteiros_teores baixa o inteiro teor de vários julgados de uma vez](_static/prints/tse-baixar_inteiro_teor.jpg)
```rst
Portal de jurisprudência do TSE: o método baixar_inteiros_teores baixa o inteiro teor de vários julgados de uma vez. Captura de 2026-12-22. [Abrir o site](https://jurisprudencia.tse.jus.br/)
```

## Para continuar

- [Exemplo completo](../notebooks/tse.html.md): código e resultados de verdade, passo a passo.
- [Referência do TSE](../reference/tse.html.md): todos os métodos e parâmetros.
- [Filtros](../filtros.html.md): os filtros que cada busca aceita.
- [O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.html.md): cuidados antes de analisar os dados.
