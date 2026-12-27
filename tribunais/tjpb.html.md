# TJPB: Tribunal de Justiça da Paraíba

O que o juscraper coleta do TJPB: jurisprudência (acórdãos), PDF de um acórdão e PDFs de acórdãos. Tudo direto no Python, sem abrir o site e copiar resultado por resultado. Comece criando o raspador:

```python
import juscraper as jus

tjpb = jus.scraper("tjpb")
```

## O que dá para coletar

Cada caixa do diagrama é um método, ou seja, um comando do raspador. Clique num método para ver todos os parâmetros dele na referência.

``

| Método                                                                                                                    | O que faz                                                                                                |
|---------------------------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------|
| [`cjsg`](../reference/tjpb.html.md#juscraper.courts.tjpb.client.TJPBScraper.cjsg)                       | Busca acórdãos no TJPB; monocráticas, só com `decisoes=True` ou, junto dos acórdãos, `decisoes="todas"`. |
| [`baixar_acordao`](../reference/tjpb.html.md#juscraper.courts.tjpb.client.TJPBScraper.baixar_acordao)   | Baixa o inteiro teor de uma decisão da busca, acórdão ou monocrática, em HTML.                           |
| [`baixar_acordaos`](../reference/tjpb.html.md#juscraper.courts.tjpb.client.TJPBScraper.baixar_acordaos) | Baixa o inteiro teor de cada linha da busca, em HTML; ver `baixar_acordao`.                              |

## O site que o juscraper consulta

Os métodos fazem, por você, a mesma consulta que uma pessoa faria nestas páginas. A diferença é que o resultado já chega organizado numa tabela, pronto para analisar.

### `cjsg`: Jurisprudência (acórdãos)

![Formulário de busca de jurisprudência do TJPB (jurisprudência do PJe), que o método cjsg preenche por você](_static/prints/tjpb-cjsg.jpg)
```rst
Formulário de busca de jurisprudência do TJPB (jurisprudência do PJe), que o método cjsg preenche por você. Captura de 2026-12-22. [Abrir o site](https://pje-jurisprudencia.tjpb.jus.br/)
```

## Para continuar

- [Exemplo completo](../notebooks/tjpb.html.md): código e resultados de verdade, passo a passo.
- [Referência do TJPB](../reference/tjpb.html.md): todos os métodos e parâmetros.
- [Filtros](../filtros.html.md): os filtros que cada busca aceita.
- [O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.html.md): cuidados antes de analisar os dados.
