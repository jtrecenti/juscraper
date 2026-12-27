# TJSP: Tribunal de Justiça de São Paulo

O que o juscraper coleta do TJSP: processo de 1ª instância, processo de 2ª instância, jurisprudência (acórdãos), sentenças de 1ª instância, PDF de um acórdão, HTML de um acórdão do eproc, acórdão pelo nº do processo, PDFs de acórdãos, acórdãos pelos nºs dos processos, PDF de uma sentença, PDFs de sentenças e processos ligados (recursos, cumprimentos de sentença). Tudo direto no Python, sem abrir o site e copiar resultado por resultado. Comece criando o raspador:

```python
import juscraper as jus

tjsp = jus.scraper("tjsp")
```

## O que dá para coletar

Cada caixa do diagrama é um método, ou seja, um comando do raspador. Clique num método para ver todos os parâmetros dele na referência.

``

| Método                                                                                                                                              | O que faz                                                                                                |
|-----------------------------------------------------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------|
| [`cpopg`](../reference/tjsp.html.md#juscraper.courts.tjsp.client.TJSPScraper.cpopg)                                               | Baixa processos de primeiro grau pelo CNJ e devolve as tabelas extraídas.                                |
| [`cposg`](../reference/tjsp.html.md#juscraper.courts.tjsp.client.TJSPScraper.cposg)                                               | Consulta processos de segundo grau pelo número CNJ.                                                      |
| [`cjsg`](../reference/tjsp.html.md#juscraper.courts.tjsp.client.TJSPScraper.cjsg)                                                 | Busca acórdãos no eSAJ do TJSP (CJSG); monocráticas, só com `tipo_decisao`; as do eproc, só com `fonte`. |
| [`cjpg`](../reference/tjsp.html.md#juscraper.courts.tjsp.client.TJSPScraper.cjpg)                                                 | Pesquisa jurisprudência de primeiro grau do TJSP (CJPG).                                                 |
| [`baixar_acordao`](../reference/tjsp.html.md#juscraper.courts.tjsp.client.TJSPScraper.baixar_acordao)                             | Baixa o PDF do inteiro teor da decisão de uma linha do cjsg, acórdão ou monocrática.                     |
| [`baixar_acordao_eproc`](../reference/tjsp.html.md#juscraper.courts.tjsp.client.TJSPScraper.baixar_acordao_eproc)                 | Baixa o inteiro teor de uma decisão do eproc, em HTML, como o portal o serve.                            |
| [`baixar_acordao_por_processo`](../reference/tjsp.html.md#juscraper.courts.tjsp.client.TJSPScraper.baixar_acordao_por_processo)   | Baixa o PDF da decisão de uma linha do cjsg, acórdão ou monocrática, pela movimentação do processo.      |
| [`baixar_acordaos`](../reference/tjsp.html.md#juscraper.courts.tjsp.client.TJSPScraper.baixar_acordaos)                           | Baixa o inteiro teor de cada linha do cjsg, acórdão ou monocrática, do eSAJ ou do eproc.                 |
| [`baixar_acordaos_por_processo`](../reference/tjsp.html.md#juscraper.courts.tjsp.client.TJSPScraper.baixar_acordaos_por_processo) | Baixa o PDF da decisão de cada linha do cjsg; ver `baixar_acordao_por_processo`.                         |
| [`baixar_sentenca`](../reference/tjsp.html.md#juscraper.courts.tjsp.client.TJSPScraper.baixar_sentenca)                           | Baixa o PDF da sentença de uma linha do cjpg.                                                            |
| [`baixar_sentencas`](../reference/tjsp.html.md#juscraper.courts.tjsp.client.TJSPScraper.baixar_sentencas)                         | Baixa o PDF da sentença de cada linha do cjpg; ver `baixar_sentenca`.                                    |
| [`vinculos`](../reference/tjsp.html.md#juscraper.courts.tjsp.client.TJSPScraper.vinculos)                                         | Lista os processos ligados a cada número: recursos, cumprimentos de sentença, principal e apensos.       |

## O site que o juscraper consulta

Os métodos fazem, por você, a mesma consulta que uma pessoa faria nestas páginas. A diferença é que o resultado já chega organizado numa tabela, pronto para analisar.

### `cpopg`: Processo de 1ª instância

![Consulta de processos de 1º grau do TJSP (e-SAJ), que o método cpopg preenche por você com cada número de processo](_static/prints/tjsp-cpopg.jpg)
```rst
Consulta de processos de 1º grau do TJSP (e-SAJ), que o método cpopg preenche por você com cada número de processo. Captura de 2026-12-22. [Abrir o site](https://esaj.tjsp.jus.br/cpopg/open.do)
```

### `cposg`: Processo de 2ª instância

![Consulta de processos de 2º grau do TJSP (e-SAJ), que o método cposg preenche por você com cada número de processo](_static/prints/tjsp-cposg.jpg)
```rst
Consulta de processos de 2º grau do TJSP (e-SAJ), que o método cposg preenche por você com cada número de processo. Captura de 2026-12-22. [Abrir o site](https://esaj.tjsp.jus.br/cposg/open.do)
```

### `cjsg`: Jurisprudência (acórdãos)

![Resultado da busca de jurisprudência do TJSP (e-SAJ) por "dano moral": a lista de acórdãos que o método cjsg percorre e organiza numa tabela](_static/prints/tjsp-cjsg.jpg)
```rst
Resultado da busca de jurisprudência do TJSP (e-SAJ) por "dano moral": a lista de acórdãos que o método cjsg percorre e organiza numa tabela. Captura de 2026-12-22. [Abrir o site](https://esaj.tjsp.jus.br/cjsg/consultaCompleta.do)

Resultado da busca de jurisprudência do TJSP (e-SAJ) por “dano moral”: a lista de acórdãos que o método cjsg percorre e organiza numa tabela. Captura de 2026-12-22.
```

### `cjpg`: Sentenças de 1ª instância

![Resultado da consulta de julgados de 1º grau do TJSP (e-SAJ) por "dano moral": as sentenças que o método cjpg percorre e organiza numa tabela](_static/prints/tjsp-cjpg.jpg)
```rst
Resultado da consulta de julgados de 1º grau do TJSP (e-SAJ) por "dano moral": as sentenças que o método cjpg percorre e organiza numa tabela. Captura de 2026-12-22. [Abrir o site](https://esaj.tjsp.jus.br/cjpg/)

Resultado da consulta de julgados de 1º grau do TJSP (e-SAJ) por “dano moral”: as sentenças que o método cjpg percorre e organiza numa tabela. Captura de 2026-12-22.
```

### `baixar_acordao`: PDF de um acórdão

![Busca de jurisprudência do TJSP (e-SAJ): cada acórdão da lista tem um PDF, que o método baixar_acordao baixa por você](_static/prints/tjsp-cjsg.jpg)
```rst
Busca de jurisprudência do TJSP (e-SAJ): cada acórdão da lista tem um PDF, que o método baixar_acordao baixa por você. Captura de 2026-12-22. [Abrir o site](https://esaj.tjsp.jus.br/cjsg/consultaCompleta.do)
```

### `baixar_acordao_por_processo`: Acórdão pelo nº do processo

![Consulta de processos de 2º grau do TJSP (e-SAJ): a partir dela, o método baixar_acordao_por_processo encontra e baixa o PDF do acórdão](_static/prints/tjsp-cposg.jpg)
```rst
Consulta de processos de 2º grau do TJSP (e-SAJ): a partir dela, o método baixar_acordao_por_processo encontra e baixa o PDF do acórdão. Captura de 2026-12-22. [Abrir o site](https://esaj.tjsp.jus.br/cposg/open.do)
```

### `baixar_acordaos`: PDFs de acórdãos

![Busca de jurisprudência do TJSP (e-SAJ): cada acórdão da lista tem um PDF, que o método baixar_acordaos baixa por você](_static/prints/tjsp-cjsg.jpg)
```rst
Busca de jurisprudência do TJSP (e-SAJ): cada acórdão da lista tem um PDF, que o método baixar_acordaos baixa por você. Captura de 2026-12-22. [Abrir o site](https://esaj.tjsp.jus.br/cjsg/consultaCompleta.do)
```

### `baixar_acordaos_por_processo`: Acórdãos pelos nºs dos processos

![Consulta de processos de 2º grau do TJSP (e-SAJ), de onde o método baixar_acordaos_por_processo baixa os PDFs dos acórdãos de uma lista de processos](_static/prints/tjsp-cposg.jpg)
```rst
Consulta de processos de 2º grau do TJSP (e-SAJ), de onde o método baixar_acordaos_por_processo baixa os PDFs dos acórdãos de uma lista de processos. Captura de 2026-12-22. [Abrir o site](https://esaj.tjsp.jus.br/cposg/open.do)
```

### `baixar_sentenca`: PDF de uma sentença

![Consulta de julgados de 1º grau do TJSP (e-SAJ): cada sentença da lista tem um documento, que o método baixar_sentenca baixa por você](_static/prints/tjsp-cjpg.jpg)
```rst
Consulta de julgados de 1º grau do TJSP (e-SAJ): cada sentença da lista tem um documento, que o método baixar_sentenca baixa por você. Captura de 2026-12-22. [Abrir o site](https://esaj.tjsp.jus.br/cjpg/)
```

### `baixar_sentencas`: PDFs de sentenças

![Consulta de julgados de 1º grau do TJSP (e-SAJ): cada sentença da lista tem um documento, que o método baixar_sentencas baixa por você](_static/prints/tjsp-cjpg.jpg)
```rst
Consulta de julgados de 1º grau do TJSP (e-SAJ): cada sentença da lista tem um documento, que o método baixar_sentencas baixa por você. Captura de 2026-12-22. [Abrir o site](https://esaj.tjsp.jus.br/cjpg/)
```

## Para continuar

- [Exemplo completo](../notebooks/tjsp.html.md): código e resultados de verdade, passo a passo.
- [Referência do TJSP](../reference/tjsp.html.md): todos os métodos e parâmetros.
- [Filtros](../filtros.html.md): os filtros que cada busca aceita.
- [O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.html.md): cuidados antes de analisar os dados.
