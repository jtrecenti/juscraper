# TRF5: Tribunal Regional Federal da 5ª Região

O que o juscraper coleta do TRF5: processo de 1ª instância e processos ligados (recursos, cumprimentos de sentença). Tudo direto no Python, sem abrir o site e copiar resultado por resultado. Comece criando o raspador:

```python
import juscraper as jus

trf5 = jus.scraper("trf5")
```

## O que dá para coletar

Cada caixa do diagrama é um método, ou seja, um comando do raspador. Clique num método para ver todos os parâmetros dele na referência.

``

| Método                                                                                                      | O que faz                                                                                            |
|-------------------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------|
| [`cpopg`](../reference/trf5.html.md#juscraper.courts.trf5.client.TRF5Scraper.cpopg)       | Consulta processos de 1º grau na consulta pública do PJe.                                            |
| [`vinculos`](../reference/trf5.html.md#juscraper.courts.trf5.client.TRF5Scraper.vinculos) | Lista os processos ligados a cada número pelo campo “Processo referência” do PJe, nos dois sentidos. |

## O site que o juscraper consulta

Os métodos fazem, por você, a mesma consulta que uma pessoa faria nestas páginas. A diferença é que o resultado já chega organizado numa tabela, pronto para analisar.

### `cpopg`: Processo de 1ª instância

![Consulta pública do PJe de 1º grau do TRF5, que o método cpopg preenche por você com cada número de processo](_static/prints/trf5-cpopg.jpg)
```rst
Consulta pública do PJe de 1º grau do TRF5, que o método cpopg preenche por você com cada número de processo. Captura de 2026-12-22. [Abrir o site](https://pje1g.trf5.jus.br/pjeconsulta/ConsultaPublica/listView.seam)
```

## Para continuar

- [Exemplo completo](../notebooks/trf5.html.md): código e resultados de verdade, passo a passo.
- [Referência do TRF5](../reference/trf5.html.md): todos os métodos e parâmetros.
- [Filtros](../filtros.html.md): os filtros que cada busca aceita.
- [O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.html.md): cuidados antes de analisar os dados.
