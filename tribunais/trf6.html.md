# TRF6: Tribunal Regional Federal da 6ª Região

O que o juscraper coleta do TRF6: processo de 1ª instância e processos ligados (recursos, cumprimentos de sentença). Tudo direto no Python, sem abrir o site e copiar resultado por resultado. Comece criando o raspador:

```python
import juscraper as jus

trf6 = jus.scraper("trf6")
```

## O que dá para coletar

Cada caixa do diagrama é um método, ou seja, um comando do raspador. Clique num método para ver todos os parâmetros dele na referência.

``

| Método                                                                                                      | O que faz                                                                        |
|-------------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------|
| [`cpopg`](../reference/trf6.html.md#juscraper.courts.trf6.client.TRF6Scraper.cpopg)       | Consulta processos de 1º grau no eproc do TRF6.                                  |
| [`vinculos`](../reference/trf6.html.md#juscraper.courts.trf6.client.TRF6Scraper.vinculos) | Lista os processos relacionados a cada número, como a página de 1º grau os traz. |

## O site que o juscraper consulta

Os métodos fazem, por você, a mesma consulta que uma pessoa faria nestas páginas. A diferença é que o resultado já chega organizado numa tabela, pronto para analisar.

### `cpopg`: Processo de 1ª instância

![Consulta processual pública do eproc de 1º grau do TRF6, que o método cpopg preenche por você com cada número de processo](_static/prints/trf6-cpopg.jpg)
```rst
Consulta processual pública do eproc de 1º grau do TRF6, que o método cpopg preenche por você com cada número de processo. Captura de 2026-12-22. [Abrir o site](https://eproc1g.trf6.jus.br/eproc/externo_controlador.php?acao=processo_consulta_publica)
```

## Para continuar

- [Exemplo completo](../notebooks/trf6.html.md): código e resultados de verdade, passo a passo.
- [Referência do TRF6](../reference/trf6.html.md): todos os métodos e parâmetros.
- [Filtros](../filtros.html.md): os filtros que cada busca aceita.
- [O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.html.md): cuidados antes de analisar os dados.
