# TJRJ: Tribunal de Justiça do Rio de Janeiro

O que o juscraper coleta do TJRJ: jurisprudência (acórdãos), PDF de um acórdão e PDFs de acórdãos. Tudo direto no Python, sem abrir o site e copiar resultado por resultado. Comece criando o raspador:

```python
import juscraper as jus

tjrj = jus.scraper("tjrj")
```

## O que dá para coletar

Cada caixa do diagrama é um método, ou seja, um comando do raspador. Clique num método para ver todos os parâmetros dele na referência.

``

| Método                                                                                                                    | O que faz                                                                              |
|---------------------------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------|
| [`cjsg`](../reference/tjrj.html.md#juscraper.courts.tjrj.client.TJRJScraper.cjsg)                       | Busca acórdãos e decisões monocráticas da 2ª instância e das turmas recursais no TJRJ. |
| [`baixar_acordao`](../reference/tjrj.html.md#juscraper.courts.tjrj.client.TJRJScraper.baixar_acordao)   | Baixa o PDF do inteiro teor de uma decisão da busca, acórdão ou monocrática.           |
| [`baixar_acordaos`](../reference/tjrj.html.md#juscraper.courts.tjrj.client.TJRJScraper.baixar_acordaos) | Baixa o PDF do inteiro teor de cada linha da busca; ver `baixar_acordao`.              |

## O site que o juscraper consulta

Os métodos fazem, por você, a mesma consulta que uma pessoa faria nestas páginas. A diferença é que o resultado já chega organizado numa tabela, pronto para analisar.

### `cjsg`: Jurisprudência (acórdãos)

![Formulário de busca de jurisprudência do TJRJ (e-JURIS), que o método cjsg preenche por você](_static/prints/tjrj-cjsg.jpg)
```rst
Formulário de busca de jurisprudência do TJRJ (e-JURIS), que o método cjsg preenche por você. Captura de 2026-12-22. [Abrir o site](https://www3.tjrj.jus.br/ejuris/ConsultarJurisprudencia.aspx)
```

## Para continuar

- [Exemplo completo](../notebooks/tjrj.html.md): código e resultados de verdade, passo a passo.
- [Referência do TJRJ](../reference/tjrj.html.md): todos os métodos e parâmetros.
- [Filtros](../filtros.html.md): os filtros que cada busca aceita.
- [O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.html.md): cuidados antes de analisar os dados.
