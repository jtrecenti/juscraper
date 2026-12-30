# juscraper

[![PyPI](https://img.shields.io/pypi/v/juscraper.svg)](https://pypi.org/project/juscraper/)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![Testes](https://github.com/jtrecenti/juscraper/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/jtrecenti/juscraper/actions/workflows/tests.yml)
[![Licença MIT](https://img.shields.io/badge/license-MIT-yellow.svg)](https://github.com/jtrecenti/juscraper/blob/main/LICENSE)

O **juscraper** é uma biblioteca Python para pesquisar jurisprudência, consultar processos e baixar documentos dos tribunais brasileiros.

Você faz uma busca por assunto e recebe uma tabela do pandas com uma linha por decisão. A partir dela, pode comparar câmaras, contar julgamentos por mês ou baixar os acórdãos para ler o inteiro teor. Se já tem uma lista de números de processo, pode consultar as partes e as movimentações em lote.

[Documentação](https://jtrecenti.github.io/juscraper/) · [Primeiros passos](https://jtrecenti.github.io/juscraper/primeiros-passos.html) · [Tribunais e exemplos](https://jtrecenti.github.io/juscraper/tribunais.html) · [Filtros por tribunal](https://jtrecenti.github.io/juscraper/filtros.html) · [Referência da API](https://jtrecenti.github.io/juscraper/reference/index.html)

## Instalação

O juscraper requer **Python 3.11 ou mais recente**. Recomendamos o [uv](https://docs.astral.sh/uv/) para criar o projeto e instalar o pacote.

```bash
uv init minha-pesquisa
cd minha-pesquisa
uv add juscraper
```

Se já usa o uv no projeto, basta `uv add juscraper`. Em um ambiente virtual ativo, use `uv pip install juscraper` ou `pip install juscraper`. Veja também como [instalar a versão de desenvolvimento e os pacotes opcionais](https://jtrecenti.github.io/juscraper/setup.html).

> **Prefira uma conexão residencial no Brasil.** Vários tribunais bloqueiam acessos do Google Colab, de servidores de nuvem e de IPs do exterior. Se a consulta falhar nesses ambientes, [teste na sua rede local](https://jtrecenti.github.io/juscraper/setup.html#onde-rodar).

## Da busca no TJSP à planilha

Vamos buscar acórdãos do Tribunal de Justiça de São Paulo sobre “golpe do Pix” com data de julgamento no primeiro trimestre de 2024. Para começar com uma página de resultados, salve o código em `pesquisa.py` na pasta do projeto e rode `uv run python pesquisa.py`.

```python
import juscraper as jus

tjsp = jus.scraper("tjsp")
filtros = {
    "pesquisa": "golpe do pix",
    "data_julgamento_inicio": "01/01/2024",
    "data_julgamento_fim": "31/03/2024",
}

acordaos = tjsp.cjsg(**filtros, paginas=1)
print(acordaos[["processo", "data_julgamento", "relator"]].head())
acordaos.to_csv("acordaos.csv", index=False)
```

O método `cjsg` consulta a jurisprudência de segundo grau e das turmas recursais (no TJSP, o Colégio Recursal), e a coluna `instancia` diz de qual das duas é cada decisão. Para buscar só no segundo grau, acrescente `turmas_recursais=False`. O `print` mostra o processo, a data de julgamento e o relator dos cinco primeiros acórdãos. O arquivo `acordaos.csv` guarda a primeira página inteira, com todas as colunas, inclusive a ementa, a comarca e o órgão julgador.

No TJSP, a busca usa o e-SAJ por padrão. Parte das decisões mais recentes só aparece no eproc. Para pesquisar nos dois sistemas, acrescente `fonte="ambos"` à chamada de `cjsg`. Nesse caso, `paginas=1` traz a primeira página de cada sistema.

### Contar os resultados e retomar uma coleta

Os próximos exemplos usam o mesmo `tjsp` e os mesmos `filtros`. Antes de baixar o trimestre inteiro, consulte o total de resultados que o portal informa para essa busca.

```python
total = tjsp.cjsg(**filtros, count_only=True)
print(total)
```

Sem `paginas=1`, o juscraper percorre todas as páginas. Com [`retomada`](https://jtrecenti.github.io/juscraper/api-conventions.html#coleta-retomavel-retomada), salva o progresso em uma pasta. Se a coleta parar, repita a chamada com os mesmos filtros e a mesma pasta para continuar de onde parou. Use uma pasta nova se mudar a busca.

```python
todos = tjsp.cjsg(**filtros, retomada="coletas/pix-2024-tri1")
todos.to_csv("acordaos-trimestre.csv", index=False)
```

### Baixar o inteiro teor em PDF

A ementa resume a decisão. Para ler a fundamentação, baixe os PDFs dos três primeiros acórdãos do e-SAJ. A tabela devolvida indica onde cada arquivo foi salvo ou por que o download falhou.

```python
pdfs = tjsp.baixar_acordaos(acordaos.head(3), diretorio="pdfs")
print(pdfs[["processo", "caminho_acordao", "motivo_falha"]])
```

### Consultar um processo pelo número

Use `cpopg` para consultar um processo de primeiro grau pelo número do CNJ. No TJSP, os dados básicos, as partes e as movimentações vêm em tabelas separadas. Você também pode passar uma lista de números.

```python
processo = tjsp.cpopg("1000149-71.2024.8.26.0346")
print(processo["basicos"][["processo", "classe", "assunto"]])
print(processo["movimentacoes"].head())
```

## Quais tribunais posso consultar?

Passe a sigla do tribunal a `jus.scraper()`. Por exemplo, `jus.scraper("tjms").cjpg("dano moral", paginas=1)` busca sentenças de primeiro grau em Mato Grosso do Sul.

<!-- tabela-cobertura:inicio | scripts/tabela_cobertura.py -->

| Consulta | Método | Tribunais |
| --- | --- | --- |
| Jurisprudência de 2º grau | `cjsg` | TSE, STM, TJAC, TJAL, TJAM, TJBA, TJCE, TJDFT, TJES, TJGO, TJMG, TJMS, TJMT, TJPA, TJPB, TJPE, TJPI, TJPR, TJRJ, TJRN, TJRO, TJRR, TJRS, TJSC, TJSP, TJTO, TRF2, TRF3, TRF4 |
| Julgados de 1º grau | `cjpg` | TJES, TJMG, TJMS, TJSP, TJTO, TRF4 |
| Processos de 1º grau pelo número | `cpopg` | TJAC, TJAL, TJAM, TJCE, TJMS, TJPE, TJSP, TRF1, TRF3, TRF5, TRF6 |
| Processos de 2º grau pelo número | `cposg` | TJAC, TJAL, TJAM, TJCE, TJMG, TJMS, TJSP, TRF1, TRF3 |

<!-- tabela-cobertura:fim -->

- No [STF](https://jtrecenti.github.io/juscraper/stf.html), use `contar_decisoes` e `listar_decisoes` para pesquisar jurisprudência (os acórdãos ou, com `base="decisoes"`, as monocráticas), `baixar_acordaos` para o PDF dos acórdãos, `consultar_processos` para o acompanhamento processual (partes, andamentos, decisões), `listar_audiencias` para as audiências públicas, e `listar_pecas` e `baixar_pecas` para as peças dos autos (petição inicial, decisões, manifestações). `listar_informativos` traz os julgados de todos os Informativos, `listar_estatisticas`, os números oficiais por ano, e `listar_noticias`, as notícias do portal.
- Na [Justiça Eleitoral](https://jtrecenti.github.io/juscraper/tribunais/tse.html), use `jus.scraper("tse")` para baixar o inteiro teor de decisões do TSE e dos TREs pelo código.
- No [TJSC](https://jtrecenti.github.io/juscraper/tribunais/tjsc.html), use `listar_diario` para buscar no texto do Diário da Justiça eletrônico, desde 2006.
- No [STM](https://jtrecenti.github.io/juscraper/tribunais/stm.html), você também pode consultar sessões de julgamento e pautas com `listar_sessoes` e `pautas`.

A [lista completa por tribunal](https://jtrecenti.github.io/juscraper/tribunais.html#o-que-cada-um-oferece) inclui os métodos de download. Cada tribunal tem uma página com exemplos de código e imagens do portal.

## Bases nacionais

As bases nacionais reúnem dados de vários tribunais. Para contar processos no DataJud, por exemplo, use `jus.scraper("datajud").contar_processos(tribunal="TJSP")`.

| Base | Identificador | O que consultar |
| --- | --- | --- |
| [DataJud](https://jtrecenti.github.io/juscraper/tribunais/datajud.html) | `"datajud"` | Dados processuais e contagens por tribunal, classe ou assunto |
| [CNJ](https://jtrecenti.github.io/juscraper/cnj.html) | `"cnj"` | A base do Justiça em Números (casos novos, pendentes, magistrados, servidores e despesa por tribunal e ano, desde 2009) e os atos normativos do CNJ, como as resoluções |
| [Comunica CNJ](https://jtrecenti.github.io/juscraper/tribunais/comunica_cnj.html) | `"comunica_cnj"` | Intimações e outras comunicações processuais |
| [Falcão](https://jtrecenti.github.io/juscraper/tribunais/falcao.html) | `"falcao"` | Jurisprudência da Justiça do Trabalho, no TST e nos TRTs |
| [Jus.br](https://jtrecenti.github.io/juscraper/tribunais/jusbr.html) | `"jusbr"` | Processos pelo número do CNJ e documentos dos autos |
| [PDPJ](https://jtrecenti.github.io/juscraper/tribunais/pdpj.html) | `"pdpj"` | Pesquisa de processos por filtros, partes, movimentações e documentos |

As consultas no Jus.br e na PDPJ exigem [login com a sua conta gov.br](https://jtrecenti.github.io/juscraper/setup.html#login-no-jusbr-e-no-pdpj). O acesso depende do seu perfil.

## Antes de analisar ou publicar

Alguns portais [ignoram filtros, repetem decisões ou omitem resultados](https://jtrecenti.github.io/juscraper/condutas-dos-sistemas.html) sem avisar. Confira uma amostra no portal e registre a fonte, os filtros e a data da coleta. As [convenções da API](https://jtrecenti.github.io/juscraper/api-conventions.html) explicam como guardar as respostas originais, retomar coletas e identificar falhas por linha.

Decisões públicas podem conter CPF, endereços e informações de saúde. Colete só o necessário, mantenha os arquivos brutos fora de repositórios públicos e anonimize ou agregue os dados antes de publicar. Documentos sigilosos continuam restritos depois do download. Leia o [guia de uso responsável](https://jtrecenti.github.io/juscraper/uso-responsavel.html).

## Como contribuir

Consulte o [guia de contribuição](https://github.com/jtrecenti/juscraper/blob/main/CONTRIBUTING.md) e o [código de conduta](https://github.com/jtrecenti/juscraper/blob/main/CONDUCT.md).

<!-- contribuidores:inicio -->
### Contribuidores

**Mantenedores**: [`jtrecenti`](https://github.com/jtrecenti), [`bdcdo`](https://github.com/bdcdo).

**Contribuidores**: [`biabrajal`](https://github.com/biabrajal), [`thaislimaf`](https://github.com/thaislimaf), [`tiagoft`](https://github.com/tiagoft), [`vihumelo`](https://github.com/vihumelo), [`VitorCabralll`](https://github.com/VitorCabralll), [`DeLuca92`](https://github.com/DeLuca92), [`Drfabiano`](https://github.com/Drfabiano), [`jacqueleite`](https://github.com/jacqueleite), [`LuizPF42`](https://github.com/LuizPF42).

<!-- contribuidores:fim -->

## Licença

Criado por Julio Trecenti e distribuído sob a [licença MIT](https://github.com/jtrecenti/juscraper/blob/main/LICENSE).
