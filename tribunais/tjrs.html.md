# TJRS: Tribunal de Justiça do Rio Grande do Sul

O que o juscraper coleta do TJRS: jurisprudência (acórdãos). Tudo direto no Python, sem abrir o site e copiar resultado por resultado. Comece criando o raspador:

```python
import juscraper as jus

tjrs = jus.scraper("tjrs")
```

## O que dá para coletar

Cada caixa do diagrama é um método, ou seja, um comando do raspador. Clique num método para ver todos os parâmetros dele na referência.

``

| Método                                                                                              | O que faz                                                                                              |
|-----------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------|
| [`cjsg`](../reference/tjrs.html.md#juscraper.courts.tjrs.client.TJRSScraper.cjsg) | Busca acórdãos e decisões monocráticas no TJRS, com as turmas recursais e o antigo Tribunal de Alçada. |

## O site que o juscraper consulta

Os métodos fazem, por você, a mesma consulta que uma pessoa faria nestas páginas. A diferença é que o resultado já chega organizado numa tabela, pronto para analisar.

### `cjsg`: Jurisprudência (acórdãos)

![Formulário de busca de jurisprudência do TJRS (busca de jurisprudência), que o método cjsg preenche por você](_static/prints/tjrs-cjsg.jpg)
```rst
Formulário de busca de jurisprudência do TJRS (busca de jurisprudência), que o método cjsg preenche por você. Captura de 2026-12-22. [Abrir o site](https://www.tjrs.jus.br/buscas/jurisprudencia/?aba=jurisprudencia)
```

## Para continuar

- [Exemplo completo](../notebooks/tjrs.html.md): código e resultados de verdade, passo a passo.
- [Referência do TJRS](../reference/tjrs.html.md): todos os métodos e parâmetros.
- [Filtros](../filtros.html.md): os filtros que cada busca aceita.
- [O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.html.md): cuidados antes de analisar os dados.
