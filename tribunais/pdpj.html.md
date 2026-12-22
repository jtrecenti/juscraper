# PDPJ: PDPJ, a Plataforma Digital do Poder Judiciário (base nacional de processos)

O que o juscraper coleta do PDPJ: processo de 1ª instância, quantos processos, lista de documentos, documentos dos processos, o processo existe?, movimentações, partes e processos por filtros. Tudo direto no Python, sem abrir o site e copiar resultado por resultado. Comece criando o raspador:

```python
import juscraper as jus

pdpj = jus.scraper("pdpj")
```

## O que dá para coletar

Cada caixa do diagrama é um método, ou seja, um comando do raspador. Clique num método para ver todos os parâmetros dele na referência.

``

| Método                                                                                                                               | O que faz                                                          |
|--------------------------------------------------------------------------------------------------------------------------------------|--------------------------------------------------------------------|
| [`cpopg`](../reference/pdpj.html.md#juscraper.aggregators.pdpj.client.PdpjScraper.cpopg)                           | Recupera os detalhes de processo(s) via API `/processos/{n}`.      |
| [`contar`](../reference/pdpj.html.md#juscraper.aggregators.pdpj.client.PdpjScraper.contar)                         | Total de processos que casam com os filtros (`/processos:contar`). |
| [`documentos`](../reference/pdpj.html.md#juscraper.aggregators.pdpj.client.PdpjScraper.documentos)                 | Lista documentos do(s) processo(s) (sem baixar conteúdo).          |
| [`download_documents`](../reference/pdpj.html.md#juscraper.aggregators.pdpj.client.PdpjScraper.download_documents) | Baixa textos e/ou binários dos documentos listados.                |
| [`existe`](../reference/pdpj.html.md#juscraper.aggregators.pdpj.client.PdpjScraper.existe)                         | Checa presenca de processo(s) no Data Lake.                        |
| [`movimentos`](../reference/pdpj.html.md#juscraper.aggregators.pdpj.client.PdpjScraper.movimentos)                 | Lista movimentos do(s) processo(s).                                |
| [`partes`](../reference/pdpj.html.md#juscraper.aggregators.pdpj.client.PdpjScraper.partes)                         | Lista partes do(s) processo(s).                                    |
| [`pesquisa`](../reference/pdpj.html.md#juscraper.aggregators.pdpj.client.PdpjScraper.pesquisa)                     | Busca profunda em `GET /api/v1/processos` (com paginação).         |

## O site que o juscraper consulta

Os métodos fazem, por você, a mesma consulta que uma pessoa faria nestas páginas. A diferença é que o resultado já chega organizado numa tabela, pronto para analisar.

### `cpopg`: Processo de 1ª instância

![Página do CNJ sobre a Plataforma Digital do Poder Judiciário (PDPJ-Br): com o seu login, o método cpopg consulta os dados de cada processo na plataforma](_static/prints/pdpj-cpopg.jpg)
```rst
Página do CNJ sobre a Plataforma Digital do Poder Judiciário (PDPJ-Br): com o seu login, o método cpopg consulta os dados de cada processo na plataforma. Captura de 2026-12-22. [Abrir o site](https://www.cnj.jus.br/tecnologia-da-informacao-e-comunicacao/plataforma-digital-do-poder-judiciario-brasileiro-pdpj-br/)
```

### `contar`: Quantos processos

![Página do CNJ sobre a Plataforma Digital do Poder Judiciário (PDPJ-Br): com o seu login, o método contar conta os processos que atendem a uma pesquisa](_static/prints/pdpj-cpopg.jpg)
```rst
Página do CNJ sobre a Plataforma Digital do Poder Judiciário (PDPJ-Br): com o seu login, o método contar conta os processos que atendem a uma pesquisa. Captura de 2026-12-22. [Abrir o site](https://www.cnj.jus.br/tecnologia-da-informacao-e-comunicacao/plataforma-digital-do-poder-judiciario-brasileiro-pdpj-br/)
```

### `documentos`: Lista de documentos

![Página do CNJ sobre a Plataforma Digital do Poder Judiciário (PDPJ-Br): com o seu login, o método documentos lista os documentos de cada processo](_static/prints/pdpj-cpopg.jpg)
```rst
Página do CNJ sobre a Plataforma Digital do Poder Judiciário (PDPJ-Br): com o seu login, o método documentos lista os documentos de cada processo. Captura de 2026-12-22. [Abrir o site](https://www.cnj.jus.br/tecnologia-da-informacao-e-comunicacao/plataforma-digital-do-poder-judiciario-brasileiro-pdpj-br/)
```

### `download_documents`: Documentos dos processos

![Página do CNJ sobre a Plataforma Digital do Poder Judiciário (PDPJ-Br): com o seu login, o método download_documents baixa os documentos de cada processo](_static/prints/pdpj-cpopg.jpg)
```rst
Página do CNJ sobre a Plataforma Digital do Poder Judiciário (PDPJ-Br): com o seu login, o método download_documents baixa os documentos de cada processo. Captura de 2026-12-22. [Abrir o site](https://www.cnj.jus.br/tecnologia-da-informacao-e-comunicacao/plataforma-digital-do-poder-judiciario-brasileiro-pdpj-br/)
```

### `existe`: O processo existe?

![Página do CNJ sobre a Plataforma Digital do Poder Judiciário (PDPJ-Br): com o seu login, o método existe confere se cada processo existe na plataforma](_static/prints/pdpj-cpopg.jpg)
```rst
Página do CNJ sobre a Plataforma Digital do Poder Judiciário (PDPJ-Br): com o seu login, o método existe confere se cada processo existe na plataforma. Captura de 2026-12-22. [Abrir o site](https://www.cnj.jus.br/tecnologia-da-informacao-e-comunicacao/plataforma-digital-do-poder-judiciario-brasileiro-pdpj-br/)
```

### `movimentos`: Movimentações

![Página do CNJ sobre a Plataforma Digital do Poder Judiciário (PDPJ-Br): com o seu login, o método movimentos traz as movimentações de cada processo](_static/prints/pdpj-cpopg.jpg)
```rst
Página do CNJ sobre a Plataforma Digital do Poder Judiciário (PDPJ-Br): com o seu login, o método movimentos traz as movimentações de cada processo. Captura de 2026-12-22. [Abrir o site](https://www.cnj.jus.br/tecnologia-da-informacao-e-comunicacao/plataforma-digital-do-poder-judiciario-brasileiro-pdpj-br/)
```

### `partes`: Partes

![Página do CNJ sobre a Plataforma Digital do Poder Judiciário (PDPJ-Br): com o seu login, o método partes traz as partes de cada processo](_static/prints/pdpj-cpopg.jpg)
```rst
Página do CNJ sobre a Plataforma Digital do Poder Judiciário (PDPJ-Br): com o seu login, o método partes traz as partes de cada processo. Captura de 2026-12-22. [Abrir o site](https://www.cnj.jus.br/tecnologia-da-informacao-e-comunicacao/plataforma-digital-do-poder-judiciario-brasileiro-pdpj-br/)
```

### `pesquisa`: Processos por filtros

![Página do CNJ sobre a Plataforma Digital do Poder Judiciário (PDPJ-Br): com o seu login, o método pesquisa pesquisa processos na plataforma](_static/prints/pdpj-cpopg.jpg)
```rst
Página do CNJ sobre a Plataforma Digital do Poder Judiciário (PDPJ-Br): com o seu login, o método pesquisa pesquisa processos na plataforma. Captura de 2026-12-22. [Abrir o site](https://www.cnj.jus.br/tecnologia-da-informacao-e-comunicacao/plataforma-digital-do-poder-judiciario-brasileiro-pdpj-br/)
```

## Para continuar

- [Exemplo completo](../notebooks/pdpj.html.md): código e resultados de verdade, passo a passo.
- [Referência do PDPJ](../reference/pdpj.html.md): todos os métodos e parâmetros.
- [Filtros](../filtros.html.md): os filtros que cada busca aceita.
- [O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.html.md): cuidados antes de analisar os dados.
