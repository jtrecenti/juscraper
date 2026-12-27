# TJRN: Tribunal de Justiça do Rio Grande do Norte

O que o juscraper coleta do TJRN: jurisprudência (acórdãos). Tudo direto no Python, sem abrir o site e copiar resultado por resultado. Comece criando o raspador:

```python
import juscraper as jus

tjrn = jus.scraper("tjrn")
```

## O que dá para coletar

Cada caixa do diagrama é um método, ou seja, um comando do raspador. Clique num método para ver todos os parâmetros dele na referência.

``

| Método                                                                                              | O que faz                                                                                            |
|-----------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------|
| [`cjsg`](../reference/tjrn.html.md#juscraper.courts.tjrn.client.TJRNScraper.cjsg) | Busca acórdãos no TJRN, pela ementa; as monocráticas e as sentenças com o termo, só com `buscar_em`. |

## O site que o juscraper consulta

Os métodos fazem, por você, a mesma consulta que uma pessoa faria nestas páginas. A diferença é que o resultado já chega organizado numa tabela, pronto para analisar.

### `cjsg`: Jurisprudência (acórdãos)

![Formulário de busca de jurisprudência do TJRN (portal de jurisprudência), que o método cjsg preenche por você](_static/prints/tjrn-cjsg.jpg)
```rst
Formulário de busca de jurisprudência do TJRN (portal de jurisprudência), que o método cjsg preenche por você. Captura de 2026-12-22. [Abrir o site](https://jurisprudencia.tjrn.jus.br/)
```

## Para continuar

- [Exemplo completo](../notebooks/tjrn.html.md): código e resultados de verdade, passo a passo.
- [Referência do TJRN](../reference/tjrn.html.md): todos os métodos e parâmetros.
- [Filtros](../filtros.html.md): os filtros que cada busca aceita.
- [O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.html.md): cuidados antes de analisar os dados.
