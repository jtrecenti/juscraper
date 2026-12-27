# TJTO: Tribunal de Justiça do Tocantins

O que o juscraper coleta do TJTO: jurisprudência (acórdãos), sentenças de 1ª instância, PDF de um acórdão, PDFs de acórdãos e ementas de acórdãos. Tudo direto no Python, sem abrir o site e copiar resultado por resultado. Comece criando o raspador:

```python
import juscraper as jus

tjto = jus.scraper("tjto")
```

## O que dá para coletar

Cada caixa do diagrama é um método, ou seja, um comando do raspador. Clique num método para ver todos os parâmetros dele na referência.

``

| Método                                                                                                                    | O que faz                                                                                           |
|---------------------------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------|
| [`cjsg`](../reference/tjto.html.md#juscraper.courts.tjto.client.TJTOScraper.cjsg)                       | Busca acórdãos no TJTO, com as turmas recursais; monocráticas e sentenças, só com `tipo_documento`. |
| [`cjpg`](../reference/tjto.html.md#juscraper.courts.tjto.client.TJTOScraper.cjpg)                       | Busca sentenças e decisões de 1º grau no TJTO, com as condutas de `cjsg`.                           |
| [`baixar_acordao`](../reference/tjto.html.md#juscraper.courts.tjto.client.TJTOScraper.baixar_acordao)   | Baixa o inteiro teor de um documento da busca, em HTML, como o portal o serve.                      |
| [`baixar_acordaos`](../reference/tjto.html.md#juscraper.courts.tjto.client.TJTOScraper.baixar_acordaos) | Baixa o inteiro teor de cada linha da busca, em HTML; ver `baixar_acordao`.                         |
| [`cjsg_ementa`](../reference/tjto.html.md#juscraper.courts.tjto.client.TJTOScraper.cjsg_ementa)         | Busca a ementa de um documento pelo UUID, num pedido ao `ementa.php`.                               |

## O site que o juscraper consulta

Os métodos fazem, por você, a mesma consulta que uma pessoa faria nestas páginas. A diferença é que o resultado já chega organizado numa tabela, pronto para analisar.

### `cjsg`: Jurisprudência (acórdãos)

![Formulário de busca de jurisprudência do TJTO (portal de jurisprudência), que o método cjsg preenche por você](_static/prints/tjto-cjsg.jpg)
```rst
Formulário de busca de jurisprudência do TJTO (portal de jurisprudência), que o método cjsg preenche por você. Captura de 2026-12-22. [Abrir o site](https://jurisprudencia.tjto.jus.br/)
```

### `cjpg`: Sentenças de 1ª instância

![Busca de jurisprudência do TJTO, que também cobre o 1º grau: o método cjpg a preenche por você](_static/prints/tjto-cjsg.jpg)
```rst
Busca de jurisprudência do TJTO, que também cobre o 1º grau: o método cjpg a preenche por você. Captura de 2026-12-22. [Abrir o site](https://jurisprudencia.tjto.jus.br/)
```

### `cjsg_ementa`: Ementas de acórdãos

![Busca de jurisprudência do TJTO: o método cjsg_ementa traz também o texto da ementa de cada acórdão](_static/prints/tjto-cjsg.jpg)
```rst
Busca de jurisprudência do TJTO: o método cjsg_ementa traz também o texto da ementa de cada acórdão. Captura de 2026-12-22. [Abrir o site](https://jurisprudencia.tjto.jus.br/)
```

## Para continuar

- [Exemplo completo](../notebooks/tjto.html.md): código e resultados de verdade, passo a passo.
- [Referência do TJTO](../reference/tjto.html.md): todos os métodos e parâmetros.
- [Filtros](../filtros.html.md): os filtros que cada busca aceita.
- [O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.html.md): cuidados antes de analisar os dados.
