# TJPE: Tribunal de Justiça de Pernambuco

O que o juscraper coleta do TJPE: processo de 1ª instância, jurisprudência (acórdãos) e processos ligados (recursos, cumprimentos de sentença). Tudo direto no Python, sem abrir o site e copiar resultado por resultado. Comece criando o raspador:

```python
import juscraper as jus

tjpe = jus.scraper("tjpe")
```

## O que dá para coletar

Cada caixa do diagrama é um método, ou seja, um comando do raspador. Clique num método para ver todos os parâmetros dele na referência.

``

| Método                                                                                                      | O que faz                                                                                    |
|-------------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------|
| [`cpopg`](../reference/tjpe.html.md#juscraper.courts.tjpe.client.TJPEScraper.cpopg)       | Consulta processos de 1º grau na consulta pública do PJe do TJPE.                            |
| [`cjsg`](../reference/tjpe.html.md#juscraper.courts.tjpe.client.TJPEScraper.cjsg)         | Busca jurisprudência no +Jurisprudência do TJPE.                                             |
| [`vinculos`](../reference/tjpe.html.md#juscraper.courts.tjpe.client.TJPEScraper.vinculos) | Lista os processos ligados a cada número pelo campo “Processo referência” do PJe de 1º grau. |

## O site que o juscraper consulta

Os métodos fazem, por você, a mesma consulta que uma pessoa faria nestas páginas. A diferença é que o resultado já chega organizado numa tabela, pronto para analisar.

### `cpopg`: Processo de 1ª instância

![Consulta pública do PJe de 1º grau do TJPE, que o método cpopg preenche por você com cada número de processo](_static/prints/tjpe-cpopg.jpg)
```rst
Consulta pública do PJe de 1º grau do TJPE, que o método cpopg preenche por você com cada número de processo. Captura de 2026-12-22. [Abrir o site](https://pje.cloud.tjpe.jus.br/1g/ConsultaPublica/listView.seam)
```

### `cjsg`: Jurisprudência (acórdãos)

![Formulário de busca de jurisprudência do TJPE (+Jurisprudência), que o método cjsg preenche por você](_static/prints/tjpe-cjsg.jpg)
```rst
Formulário de busca de jurisprudência do TJPE (+Jurisprudência), que o método cjsg preenche por você. Captura de 2026-12-22. [Abrir o site](https://consultajurisprudencia.app.tjpe.jus.br/)
```

## Para continuar

- [Exemplo completo](../notebooks/tjpe.html.md): código e resultados de verdade, passo a passo.
- [Referência do TJPE](../reference/tjpe.html.md): todos os métodos e parâmetros.
- [Filtros](../filtros.html.md): os filtros que cada busca aceita.
- [O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.html.md): cuidados antes de analisar os dados.
