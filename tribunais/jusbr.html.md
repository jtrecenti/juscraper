# JusBR: Jus.br, o portal nacional de consulta processual do CNJ

O que o juscraper coleta do JusBR: processo de 1ª instância e documentos dos processos. Tudo direto no Python, sem abrir o site e copiar resultado por resultado. Comece criando o raspador:

```python
import juscraper as jus

jusbr = jus.scraper("jusbr")
```

## O que dá para coletar

Cada caixa do diagrama é um método, ou seja, um comando do raspador. Clique num método para ver todos os parâmetros dele na referência.

``

| Método                                                                                                                                 | O que faz                                                                      |
|----------------------------------------------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------|
| [`cpopg`](../reference/jusbr.html.md#juscraper.aggregators.jusbr.client.JusbrScraper.cpopg)                           | Consulta processos pelo número CNJ (ou lista de números CNJ) via API nacional. |
| [`download_documents`](../reference/jusbr.html.md#juscraper.aggregators.jusbr.client.JusbrScraper.download_documents) | Baixa e limpa os documentos dos processos de um DataFrame.                     |

## O site que o juscraper consulta

Os métodos fazem, por você, a mesma consulta que uma pessoa faria nestas páginas. A diferença é que o resultado já chega organizado numa tabela, pronto para analisar.

### `cpopg`: Processo de 1ª instância

![Tela de entrada do Jus.br, do CNJ, que pede CPF e senha ou gov.br: com a sua conta, o método cpopg consulta processos de todo o país por você](_static/prints/jusbr-cpopg.jpg)
```rst
Tela de entrada do Jus.br, do CNJ, que pede CPF e senha ou gov.br: com a sua conta, o método cpopg consulta processos de todo o país por você. Captura de 2026-12-22. [Abrir o site](https://www.jus.br/)
```

### `download_documents`: Documentos dos processos

![Tela de entrada do Jus.br, do CNJ: com a sua conta, o método download_documents baixa os documentos dos processos consultados](_static/prints/jusbr-cpopg.jpg)
```rst
Tela de entrada do Jus.br, do CNJ: com a sua conta, o método download_documents baixa os documentos dos processos consultados. Captura de 2026-12-22. [Abrir o site](https://www.jus.br/)
```

## Para continuar

- [Exemplo completo](../notebooks/jusbr.html.md): código e resultados de verdade, passo a passo.
- [Referência do JusBR](../reference/jusbr.html.md): todos os métodos e parâmetros.
- [Filtros](../filtros.html.md): os filtros que cada busca aceita.
- [O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.html.md): cuidados antes de analisar os dados.
