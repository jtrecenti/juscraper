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

``

O juscraper faz, por você, a mesma consulta que uma pessoa faria no site do tribunal. Por exemplo, o método `cjsg` do TJSP preenche este formulário de busca de jurisprudência:

![Formulário de busca de jurisprudência do TJSP](_static/prints/tjsp-cjsg.jpg)
```rst
Busca de jurisprudência do TJSP (e-SAJ). O juscraper preenche o formulário, percorre todas as páginas de resultado e junta tudo numa tabela.
```

## Por onde começar

```rst
🚀 Primeiros passos
```

Instale o Python e o juscraper e faça sua primeira coleta, passo a passo. Não precisa saber programar.

```rst
primeiros-passos

Primeiros passos
```

```rst
🔎 O que dá para coletar
```

Jurisprudência, sentenças, processos e documentos: o que é cada consulta e o que ela devolve.

```rst
o-que-coletar

O que dá para coletar
```

```rst
🏛️ Tribunais e agregadores
```

Os 35 raspadores, com imagens dos sites, diagramas e um exemplo completo de cada um.

```rst
tribunais

Tribunais e agregadores
```

```rst
🧰 Filtros
```

Datas, classe, assunto, relator: os filtros que cada busca aceita.

```rst
filtros

Filtros
```

```rst
🤖 Usar com assistentes de IA
```

Como pedir ajuda ao ChatGPT, ao Claude ou ao Gemini para escrever e revisar o seu código de coleta.

```rst
para-ias

Usar com assistentes de IA
```

```rst
📚 Referência
```

Todos os métodos e parâmetros, gerados a partir do código.

```rst
reference/index

Referência da API
```

## Antes de coletar

```rst
Vários tribunais bloqueiam ou limitam acessos de servidores de nuvem, do Google Colab e de conexões de fora do Brasil (inclusive VPN com saída no exterior). Nesses ambientes, a mesma busca que funciona em casa pode falhar. Mais em [Onde rodar](setup.md#onde-rodar).

Rode o juscraper numa conexão residencial no Brasil
```

- **Uso responsável.** Os dados são públicos, mas os tribunais nem sempre tiram deles as informações sensíveis, e o login no gov.br pode dar acesso a processos sigilosos. Veja [Dados públicos e uso responsável](uso-responsavel.html.md).
- **Os dados têm armadilhas.** Os sistemas dos tribunais às vezes entregam dados incompletos ou fora do filtro sem avisar. Antes de tirar conclusões, leia [O que os sistemas dos tribunais fazem sem avisar](condutas-dos-sistemas.html.md).
- **As buscas têm buracos.** Em vários tribunais, faltam decisões de meses inteiros. Veja, antes de escolher o período, a [Cobertura por tribunal](cobertura-por-tribunal.html.md).

## Instalação

Com o [uv](https://docs.astral.sh/uv/) (recomendado) ou com o `pip`:

```bash
uv add juscraper      # num projeto do uv
pip install juscraper # ou com o pip
```

Alguns tribunais precisam de pacotes extras, e o Jus.br e o PDPJ pedem login no gov.br. O passo a passo está em [Instalação e acesso](setup.html.md).

## Sobre o projeto

O juscraper foi criado por Julio Trecenti e é mantido com a ajuda de [colaboradores](https://github.com/jtrecenti/juscraper#contribuidores). O código está no [GitHub](https://github.com/jtrecenti/juscraper), sob a licença MIT. Para contribuir, veja o [guia de contribuição](https://github.com/jtrecenti/juscraper/blob/main/CONTRIBUTING.md).

### Por que não um juscraper em R?

O juscraper foi escrito primeiro em Python, para as aulas de Ciência de Dados no Direito do Insper, e não houve incentivo nem tempo para fazer uma versão em R. Já existem soluções em R para esses raspadores, como os pacotes `tjsp` e `stj`, mas a comunidade convergiu para soluções em Python, hoje mais populares.

### Créditos

O juscraper foi criado com o [`cookiecutter`](https://cookiecutter.readthedocs.io/en/latest/) e o [modelo](https://github.com/py-pkgs/py-pkgs-cookiecutter) `py-pkgs-cookiecutter`.

Além de quem contribui direto neste repositório, o juscraper aproveita código, ideias e medições de outros projetos:

- [tjsp-criminal](https://github.com/thaislimaf/tjsp-criminal), de Thaís Lima ([@thaislimaf](https://github.com/thaislimaf)): no `cjpg` do TJSP e do TJMS, a conferência das decisões distintas contra o total anunciado, as novas passadas pela busca, a nova consulta quando o portal perde a busca da sessão e a confirmação do falso zero, além das medições da ordem instável e da página com erro fixo em [O que os sistemas dos tribunais fazem sem avisar](condutas-dos-sistemas.html.md) ([#1089](https://github.com/jtrecenti/juscraper/issues/1089));
- [tjsp](https://github.com/jjesusfilho/tjsp), de José de Jesus Filho: no `cjpg` do TJSP e do TJMS, a repetição da busca que volta sem resultados depois de uns 30 segundos, em até cinco consultas com pausas crescentes, e o relato desse falso zero ([#1089](https://github.com/jtrecenti/juscraper/issues/1089)); a rota do acórdão pela movimentação do 2º grau (`baixar_acordaos_por_processo`); e as rotas da pasta digital sem login, do documento das movimentações (`download_pecas` do `cpopg`) e da sentença do `cjpg` (`baixar_sentencas`);
- Ricardo Feliz ([@rcfeliz](https://github.com/rcfeliz)), nos PRs [jjesusfilho/tjsp#44](https://github.com/jjesusfilho/tjsp/pull/44) e [#45](https://github.com/jjesusfilho/tjsp/pull/45) do pacote `tjsp`: no `cpopg` do eSAJ, a busca das movimentações carregadas sob demanda, pelo cursor de `carregarMovimentacoesAjax.do` ([#428](https://github.com/jtrecenti/juscraper/issues/428));
- [superjurista-dev](https://github.com/georgemarmelstein/superjurista-dev), de George Marmelstein: as notas de engenharia reversa do serviço de inteiro teor do TSE ([#378](https://github.com/jtrecenti/juscraper/issues/378));
- [garimpo-mcp](https://github.com/leorochasf/garimpo-mcp), de leorochasf: o intervalo entre os pedidos ao serviço de inteiro teor do TSE ([#378](https://github.com/jtrecenti/juscraper/issues/378)).

Cada entrada do `CHANGELOG.md` diz o que veio de cada projeto.
