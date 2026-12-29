# TJSC: Tribunal de Justiça de Santa Catarina

O que o juscraper coleta do TJSC: jurisprudência (acórdãos), PDF de um acórdão, PDFs de acórdãos e diário da Justiça eletrônico. Tudo direto no Python, sem abrir o site e copiar resultado por resultado. Comece criando o raspador:

```python
import juscraper as jus

tjsc = jus.scraper("tjsc")
```

## O que dá para coletar

Cada caixa do diagrama é um método, ou seja, um comando do raspador. Clique num método para ver todos os parâmetros dele na referência.

``

| Método                                                                                                                    | O que faz                                                                                            |
|---------------------------------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------|
| [`cjsg`](../reference/tjsc.html.md#juscraper.courts.tjsc.client.TJSCScraper.cjsg)                       | Busca acórdãos no TJSC, pela ementa; as monocráticas e as sentenças com o termo, só com `buscar_em`. |
| [`baixar_acordao`](../reference/tjsc.html.md#juscraper.courts.tjsc.client.TJSCScraper.baixar_acordao)   | Baixa o inteiro teor de um documento da busca, em HTML, como o portal o serve.                       |
| [`baixar_acordaos`](../reference/tjsc.html.md#juscraper.courts.tjsc.client.TJSCScraper.baixar_acordaos) | Baixa o inteiro teor de cada linha da busca, em HTML; ver `baixar_acordao`.                          |
| [`listar_diario`](../reference/tjsc.html.md#juscraper.courts.tjsc.client.TJSCScraper.listar_diario)     | Busca no Diário da Justiça eletrônico do TJSC, desde 03/07/2006, com o texto de cada página.         |

## O site que o juscraper consulta

Os métodos fazem, por você, a mesma consulta que uma pessoa faria nestas páginas. A diferença é que o resultado já chega organizado numa tabela, pronto para analisar.

### `cjsg`: Jurisprudência (acórdãos)

![Formulário de busca de jurisprudência do TJSC (eproc), que o método cjsg preenche por você](_static/prints/tjsc-cjsg.jpg)
```rst
Formulário de busca de jurisprudência do TJSC (eproc), que o método cjsg preenche por você. Captura de 2026-12-22. [Abrir o site](https://eprocwebcon.tjsc.jus.br/consulta1g/externo_controlador.php?acao=jurisprudencia@jurisprudencia/pesquisar)
```

## Para continuar

- [Exemplo completo](../notebooks/tjsc.html.md): código e resultados de verdade, passo a passo.
- [Referência do TJSC](../reference/tjsc.html.md): todos os métodos e parâmetros.
- [Filtros](../filtros.html.md): os filtros que cada busca aceita.
- [O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.html.md): cuidados antes de analisar os dados.
