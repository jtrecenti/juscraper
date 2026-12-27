# TJRR: Tribunal de Justiça de Roraima

O que o juscraper coleta do TJRR: jurisprudência (acórdãos). Tudo direto no Python, sem abrir o site e copiar resultado por resultado. Comece criando o raspador:

```python
import juscraper as jus

tjrr = jus.scraper("tjrr")
```

## O que dá para coletar

Cada caixa do diagrama é um método, ou seja, um comando do raspador. Clique num método para ver todos os parâmetros dele na referência.

``

| Método                                                                                              | O que faz                                                                      |
|-----------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------|
| [`cjsg`](../reference/tjrr.html.md#juscraper.courts.tjrr.client.TJRRScraper.cjsg) | Busca acórdãos e decisões monocráticas do 2º grau e da Turma Recursal no TJRR. |

## O site que o juscraper consulta

Os métodos fazem, por você, a mesma consulta que uma pessoa faria nestas páginas. A diferença é que o resultado já chega organizado numa tabela, pronto para analisar.

### `cjsg`: Jurisprudência (acórdãos)

![Formulário de busca de jurisprudência do TJRR (portal de jurisprudência), que o método cjsg preenche por você](_static/prints/tjrr-cjsg.jpg)
```rst
Formulário de busca de jurisprudência do TJRR (portal de jurisprudência), que o método cjsg preenche por você. Captura de 2026-12-22. [Abrir o site](https://jurisprudencia.tjrr.jus.br/)
```

## Para continuar

- [Exemplo completo](../notebooks/tjrr.html.md): código e resultados de verdade, passo a passo.
- [Referência do TJRR](../reference/tjrr.html.md): todos os métodos e parâmetros.
- [Filtros](../filtros.html.md): os filtros que cada busca aceita.
- [O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.html.md): cuidados antes de analisar os dados.
