# ComunicaCNJ: Comunica, as comunicações processuais publicadas pelos tribunais (CNJ)

O que o juscraper coleta do ComunicaCNJ: comunicações processuais. Tudo direto no Python, sem abrir o site e copiar resultado por resultado. Comece criando o raspador:

```python
import juscraper as jus

comunica_cnj = jus.scraper("comunica_cnj")
```

## O que dá para coletar

Cada caixa do diagrama é um método, ou seja, um comando do raspador. Clique num método para ver todos os parâmetros dele na referência.

``

| Método                                                                                                                                                | O que faz                                                          |
|-------------------------------------------------------------------------------------------------------------------------------------------------------|--------------------------------------------------------------------|
| [`listar_comunicacoes`](../reference/comunica_cnj.html.md#juscraper.aggregators.comunica_cnj.client.ComunicaCNJScraper.listar_comunicacoes) | Lista comunicações processuais publicadas pelos tribunais via PJe. |

## O site que o juscraper consulta

Os métodos fazem, por você, a mesma consulta que uma pessoa faria nestas páginas. A diferença é que o resultado já chega organizado numa tabela, pronto para analisar.

### `listar_comunicacoes`: Comunicações processuais

![Consulta de comunicações processuais do CNJ (Comunica PJe), que o método listar_comunicacoes faz por você](_static/prints/comunica_cnj-listar_comunicacoes.jpg)
```rst
Consulta de comunicações processuais do CNJ (Comunica PJe), que o método listar_comunicacoes faz por você. Captura de 2026-12-22. [Abrir o site](https://comunica.pje.jus.br/)
```

## Para continuar

- [Exemplo completo](../notebooks/comunica_cnj.html.md): código e resultados de verdade, passo a passo.
- [Referência do ComunicaCNJ](../reference/comunica_cnj.html.md): todos os métodos e parâmetros.
- [Filtros](../filtros.html.md): os filtros que cada busca aceita.
- [O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.html.md): cuidados antes de analisar os dados.
