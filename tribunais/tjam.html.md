# TJAM: Tribunal de Justiça do Amazonas

O que o juscraper coleta do TJAM: processo de 1ª instância, processo de 2ª instância, jurisprudência (acórdãos), acórdão pelo nº do processo, acórdãos pelos nºs dos processos e processos ligados (recursos, cumprimentos de sentença). Tudo direto no Python, sem abrir o site e copiar resultado por resultado. Comece criando o raspador:

```python
import juscraper as jus

tjam = jus.scraper("tjam")
```

## O que dá para coletar

Cada caixa do diagrama é um método, ou seja, um comando do raspador. Clique num método para ver todos os parâmetros dele na referência.

``

| Método                                                                                                                                              | O que faz                                                                                           |
|-----------------------------------------------------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------|
| [`cpopg`](../reference/tjam.html.md#juscraper.courts.tjam.client.TJAMScraper.cpopg)                                               | Baixa processos de primeiro grau pelo CNJ e devolve as tabelas extraídas.                           |
| [`cposg`](../reference/tjam.html.md#juscraper.courts.tjam.client.TJAMScraper.cposg)                                               | Consulta processos de segundo grau pelo número CNJ.                                                 |
| [`cjsg`](../reference/tjam.html.md#juscraper.courts.tjam.client.TJAMScraper.cjsg)                                                 | Busca acórdãos do 2º grau e das turmas recursais (CJSG); monocráticas, só com `tipo_decisao`.       |
| [`baixar_acordao_por_processo`](../reference/tjam.html.md#juscraper.courts.tjam.client.TJAMScraper.baixar_acordao_por_processo)   | Baixa o PDF da decisão de uma linha do cjsg, acórdão ou monocrática, pela movimentação do processo. |
| [`baixar_acordaos_por_processo`](../reference/tjam.html.md#juscraper.courts.tjam.client.TJAMScraper.baixar_acordaos_por_processo) | Baixa o PDF da decisão de cada linha do cjsg; ver `baixar_acordao_por_processo`.                    |
| [`vinculos`](../reference/tjam.html.md#juscraper.courts.tjam.client.TJAMScraper.vinculos)                                         | Lista os processos ligados a cada número: recursos, cumprimentos de sentença, principal e apensos.  |

## O site que o juscraper consulta

Os métodos fazem, por você, a mesma consulta que uma pessoa faria nestas páginas. A diferença é que o resultado já chega organizado numa tabela, pronto para analisar.

### `cpopg`: Processo de 1ª instância

![Consulta de processos de 1º grau do TJAM (e-SAJ), que o método cpopg preenche por você com cada número de processo](_static/prints/tjam-cpopg.jpg)
```rst
Consulta de processos de 1º grau do TJAM (e-SAJ), que o método cpopg preenche por você com cada número de processo. Captura de 2026-12-22. [Abrir o site](https://consultasaj.tjam.jus.br/cpopg/open.do)
```

### `cjsg`: Jurisprudência (acórdãos)

![Resultado da busca de jurisprudência do TJAM (e-SAJ) por "dano moral": a lista de acórdãos que o método cjsg percorre e organiza numa tabela](_static/prints/tjam-cjsg.jpg)
```rst
Resultado da busca de jurisprudência do TJAM (e-SAJ) por "dano moral": a lista de acórdãos que o método cjsg percorre e organiza numa tabela. Captura de 2026-12-22. [Abrir o site](https://consultasaj.tjam.jus.br/cjsg/consultaCompleta.do)

Resultado da busca de jurisprudência do TJAM (e-SAJ) por “dano moral”: a lista de acórdãos que o método cjsg percorre e organiza numa tabela. Captura de 2026-12-22.
```

### `baixar_acordao_por_processo`: Acórdão pelo nº do processo

![Consulta de processos de 2º grau do TJAM (e-SAJ): a partir dela, o método baixar_acordao_por_processo encontra e baixa o PDF do acórdão](_static/prints/tjam-baixar_acordao_por_processo.jpg)
```rst
Consulta de processos de 2º grau do TJAM (e-SAJ): a partir dela, o método baixar_acordao_por_processo encontra e baixa o PDF do acórdão. Captura de 2026-12-22. [Abrir o site](https://consultasaj.tjam.jus.br/cposgcr/open.do)
```

### `baixar_acordaos_por_processo`: Acórdãos pelos nºs dos processos

![Consulta de processos de 2º grau do TJAM (e-SAJ), de onde o método baixar_acordaos_por_processo baixa os PDFs dos acórdãos de uma lista de processos](_static/prints/tjam-baixar_acordao_por_processo.jpg)
```rst
Consulta de processos de 2º grau do TJAM (e-SAJ), de onde o método baixar_acordaos_por_processo baixa os PDFs dos acórdãos de uma lista de processos. Captura de 2026-12-22. [Abrir o site](https://consultasaj.tjam.jus.br/cposgcr/open.do)
```

## Para continuar

- [Exemplo completo](../notebooks/tjam.html.md): código e resultados de verdade, passo a passo.
- [Referência do TJAM](../reference/tjam.html.md): todos os métodos e parâmetros.
- [Filtros](../filtros.html.md): os filtros que cada busca aceita.
- [O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.html.md): cuidados antes de analisar os dados.
