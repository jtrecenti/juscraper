# TJPI: Tribunal de Justiça do Piauí

O que o juscraper coleta do TJPI: jurisprudência (acórdãos), PDF de um acórdão e PDFs de acórdãos. Tudo direto no Python, sem abrir o site e copiar resultado por resultado. Comece criando o raspador:

```python
import juscraper as jus

tjpi = jus.scraper("tjpi")
```

## O que dá para coletar

Cada caixa do diagrama é um método, ou seja, um comando do raspador. Clique num método para ver todos os parâmetros dele na referência.

``

| Método                                                                                                                    | O que faz                                                                                               |
|---------------------------------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------|
| [`cjsg`](../reference/tjpi.html.md#juscraper.courts.tjpi.client.TJPIScraper.cjsg)                       | Busca acórdãos, decisões terminativas (monocráticas), súmulas e teses no TJPI, com as turmas recursais. |
| [`baixar_acordao`](../reference/tjpi.html.md#juscraper.courts.tjpi.client.TJPIScraper.baixar_acordao)   | Baixa o inteiro teor de uma decisão da busca, em HTML, da página pública dela no portal.                |
| [`baixar_acordaos`](../reference/tjpi.html.md#juscraper.courts.tjpi.client.TJPIScraper.baixar_acordaos) | Baixa o inteiro teor de cada linha da busca, em HTML; ver `baixar_acordao`.                             |

## O site que o juscraper consulta

Os métodos fazem, por você, a mesma consulta que uma pessoa faria nestas páginas. A diferença é que o resultado já chega organizado numa tabela, pronto para analisar.

### `cjsg`: Jurisprudência (acórdãos)

![Formulário de busca de jurisprudência do TJPI (portal de jurisprudência), que o método cjsg preenche por você](_static/prints/tjpi-cjsg.jpg)
```rst
Formulário de busca de jurisprudência do TJPI (portal de jurisprudência), que o método cjsg preenche por você. Captura de 2026-12-22. [Abrir o site](https://jurisprudencia.tjpi.jus.br/)
```

## Para continuar

- [Exemplo completo](../notebooks/tjpi.html.md): código e resultados de verdade, passo a passo.
- [Referência do TJPI](../reference/tjpi.html.md): todos os métodos e parâmetros.
- [Filtros](../filtros.html.md): os filtros que cada busca aceita.
- [O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.html.md): cuidados antes de analisar os dados.
