# juscraper

[![PyPI](https://img.shields.io/pypi/v/juscraper.svg)](https://pypi.org/project/juscraper/)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![Testes](https://github.com/jtrecenti/juscraper/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/jtrecenti/juscraper/actions/workflows/tests.yml)

O **juscraper** é uma biblioteca Python para pesquisar jurisprudência, consultar processos e baixar documentos dos tribunais brasileiros.

Você escolhe o tribunal ou uma base nacional, como o DataJud. O juscraper faz a consulta, percorre as páginas de resultados e reúne os dados em uma tabela do pandas.

[Primeiros passos](https://jtrecenti.github.io/juscraper/primeiros-passos.html) · [Tribunais e bases disponíveis](https://jtrecenti.github.io/juscraper/tribunais.html) · [Documentação](https://jtrecenti.github.io/juscraper/)

## Acórdãos do TJSP em CSV

Instale o juscraper com Python 3.11 ou mais recente.

```bash
pip install juscraper
```

Prefira uma conexão residencial no Brasil. Alguns tribunais [bloqueiam consultas do Google Colab, de servidores de nuvem e do exterior](https://jtrecenti.github.io/juscraper/setup.html#onde-rodar).

O exemplo busca “golpe do Pix” na jurisprudência de segundo grau (`cjsg`) do Tribunal de Justiça de São Paulo. A consulta usa o e-SAJ e se limita à primeira página (`paginas=1`).

```python
import juscraper as jus

tjsp = jus.scraper("tjsp")
acordaos = tjsp.cjsg("golpe do pix", paginas=1)

print(acordaos[["processo", "data_julgamento", "relator"]].head())
acordaos.to_csv("acordaos.csv", index=False)
```

Na tela aparecem os cinco primeiros resultados. O arquivo `acordaos.csv` contém a primeira página completa, com uma linha por acórdão e uma coluna para a ementa.

## Para continuar

- [Consultas e exemplos](https://jtrecenti.github.io/juscraper/o-que-coletar.html) · [Filtros por tribunal](https://jtrecenti.github.io/juscraper/filtros.html) · [Referência da API](https://jtrecenti.github.io/juscraper/reference/index.html)
- [Instalação, login e bloqueios](https://jtrecenti.github.io/juscraper/setup.html) · [Limitações dos dados](https://jtrecenti.github.io/juscraper/condutas-dos-sistemas.html) · [Uso responsável](https://jtrecenti.github.io/juscraper/uso-responsavel.html)

## Como contribuir

Consulte o [guia de contribuição](https://github.com/jtrecenti/juscraper/blob/main/CONTRIBUTING.md) e o [código de conduta](https://github.com/jtrecenti/juscraper/blob/main/CONDUCT.md).

<!-- contribuidores:inicio -->
### Contribuidores

**Mantenedores**: [`jtrecenti`](https://github.com/jtrecenti), [`bdcdo`](https://github.com/bdcdo).

**Contribuidores**: [`biabrajal`](https://github.com/biabrajal), [`thaislimaf`](https://github.com/thaislimaf), [`tiagoft`](https://github.com/tiagoft), [`vihumelo`](https://github.com/vihumelo), [`VitorCabralll`](https://github.com/VitorCabralll), [`DeLuca92`](https://github.com/DeLuca92), [`Drfabiano`](https://github.com/Drfabiano), [`jacqueleite`](https://github.com/jacqueleite), [`LuizPF42`](https://github.com/LuizPF42).

<!-- contribuidores:fim -->

## Licença

Criado por Julio Trecenti e distribuído sob a [licença MIT](https://github.com/jtrecenti/juscraper/blob/main/LICENSE).
