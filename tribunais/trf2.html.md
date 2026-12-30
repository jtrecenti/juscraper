# TRF2: Tribunal Regional Federal da 2ª Região

O que o juscraper coleta do TRF2: jurisprudência (acórdãos), PDF de um acórdão e PDFs de acórdãos. Tudo direto no Python, sem abrir o site e copiar resultado por resultado. Comece criando o raspador:

```python
import juscraper as jus

trf2 = jus.scraper("trf2")
```

## O que dá para coletar

Cada caixa do diagrama é um método, ou seja, um comando do raspador. Clique num método para ver todos os parâmetros dele na referência.

``

| Método                                                                                                                    | O que faz                                                                                     |
|---------------------------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------|
| [`cjsg`](../reference/trf2.html.md#juscraper.courts.trf2.client.TRF2Scraper.cjsg)                       | Busca acórdãos, monocráticas e decisões da Vice-Presidência no TRF2, com as turmas recursais. |
| [`baixar_acordao`](../reference/trf2.html.md#juscraper.courts.trf2.client.TRF2Scraper.baixar_acordao)   | Baixa o inteiro teor de um documento da busca, em HTML, como o portal o serve.                |
| [`baixar_acordaos`](../reference/trf2.html.md#juscraper.courts.trf2.client.TRF2Scraper.baixar_acordaos) | Baixa o inteiro teor de cada linha da busca, em HTML; ver `baixar_acordao`.                   |

## Para continuar

- [Exemplo completo](../notebooks/trf2.html.md): código e resultados de verdade, passo a passo.
- [Referência do TRF2](../reference/trf2.html.md): todos os métodos e parâmetros.
- [Filtros](../filtros.html.md): os filtros que cada busca aceita.
- [O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.html.md): cuidados antes de analisar os dados.
