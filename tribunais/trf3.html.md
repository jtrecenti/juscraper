# TRF3: Tribunal Regional Federal da 3ª Região

O que o juscraper coleta do TRF3: processo de 1ª instância, processo de 2ª instância, jurisprudência (acórdãos), PDF de um acórdão, PDFs de acórdãos e processos ligados (recursos, cumprimentos de sentença). Tudo direto no Python, sem abrir o site e copiar resultado por resultado. Comece criando o raspador:

```python
import juscraper as jus

trf3 = jus.scraper("trf3")
```

## O que dá para coletar

Cada caixa do diagrama é um método, ou seja, um comando do raspador. Clique num método para ver todos os parâmetros dele na referência.

``

| Método                                                                                                                    | O que faz                                                                                           |
|---------------------------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------|
| [`cpopg`](../reference/trf3.html.md#juscraper.courts.trf3.client.TRF3Scraper.cpopg)                     | Consulta processos de 1º grau na consulta pública do PJe.                                           |
| [`cposg`](../reference/trf3.html.md#juscraper.courts.trf3.client.TRF3Scraper.cposg)                     | Consulta processos de 2º grau na consulta pública do PJe.                                           |
| [`cjsg`](../reference/trf3.html.md#juscraper.courts.trf3.client.TRF3Scraper.cjsg)                       | Pesquisa jurisprudência do TRF3 e das Turmas Recursais dos JEFs (`web.trf3.jus.br/jurisprudencia`). |
| [`baixar_acordao`](../reference/trf3.html.md#juscraper.courts.trf3.client.TRF3Scraper.baixar_acordao)   | Baixa o inteiro teor de um acórdão, pelo processo e pela data de publicação.                        |
| [`baixar_acordaos`](../reference/trf3.html.md#juscraper.courts.trf3.client.TRF3Scraper.baixar_acordaos) | Baixa o inteiro teor de cada acórdão da busca, em HTML ou PDF; ver `baixar_acordao`.                |
| [`vinculos`](../reference/trf3.html.md#juscraper.courts.trf3.client.TRF3Scraper.vinculos)               | Lista os processos ligados a cada número: o recurso com o mesmo número e o processo principal.      |

## O site que o juscraper consulta

Os métodos fazem, por você, a mesma consulta que uma pessoa faria nestas páginas. A diferença é que o resultado já chega organizado numa tabela, pronto para analisar.

### `cpopg`: Processo de 1ª instância

![Consulta pública do PJe de 1º grau do TRF3, que o método cpopg preenche por você com cada número de processo](_static/prints/trf3-cpopg.jpg)
```rst
Consulta pública do PJe de 1º grau do TRF3, que o método cpopg preenche por você com cada número de processo. Captura de 2026-12-22. [Abrir o site](https://pje1g.trf3.jus.br/pje/ConsultaPublica/listView.seam)
```

### `cposg`: Processo de 2ª instância

![Consulta pública do PJe de 2º grau do TRF3, que o método cposg preenche por você com cada número de processo](_static/prints/trf3-cposg.jpg)
```rst
Consulta pública do PJe de 2º grau do TRF3, que o método cposg preenche por você com cada número de processo. Captura de 2026-12-22. [Abrir o site](https://pje2g.trf3.jus.br/pje/ConsultaPublica/listView.seam)
```

### `cjsg`: Jurisprudência (acórdãos)

![Formulário de busca de jurisprudência do TRF3 (pesquisa de jurisprudência), que o método cjsg preenche por você](_static/prints/trf3-cjsg.jpg)
```rst
Formulário de busca de jurisprudência do TRF3 (pesquisa de jurisprudência), que o método cjsg preenche por você. Captura de 2026-12-22. [Abrir o site](https://web.trf3.jus.br/jurisprudencia/)
```

## Para continuar

- [Exemplo completo](../notebooks/trf3.html.md): código e resultados de verdade, passo a passo.
- [Referência do TRF3](../reference/trf3.html.md): todos os métodos e parâmetros.
- [Filtros](../filtros.html.md): os filtros que cada busca aceita.
- [O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.html.md): cuidados antes de analisar os dados.
