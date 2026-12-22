# Datajud: DataJud, a base nacional de dados processuais do CNJ

O que o juscraper coleta do Datajud: quantos processos e processos. Tudo direto no Python, sem abrir o site e copiar resultado por resultado. Comece criando o raspador:

```python
import juscraper as jus

datajud = jus.scraper("datajud")
```

## O que dá para coletar

Cada caixa do diagrama é um método, ou seja, um comando do raspador. Clique num método para ver todos os parâmetros dele na referência.

``

| Método                                                                                                                                 | O que faz                                                    |
|----------------------------------------------------------------------------------------------------------------------------------------|--------------------------------------------------------------|
| [`contar_processos`](../reference/datajud.html.md#juscraper.aggregators.datajud.client.DatajudScraper.contar_processos) | Conta processos no DataJud, por tribunal, sem baixar nenhum. |
| [`listar_processos`](../reference/datajud.html.md#juscraper.aggregators.datajud.client.DatajudScraper.listar_processos) | Lista processos do DataJud via API pública do CNJ.           |

## O site que o juscraper consulta

Os métodos fazem, por você, a mesma consulta que uma pessoa faria nestas páginas. A diferença é que o resultado já chega organizado numa tabela, pronto para analisar.

### `contar_processos`: Quantos processos

![Página da API Pública do DataJud, do CNJ: o método contar_processos pergunta à API quantos processos atendem aos filtros](_static/prints/datajud-listar_processos.jpg)
```rst
Página da API Pública do DataJud, do CNJ: o método contar_processos pergunta à API quantos processos atendem aos filtros. Captura de 2026-12-22. [Abrir o site](https://datajud-wiki.cnj.jus.br/api-publica/)
```

### `listar_processos`: Processos

![Página da API Pública do DataJud, do CNJ: o método listar_processos consulta essa API por você, com a chave pública](_static/prints/datajud-listar_processos.jpg)
```rst
Página da API Pública do DataJud, do CNJ: o método listar_processos consulta essa API por você, com a chave pública. Captura de 2026-12-22. [Abrir o site](https://datajud-wiki.cnj.jus.br/api-publica/)
```

## Para continuar

- [Exemplo completo](../notebooks/datajud.html.md): código e resultados de verdade, passo a passo.
- [Referência do Datajud](../reference/datajud.html.md): todos os métodos e parâmetros.
- [Filtros](../filtros.html.md): os filtros que cada busca aceita.
- [O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.html.md): cuidados antes de analisar os dados.
