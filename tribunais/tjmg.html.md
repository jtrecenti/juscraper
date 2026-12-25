# TJMG: Tribunal de Justiça de Minas Gerais

O que o juscraper coleta do TJMG: processo de 2ª instância, jurisprudência (acórdãos), sentenças de 1ª instância, PDF de um acórdão, PDFs de acórdãos, PDF de uma sentença, PDFs de sentenças e processos ligados (recursos, cumprimentos de sentença). Tudo direto no Python, sem abrir o site e copiar resultado por resultado. Comece criando o raspador:

```python
import juscraper as jus

tjmg = jus.scraper("tjmg")
```

## O que dá para coletar

Cada caixa do diagrama é um método, ou seja, um comando do raspador. Clique num método para ver todos os parâmetros dele na referência.

``

| Método                                                                                                                      | O que faz                                                                                                |
|-----------------------------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------|
| [`cposg`](../reference/tjmg.html.md#juscraper.courts.tjmg.client.TJMGScraper.cposg)                       | Consulta processos de 2º grau do TJMG, com partes e advogados; uma linha por recurso.                    |
| [`cjsg`](../reference/tjmg.html.md#juscraper.courts.tjmg.client.TJMGScraper.cjsg)                         | Busca decisões no TJMG: acórdãos (o padrão), monocráticas, Vice-Presidência e turmas recursais.          |
| [`cjpg`](../reference/tjmg.html.md#juscraper.courts.tjmg.client.TJMGScraper.cjpg)                         | Busca sentenças de 1º grau no TJMG.                                                                      |
| [`baixar_acordao`](../reference/tjmg.html.md#juscraper.courts.tjmg.client.TJMGScraper.baixar_acordao)     | Baixa o PDF do inteiro teor de um acórdão da busca.                                                      |
| [`baixar_acordaos`](../reference/tjmg.html.md#juscraper.courts.tjmg.client.TJMGScraper.baixar_acordaos)   | Baixa o inteiro teor de cada linha da busca; ver `baixar_acordao`.                                       |
| [`baixar_sentenca`](../reference/tjmg.html.md#juscraper.courts.tjmg.client.TJMGScraper.baixar_sentenca)   | Baixa o arquivo de uma sentença da busca, em PDF ou em HTML, sem captcha.                                |
| [`baixar_sentencas`](../reference/tjmg.html.md#juscraper.courts.tjmg.client.TJMGScraper.baixar_sentencas) | Baixa o arquivo da sentença de cada linha da busca; ver `baixar_sentenca`.                               |
| [`vinculos`](../reference/tjmg.html.md#juscraper.courts.tjmg.client.TJMGScraper.vinculos)                 | Lista os processos ligados a cada número, lidos da consulta de 2º grau: os recursos e o principal deles. |

## O site que o juscraper consulta

Os métodos fazem, por você, a mesma consulta que uma pessoa faria nestas páginas. A diferença é que o resultado já chega organizado numa tabela, pronto para analisar.

### `cposg`: Processo de 2ª instância

![Andamento processual do TJMG, na aba de 2ª instância por número: o método cposg preenche a consulta por você com cada número de processo](_static/prints/tjmg-cposg.jpg)
```rst
Andamento processual do TJMG, na aba de 2ª instância por número: o método cposg preenche a consulta por você com cada número de processo. Captura de 2026-12-22. [Abrir o site](https://www4.tjmg.jus.br/juridico/sf/)
```

### `cjsg`: Jurisprudência (acórdãos)

![Formulário de busca de jurisprudência do TJMG (pesquisa de acórdãos), que o método cjsg preenche por você](_static/prints/tjmg-cjsg.jpg)
```rst
Formulário de busca de jurisprudência do TJMG (pesquisa de acórdãos), que o método cjsg preenche por você. Captura de 2026-12-22. [Abrir o site](https://www5.tjmg.jus.br/jurisprudencia/formEspelhoAcordao.do)
```

## Para continuar

- [Exemplo completo](../notebooks/tjmg.html.md): código e resultados de verdade, passo a passo.
- [Referência do TJMG](../reference/tjmg.html.md): todos os métodos e parâmetros.
- [Filtros](../filtros.html.md): os filtros que cada busca aceita.
- [O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.html.md): cuidados antes de analisar os dados.
