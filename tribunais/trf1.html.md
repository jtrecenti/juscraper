# TRF1: Tribunal Regional Federal da 1ª Região

O que o juscraper coleta do TRF1: processo de 1ª instância, processo de 2ª instância e processos ligados (recursos, cumprimentos de sentença). Tudo direto no Python, sem abrir o site e copiar resultado por resultado. Comece criando o raspador:

```python
import juscraper as jus

trf1 = jus.scraper("trf1")
```

## O que dá para coletar

Cada caixa do diagrama é um método, ou seja, um comando do raspador. Clique num método para ver todos os parâmetros dele na referência.

``

| Método                                                                                                      | O que faz                                                                                      |
|-------------------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------|
| [`cpopg`](../reference/trf1.html.md#juscraper.courts.trf1.client.TRF1Scraper.cpopg)       | Consulta processos de 1º grau na consulta pública do PJe.                                      |
| [`cposg`](../reference/trf1.html.md#juscraper.courts.trf1.client.TRF1Scraper.cposg)       | Consulta processos de 2º grau na consulta pública do PJe.                                      |
| [`vinculos`](../reference/trf1.html.md#juscraper.courts.trf1.client.TRF1Scraper.vinculos) | Lista os processos ligados a cada número: o recurso com o mesmo número e o processo principal. |

## O site que o juscraper consulta

Os métodos fazem, por você, a mesma consulta que uma pessoa faria nestas páginas. A diferença é que o resultado já chega organizado numa tabela, pronto para analisar.

### `cpopg`: Processo de 1ª instância

![Consulta pública do PJe de 1º grau do TRF1, que o método cpopg preenche por você com cada número de processo](_static/prints/trf1-cpopg.jpg)
```rst
Consulta pública do PJe de 1º grau do TRF1, que o método cpopg preenche por você com cada número de processo. Captura de 2026-12-22. [Abrir o site](https://pje1g-consultapublica.trf1.jus.br/consultapublica/ConsultaPublica/)
```

### `cposg`: Processo de 2ª instância

![Consulta pública do PJe de 2º grau do TRF1, que o método cposg preenche por você com cada número de processo](_static/prints/trf1-cposg.jpg)
```rst
Consulta pública do PJe de 2º grau do TRF1, que o método cposg preenche por você com cada número de processo. Captura de 2026-12-22. [Abrir o site](https://pje2g-consultapublica.trf1.jus.br/consultapublica/ConsultaPublica/)
```

## Para continuar

- [Exemplo completo](../notebooks/trf1.html.md): código e resultados de verdade, passo a passo.
- [Referência do TRF1](../reference/trf1.html.md): todos os métodos e parâmetros.
- [Filtros](../filtros.html.md): os filtros que cada busca aceita.
- [O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.html.md): cuidados antes de analisar os dados.
