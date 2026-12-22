# juscraper

**Colete decisões e processos dos tribunais brasileiros direto no Python, já organizados numa tabela.**

O juscraper é uma biblioteca de Python gratuita e de código aberto. Ela acessa os sites públicos dos tribunais e das bases nacionais do Judiciário, faz as buscas que você faria à mão e devolve os resultados numa tabela pronta para análise. Uma busca que levaria dias de copiar e colar vira poucas linhas de código.

```python
import juscraper as jus

tjsp = jus.scraper("tjsp")
acordaos = tjsp.cjsg("golpe do pix", paginas=1)
```

Pronto: `acordaos` é uma tabela com uma linha por decisão e colunas como `processo`, `relator`, `orgao_julgador`, `data_julgamento` e `ementa`. Você pode filtrar, contar, fazer gráficos ou salvar em Excel com `acordaos.to_excel("acordaos.xlsx")`.

## Como funciona

```{mermaid}
flowchart LR
  V(["Você escreve<br/>a busca em Python"]) --> J["juscraper"]
  J -- "preenche o formulário,<br/>passa pelas páginas" --> T[("Site do tribunal")]
  T -- "páginas de resultado" --> J
  J --> D[/"Tabela pronta<br/>(DataFrame do pandas)"/]
  D --> A(["Análise, gráficos,<br/>Excel"])
```

O juscraper faz, por você, a mesma consulta que uma pessoa faria no site do tribunal. Por exemplo, o método `cjsg` do TJSP preenche este formulário de busca de jurisprudência:

:::{figure} _static/prints/tjsp-cjsg.jpg
:alt: Formulário de busca de jurisprudência do TJSP
:width: 100%

Busca de jurisprudência do TJSP (e-SAJ). O juscraper preenche o formulário, percorre todas as páginas de resultado e junta tudo numa tabela.
:::

## Por onde começar

::::{grid} 1 2 2 3
:gutter: 3

:::{grid-item-card} 🚀 Primeiros passos
:link: primeiros-passos
:link-type: doc

Instale o Python e o juscraper e faça sua primeira coleta, passo a passo. Não precisa saber programar.
:::

:::{grid-item-card} 🔎 O que dá para coletar
:link: o-que-coletar
:link-type: doc

Jurisprudência, sentenças, processos e documentos: o que é cada consulta e o que ela devolve.
:::

:::{grid-item-card} 🏛️ Tribunais e agregadores
:link: tribunais
:link-type: doc

Os 35 raspadores, com imagens dos sites, diagramas e um exemplo completo de cada um.
:::

:::{grid-item-card} 🧰 Filtros
:link: filtros
:link-type: doc

Datas, classe, assunto, relator: os filtros que cada busca aceita.
:::

:::{grid-item-card} 🤖 Usar com assistentes de IA
:link: para-ias
:link-type: doc

Como pedir ajuda ao ChatGPT, ao Claude ou ao Gemini para escrever e revisar o seu código de coleta.
:::

:::{grid-item-card} 📚 Referência
:link: reference/index
:link-type: doc

Todos os métodos e parâmetros, gerados a partir do código.
:::
::::

## Antes de coletar

:::{admonition} Rode o juscraper numa conexão residencial no Brasil
:class: important

Vários tribunais bloqueiam ou limitam acessos de servidores de nuvem, do Google Colab e de conexões de fora do Brasil (inclusive VPN com saída no exterior). Nesses ambientes, a mesma busca que funciona em casa pode falhar. Mais em [Onde rodar](setup.md#onde-rodar).
:::

- **Uso responsável.** Os dados são públicos, mas os tribunais nem sempre tiram deles as informações sensíveis, e o login no gov.br pode dar acesso a processos sigilosos. Veja [Dados públicos e uso responsável](uso-responsavel.md).
- **Os dados têm armadilhas.** Os sistemas dos tribunais às vezes entregam dados incompletos ou fora do filtro sem avisar. Antes de tirar conclusões, leia [O que os sistemas dos tribunais fazem sem avisar](condutas-dos-sistemas.md).

## Instalação

Com o [uv](https://docs.astral.sh/uv/) (recomendado) ou com o `pip`:

```bash
uv add juscraper      # num projeto do uv
pip install juscraper # ou com o pip
```

Alguns tribunais precisam de pacotes extras, e o Jus.br e o PDPJ pedem login no gov.br. O passo a passo está em [Instalação e acesso](setup.md).

## Sobre o projeto

O juscraper foi criado por Julio Trecenti e é mantido com a ajuda de [colaboradores](https://github.com/jtrecenti/juscraper#contribuidores). O código está no [GitHub](https://github.com/jtrecenti/juscraper), sob a licença MIT. Para contribuir, veja o [guia de contribuição](https://github.com/jtrecenti/juscraper/blob/main/CONTRIBUTING.md).

:::{toctree}
:hidden:
:caption: Comece aqui

primeiros-passos
o-que-coletar
setup
para-ias
:::

:::{toctree}
:hidden:
:caption: Tribunais

tribunais
:::

:::{toctree}
:hidden:
:caption: Guias

filtros
api-conventions
condutas-dos-sistemas
uso-responsavel
:::

:::{toctree}
:hidden:
:caption: Referência

reference/index
:::
