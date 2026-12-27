# TJCE: Tribunal de Justiça do Ceará

O que o juscraper coleta do TJCE: processo de 1ª instância, processo de 2ª instância, jurisprudência (acórdãos), PDF de um acórdão, PDFs de acórdãos e processos ligados (recursos, cumprimentos de sentença). Tudo direto no Python, sem abrir o site e copiar resultado por resultado. Comece criando o raspador:

```python
import juscraper as jus

tjce = jus.scraper("tjce")
```

## O que dá para coletar

Cada caixa do diagrama é um método, ou seja, um comando do raspador. Clique num método para ver todos os parâmetros dele na referência.

``

| Método                                                                                                                    | O que faz                                                                                          |
|---------------------------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------|
| [`cpopg`](../reference/tjce.html.md#juscraper.courts.tjce.client.TJCEScraper.cpopg)                     | Baixa processos de primeiro grau pelo CNJ e devolve as tabelas extraídas.                          |
| [`cposg`](../reference/tjce.html.md#juscraper.courts.tjce.client.TJCEScraper.cposg)                     | Consulta processos de segundo grau pelo número CNJ.                                                |
| [`cjsg`](../reference/tjce.html.md#juscraper.courts.tjce.client.TJCEScraper.cjsg)                       | Busca acórdãos do 2º grau e das turmas recursais (CJSG); monocráticas, só com `tipo_decisao`.      |
| [`baixar_acordao`](../reference/tjce.html.md#juscraper.courts.tjce.client.TJCEScraper.baixar_acordao)   | Baixa o PDF do inteiro teor da decisão de uma linha do cjsg, acórdão ou monocrática.               |
| [`baixar_acordaos`](../reference/tjce.html.md#juscraper.courts.tjce.client.TJCEScraper.baixar_acordaos) | Baixa o PDF da decisão de cada linha do cjsg, acórdão ou monocrática; ver `baixar_acordao`.        |
| [`vinculos`](../reference/tjce.html.md#juscraper.courts.tjce.client.TJCEScraper.vinculos)               | Lista os processos ligados a cada número: recursos, cumprimentos de sentença, principal e apensos. |

## O site que o juscraper consulta

Os métodos fazem, por você, a mesma consulta que uma pessoa faria nestas páginas. A diferença é que o resultado já chega organizado numa tabela, pronto para analisar.

### `cpopg`: Processo de 1ª instância

![Consulta de processos de 1º grau do TJCE (e-SAJ), que o método cpopg preenche por você com cada número de processo](_static/prints/tjce-cpopg.jpg)
```rst
Consulta de processos de 1º grau do TJCE (e-SAJ), que o método cpopg preenche por você com cada número de processo. Captura de 2026-12-22. [Abrir o site](https://esaj.tjce.jus.br/cpopg/open.do)
```

### `cjsg`: Jurisprudência (acórdãos)

![Resultado da busca de jurisprudência do TJCE (e-SAJ) por "dano moral": a lista de acórdãos que o método cjsg percorre e organiza numa tabela](_static/prints/tjce-cjsg.jpg)
```rst
Resultado da busca de jurisprudência do TJCE (e-SAJ) por "dano moral": a lista de acórdãos que o método cjsg percorre e organiza numa tabela. Captura de 2026-12-22. [Abrir o site](https://esaj.tjce.jus.br/cjsg/consultaCompleta.do)

Resultado da busca de jurisprudência do TJCE (e-SAJ) por “dano moral”: a lista de acórdãos que o método cjsg percorre e organiza numa tabela. Captura de 2026-12-22.
```

### `baixar_acordao`: PDF de um acórdão

![Busca de jurisprudência do TJCE (e-SAJ): cada acórdão da lista tem um PDF, que o método baixar_acordao baixa por você](_static/prints/tjce-cjsg.jpg)
```rst
Busca de jurisprudência do TJCE (e-SAJ): cada acórdão da lista tem um PDF, que o método baixar_acordao baixa por você. Captura de 2026-12-22. [Abrir o site](https://esaj.tjce.jus.br/cjsg/consultaCompleta.do)
```

### `baixar_acordaos`: PDFs de acórdãos

![Busca de jurisprudência do TJCE (e-SAJ): cada acórdão da lista tem um PDF, que o método baixar_acordaos baixa por você](_static/prints/tjce-cjsg.jpg)
```rst
Busca de jurisprudência do TJCE (e-SAJ): cada acórdão da lista tem um PDF, que o método baixar_acordaos baixa por você. Captura de 2026-12-22. [Abrir o site](https://esaj.tjce.jus.br/cjsg/consultaCompleta.do)
```

## Para continuar

- [Exemplo completo](../notebooks/tjce.html.md): código e resultados de verdade, passo a passo.
- [Referência do TJCE](../reference/tjce.html.md): todos os métodos e parâmetros.
- [Filtros](../filtros.html.md): os filtros que cada busca aceita.
- [O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.html.md): cuidados antes de analisar os dados.
