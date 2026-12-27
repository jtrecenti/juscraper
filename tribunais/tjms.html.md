# TJMS: Tribunal de Justiça de Mato Grosso do Sul

O que o juscraper coleta do TJMS: processo de 1ª instância, processo de 2ª instância, jurisprudência (acórdãos), sentenças de 1ª instância, PDF de um acórdão, PDFs de acórdãos, PDF de uma sentença, PDFs de sentenças e processos ligados (recursos, cumprimentos de sentença). Tudo direto no Python, sem abrir o site e copiar resultado por resultado. Comece criando o raspador:

```python
import juscraper as jus

tjms = jus.scraper("tjms")
```

## O que dá para coletar

Cada caixa do diagrama é um método, ou seja, um comando do raspador. Clique num método para ver todos os parâmetros dele na referência.

``

| Método                                                                                                                      | O que faz                                                                                          |
|-----------------------------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------|
| [`cpopg`](../reference/tjms.html.md#juscraper.courts.tjms.client.TJMSScraper.cpopg)                       | Baixa processos de primeiro grau pelo CNJ e devolve as tabelas extraídas.                          |
| [`cposg`](../reference/tjms.html.md#juscraper.courts.tjms.client.TJMSScraper.cposg)                       | Consulta processos de segundo grau pelo número CNJ.                                                |
| [`cjsg`](../reference/tjms.html.md#juscraper.courts.tjms.client.TJMSScraper.cjsg)                         | Busca acórdãos do 2º grau e das turmas recursais (CJSG); monocráticas, só com `tipo_decisao`.      |
| [`cjpg`](../reference/tjms.html.md#juscraper.courts.tjms.client.TJMSScraper.cjpg)                         | Pesquisa jurisprudência de primeiro grau do tribunal (CJPG).                                       |
| [`baixar_acordao`](../reference/tjms.html.md#juscraper.courts.tjms.client.TJMSScraper.baixar_acordao)     | Baixa o PDF do inteiro teor da decisão de uma linha do cjsg, acórdão ou monocrática.               |
| [`baixar_acordaos`](../reference/tjms.html.md#juscraper.courts.tjms.client.TJMSScraper.baixar_acordaos)   | Baixa o PDF da decisão de cada linha do cjsg, acórdão ou monocrática; ver `baixar_acordao`.        |
| [`baixar_sentenca`](../reference/tjms.html.md#juscraper.courts.tjms.client.TJMSScraper.baixar_sentenca)   | Baixa o PDF da sentença de uma linha do cjpg.                                                      |
| [`baixar_sentencas`](../reference/tjms.html.md#juscraper.courts.tjms.client.TJMSScraper.baixar_sentencas) | Baixa o PDF da sentença de cada linha do cjpg; ver `baixar_sentenca`.                              |
| [`vinculos`](../reference/tjms.html.md#juscraper.courts.tjms.client.TJMSScraper.vinculos)                 | Lista os processos ligados a cada número: recursos, cumprimentos de sentença, principal e apensos. |

## O site que o juscraper consulta

Os métodos fazem, por você, a mesma consulta que uma pessoa faria nestas páginas. A diferença é que o resultado já chega organizado numa tabela, pronto para analisar.

### `cjsg`: Jurisprudência (acórdãos)

![Resultado da busca de jurisprudência do TJMS (e-SAJ) por "dano moral": a lista de acórdãos que o método cjsg percorre e organiza numa tabela](_static/prints/tjms-cjsg.jpg)
```rst
Resultado da busca de jurisprudência do TJMS (e-SAJ) por "dano moral": a lista de acórdãos que o método cjsg percorre e organiza numa tabela. Captura de 2026-12-22. [Abrir o site](https://esaj.tjms.jus.br/cjsg/consultaCompleta.do)

Resultado da busca de jurisprudência do TJMS (e-SAJ) por “dano moral”: a lista de acórdãos que o método cjsg percorre e organiza numa tabela. Captura de 2026-12-22.
```

### `cjpg`: Sentenças de 1ª instância

![Resultado da consulta de julgados de 1º grau do TJMS (e-SAJ) por "dano moral": as sentenças que o método cjpg percorre e organiza numa tabela](_static/prints/tjms-cjpg.jpg)
```rst
Resultado da consulta de julgados de 1º grau do TJMS (e-SAJ) por "dano moral": as sentenças que o método cjpg percorre e organiza numa tabela. Captura de 2026-12-22. [Abrir o site](https://esaj.tjms.jus.br/cjpg/)

Resultado da consulta de julgados de 1º grau do TJMS (e-SAJ) por “dano moral”: as sentenças que o método cjpg percorre e organiza numa tabela. Captura de 2026-12-22.
```

### `baixar_acordao`: PDF de um acórdão

![Busca de jurisprudência do TJMS (e-SAJ): cada acórdão da lista tem um PDF, que o método baixar_acordao baixa por você](_static/prints/tjms-cjsg.jpg)
```rst
Busca de jurisprudência do TJMS (e-SAJ): cada acórdão da lista tem um PDF, que o método baixar_acordao baixa por você. Captura de 2026-12-22. [Abrir o site](https://esaj.tjms.jus.br/cjsg/consultaCompleta.do)
```

### `baixar_acordaos`: PDFs de acórdãos

![Busca de jurisprudência do TJMS (e-SAJ): cada acórdão da lista tem um PDF, que o método baixar_acordaos baixa por você](_static/prints/tjms-cjsg.jpg)
```rst
Busca de jurisprudência do TJMS (e-SAJ): cada acórdão da lista tem um PDF, que o método baixar_acordaos baixa por você. Captura de 2026-12-22. [Abrir o site](https://esaj.tjms.jus.br/cjsg/consultaCompleta.do)
```

### `baixar_sentenca`: PDF de uma sentença

![Consulta de julgados de 1º grau do TJMS (e-SAJ): cada sentença da lista tem um documento, que o método baixar_sentenca baixa por você](_static/prints/tjms-cjpg.jpg)
```rst
Consulta de julgados de 1º grau do TJMS (e-SAJ): cada sentença da lista tem um documento, que o método baixar_sentenca baixa por você. Captura de 2026-12-22. [Abrir o site](https://esaj.tjms.jus.br/cjpg/)
```

### `baixar_sentencas`: PDFs de sentenças

![Consulta de julgados de 1º grau do TJMS (e-SAJ): cada sentença da lista tem um documento, que o método baixar_sentencas baixa por você](_static/prints/tjms-cjpg.jpg)
```rst
Consulta de julgados de 1º grau do TJMS (e-SAJ): cada sentença da lista tem um documento, que o método baixar_sentencas baixa por você. Captura de 2026-12-22. [Abrir o site](https://esaj.tjms.jus.br/cjpg/)
```

## Para continuar

- [Exemplo completo](../notebooks/tjms.html.md): código e resultados de verdade, passo a passo.
- [Referência do TJMS](../reference/tjms.html.md): todos os métodos e parâmetros.
- [Filtros](../filtros.html.md): os filtros que cada busca aceita.
- [O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.html.md): cuidados antes de analisar os dados.
