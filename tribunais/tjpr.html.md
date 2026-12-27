# TJPR: Tribunal de Justiça do Paraná

O que o juscraper coleta do TJPR: jurisprudência (acórdãos), PDF de um acórdão e PDFs de acórdãos. Tudo direto no Python, sem abrir o site e copiar resultado por resultado. Comece criando o raspador:

```python
import juscraper as jus

tjpr = jus.scraper("tjpr")
```

## O que dá para coletar

Cada caixa do diagrama é um método, ou seja, um comando do raspador. Clique num método para ver todos os parâmetros dele na referência.

``

| Método                                                                                                                    | O que faz                                                                                        |
|---------------------------------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------|
| [`cjsg`](../reference/tjpr.html.md#juscraper.courts.tjpr.client.TJPRScraper.cjsg)                       | Busca acórdãos e monocráticas no TJPR; com termo, as monocráticas sem ementa só com `buscar_em`. |
| [`baixar_acordao`](../reference/tjpr.html.md#juscraper.courts.tjpr.client.TJPRScraper.baixar_acordao)   | Baixa o arquivo de uma decisão da busca, acórdão ou monocrática, como o portal o serve.          |
| [`baixar_acordaos`](../reference/tjpr.html.md#juscraper.courts.tjpr.client.TJPRScraper.baixar_acordaos) | Baixa o arquivo de cada linha do cjsg, acórdão ou monocrática; ver `baixar_acordao`.             |

## O site que o juscraper consulta

Os métodos fazem, por você, a mesma consulta que uma pessoa faria nestas páginas. A diferença é que o resultado já chega organizado numa tabela, pronto para analisar.

### `cjsg`: Jurisprudência (acórdãos)

![Formulário de busca de jurisprudência do TJPR (portal de jurisprudência), que o método cjsg preenche por você](_static/prints/tjpr-cjsg.jpg)
```rst
Formulário de busca de jurisprudência do TJPR (portal de jurisprudência), que o método cjsg preenche por você. Captura de 2026-12-22. [Abrir o site](https://portal.tjpr.jus.br/jurisprudencia/)
```

## Para continuar

- [Exemplo completo](../notebooks/tjpr.html.md): código e resultados de verdade, passo a passo.
- [Referência do TJPR](../reference/tjpr.html.md): todos os métodos e parâmetros.
- [Filtros](../filtros.html.md): os filtros que cada busca aceita.
- [O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.html.md): cuidados antes de analisar os dados.
