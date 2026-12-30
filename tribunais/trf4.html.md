# TRF4: Tribunal Regional Federal da 4ª Região

O que o juscraper coleta do TRF4: jurisprudência (acórdãos), sentenças de 1ª instância, PDF de um acórdão e PDFs de acórdãos. Tudo direto no Python, sem abrir o site e copiar resultado por resultado. Comece criando o raspador:

```python
import juscraper as jus

trf4 = jus.scraper("trf4")
```

## O que dá para coletar

Cada caixa do diagrama é um método, ou seja, um comando do raspador. Clique num método para ver todos os parâmetros dele na referência.

``

| Método                                                                                                                    | O que faz                                                                                     |
|---------------------------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------|
| [`cjsg`](../reference/trf4.html.md#juscraper.courts.trf4.client.TRF4Scraper.cjsg)                       | Busca acórdãos, monocráticas e decisões da Vice-Presidência no TRF4, com as turmas recursais. |
| [`cjpg`](../reference/trf4.html.md#juscraper.courts.trf4.client.TRF4Scraper.cjpg)                       | Busca as sentenças das varas federais que o TRF4 pôs na pesquisa de jurisprudência.           |
| [`baixar_acordao`](../reference/trf4.html.md#juscraper.courts.trf4.client.TRF4Scraper.baixar_acordao)   | Baixa o inteiro teor de um documento da busca, em HTML, como o portal o serve.                |
| [`baixar_acordaos`](../reference/trf4.html.md#juscraper.courts.trf4.client.TRF4Scraper.baixar_acordaos) | Baixa o inteiro teor de cada linha da busca, em HTML; ver `baixar_acordao`.                   |

## Para continuar

- [Exemplo completo](../notebooks/trf4.html.md): código e resultados de verdade, passo a passo.
- [Referência do TRF4](../reference/trf4.html.md): todos os métodos e parâmetros.
- [Filtros](../filtros.html.md): os filtros que cada busca aceita.
- [O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.html.md): cuidados antes de analisar os dados.
