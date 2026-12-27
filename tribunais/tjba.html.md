# TJBA: Tribunal de Justiça da Bahia

O que o juscraper coleta do TJBA: jurisprudência (acórdãos), PDF de um acórdão e PDFs de acórdãos. Tudo direto no Python, sem abrir o site e copiar resultado por resultado. Comece criando o raspador:

```python
import juscraper as jus

tjba = jus.scraper("tjba")
```

## O que dá para coletar

Cada caixa do diagrama é um método, ou seja, um comando do raspador. Clique num método para ver todos os parâmetros dele na referência.

``

| Método                                                                                                                    | O que faz                                                                                         |
|---------------------------------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------|
| [`cjsg`](../reference/tjba.html.md#juscraper.courts.tjba.client.TJBAScraper.cjsg)                       | Busca acórdãos no TJBA; as monocráticas do PJe, com termo de busca, só com `tipo_acordaos=False`. |
| [`baixar_acordao`](../reference/tjba.html.md#juscraper.courts.tjba.client.TJBAScraper.baixar_acordao)   | Baixa o inteiro teor de uma decisão da busca, no formato em que o portal o serve.                 |
| [`baixar_acordaos`](../reference/tjba.html.md#juscraper.courts.tjba.client.TJBAScraper.baixar_acordaos) | Baixa o inteiro teor de cada linha da busca; ver `baixar_acordao`.                                |

## O site que o juscraper consulta

Os métodos fazem, por você, a mesma consulta que uma pessoa faria nestas páginas. A diferença é que o resultado já chega organizado numa tabela, pronto para analisar.

### `cjsg`: Jurisprudência (acórdãos)

![Formulário de busca de jurisprudência do TJBA (portal de jurisprudência), que o método cjsg preenche por você](_static/prints/tjba-cjsg.jpg)
```rst
Formulário de busca de jurisprudência do TJBA (portal de jurisprudência), que o método cjsg preenche por você. Captura de 2026-12-22. [Abrir o site](https://jurisprudencia.tjba.jus.br/)
```

## Para continuar

- [Exemplo completo](../notebooks/tjba.html.md): código e resultados de verdade, passo a passo.
- [Referência do TJBA](../reference/tjba.html.md): todos os métodos e parâmetros.
- [Filtros](../filtros.html.md): os filtros que cada busca aceita.
- [O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.html.md): cuidados antes de analisar os dados.
