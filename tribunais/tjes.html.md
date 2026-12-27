# TJES: Tribunal de Justiça do Espírito Santo

O que o juscraper coleta do TJES: jurisprudência (acórdãos) e sentenças de 1ª instância. Tudo direto no Python, sem abrir o site e copiar resultado por resultado. Comece criando o raspador:

```python
import juscraper as jus

tjes = jus.scraper("tjes")
```

## O que dá para coletar

Cada caixa do diagrama é um método, ou seja, um comando do raspador. Clique num método para ver todos os parâmetros dele na referência.

``

| Método                                                                                              | O que faz                                                                                            |
|-----------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------|
| [`cjsg`](../reference/tjes.html.md#juscraper.courts.tjes.client.TJESScraper.cjsg) | Busca acórdãos do PJe no TJES, com as turmas recursais; monocráticas e bases antigas, só com `core`. |
| [`cjpg`](../reference/tjes.html.md#juscraper.courts.tjes.client.TJESScraper.cjpg) | Busca sentenças de 1º grau do TJES, no core `pje1g`.                                                 |

## O site que o juscraper consulta

Os métodos fazem, por você, a mesma consulta que uma pessoa faria nestas páginas. A diferença é que o resultado já chega organizado numa tabela, pronto para analisar.

### `cjsg`: Jurisprudência (acórdãos)

![Formulário de busca de jurisprudência do TJES (consulta de jurisprudência), que o método cjsg preenche por você](_static/prints/tjes-cjsg.jpg)
```rst
Formulário de busca de jurisprudência do TJES (consulta de jurisprudência), que o método cjsg preenche por você. Captura de 2026-12-22. [Abrir o site](https://sistemas.tjes.jus.br/consulta-jurisprudencia/)
```

### `cjpg`: Sentenças de 1ª instância

![Consulta de jurisprudência do TJES, que também busca decisões de 1º grau: o método cjpg a preenche por você](_static/prints/tjes-cjsg.jpg)
```rst
Consulta de jurisprudência do TJES, que também busca decisões de 1º grau: o método cjpg a preenche por você. Captura de 2026-12-22. [Abrir o site](https://sistemas.tjes.jus.br/consulta-jurisprudencia/)
```

## Para continuar

- [Exemplo completo](../notebooks/tjes.html.md): código e resultados de verdade, passo a passo.
- [Referência do TJES](../reference/tjes.html.md): todos os métodos e parâmetros.
- [Filtros](../filtros.html.md): os filtros que cada busca aceita.
- [O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.html.md): cuidados antes de analisar os dados.
