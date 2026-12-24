# TJGO: Tribunal de Justiça de Goiás

O que o juscraper coleta do TJGO: jurisprudência (acórdãos). Tudo direto no Python, sem abrir o site e copiar resultado por resultado. Comece criando o raspador:

```python
import juscraper as jus

tjgo = jus.scraper("tjgo")
```

## O que dá para coletar

Cada caixa do diagrama é um método, ou seja, um comando do raspador. Clique num método para ver todos os parâmetros dele na referência.

``

| Método                                                                                              | O que faz                               |
|-----------------------------------------------------------------------------------------------------|-----------------------------------------|
| [`cjsg`](../reference/tjgo.html.md#juscraper.courts.tjgo.client.TJGOScraper.cjsg) | Busca jurisprudência no TJGO (Projudi). |

## Para continuar

- [Exemplo completo](../notebooks/tjgo.html.md): código e resultados de verdade, passo a passo.
- [Referência do TJGO](../reference/tjgo.html.md): todos os métodos e parâmetros.
- [Filtros](../filtros.html.md): os filtros que cada busca aceita.
- [O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.html.md): cuidados antes de analisar os dados.
