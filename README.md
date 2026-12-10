# juscraper

[![PyPI version](https://badge.fury.io/py/juscraper.svg)](https://badge.fury.io/py/juscraper)
[![Python 3.11.5+](https://img.shields.io/badge/python-3.11.5+-blue.svg)](https://www.python.org/downloads/)
[![Testes](https://github.com/jtrecenti/juscraper/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/jtrecenti/juscraper/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Documentation](https://img.shields.io/badge/docs-available-brightgreen.svg)](https://jtrecenti.github.io/juscraper/)

Raspador de tribunais e outros sistemas relacionados ao poder judiciário brasileiro. Coleta jurisprudência, processos e documentos de tribunais superiores, estaduais e federais e de agregadores nacionais, e devolve os dados em tabelas do pandas.

## Instalação

### Com uv (recomendado)

O [uv](https://docs.astral.sh/uv/) instala o juscraper e as dependências em poucos segundos, bem mais rápido que o `pip`.

```bash
uv add juscraper           # em um projeto gerenciado pelo uv
uv pip install juscraper   # em um ambiente virtual já existente
```

### Com pip

```bash
pip install juscraper
```

### Versão de desenvolvimento

Para instalar a versão mais recente do repositório:

```bash
pip install git+https://github.com/jtrecenti/juscraper.git
```

Alguns tribunais precisam de dependências opcionais, e o JusBR e o PDPJ, de login no gov.br. O que instalar em cada caso está em [Setup and access](https://jtrecenti.github.io/juscraper/setup.html), na documentação.

## Exemplo rápido

```python
import juscraper as jus

tjsp = jus.scraper("tjsp")

# Jurisprudência de 2º grau: primeira página de resultados
dados = tjsp.cjsg("golpe do pix", paginas=1)
print(f"Encontrados {len(dados)} resultados")

dados.head()
```

## Cobertura

A maior parte dos tribunais implementa alguns dos métodos abaixo; as tabelas desta seção dizem quais cada tribunal e agregador tem (o STF, por exemplo, tem `listar_decisoes` e `contar_decisoes` no lugar deles):

- `.cpopg()`: consulta de processos originários do primeiro grau
- `.cposg()`: consulta de processos originários do segundo grau
- `.cjsg()`: consulta de jurisprudência de segundo grau
- `.cjpg()`: consulta de julgados de primeiro grau

O que cada método recebe e devolve está em [Main methods](https://jtrecenti.github.io/juscraper/api-conventions.html#main-methods), nas convenções da API.

<!-- tabela-cobertura:inicio | scripts/tabela_cobertura.py -->

### Tribunais Disponíveis

| Tribunal | Funcionalidades Disponíveis |
|----------|-----------------------------|
| STF      | contar_decisoes, listar_decisoes |
| TSE      | baixar_inteiro_teor, baixar_inteiros_teores |
| STM      | cjsg, baixar_inteiro_teor, baixar_inteiros_teores, baixar_modais, listar_processos, listar_sessoes, movimentacoes, pautas |
| TJAC     | cjsg, baixar_acordao_por_processo, baixar_acordaos_por_processo |
| TJAL     | cjsg |
| TJAM     | cjsg |
| TJAP     | cjsg ⚠️ |
| TJBA     | cjsg |
| TJCE     | cjsg, baixar_acordao, baixar_acordaos |
| TJDFT    | cjsg |
| TJES     | cjsg, cjpg |
| TJMG     | cposg, cjsg |
| TJMS     | cjsg, cjpg, baixar_acordao, baixar_acordaos, baixar_sentenca, baixar_sentencas |
| TJMT     | cjsg |
| TJPA     | cjsg |
| TJPB     | cjsg |
| TJPE     | cpopg, cjsg |
| TJPI     | cjsg |
| TJPR     | cjsg |
| TJRJ     | cjsg |
| TJRN     | cjsg |
| TJRO     | cjsg |
| TJRR     | cjsg |
| TJRS     | cjsg |
| TJSC     | cjsg |
| TJSP     | cpopg, cposg, cjsg, cjpg, baixar_acordao, baixar_acordao_por_processo, baixar_acordaos, baixar_acordaos_por_processo, baixar_sentenca, baixar_sentencas |
| TJTO     | cjsg, cjpg, cjsg_ementa |
| TRF1     | cpopg, cposg |
| TRF3     | cpopg, cposg, cjsg |
| TRF5     | cpopg |
| TRF6     | cpopg |

### Agregadores Disponíveis

| Nome        | Funcionalidades Disponíveis |
|-------------|-----------------------------|
| ComunicaCNJ | listar_comunicacoes |
| Datajud     | contar_processos, listar_processos |
| Falcao      | listar_decisoes |
| JusBR       | cpopg, download_documents |
| PDPJ        | cpopg, contar, documentos, download_documents, existe, movimentos, partes, pesquisa |

<!-- tabela-cobertura:fim -->

Os agregadores: o DataJud é a API pública de metadados processuais do CNJ; o ComunicaCNJ, a API de comunicações processuais do CNJ; o Falcão, a jurisprudência nacional da Justiça do Trabalho (TST e TRTs); o JusBR e o PDPJ, a consulta processual da Plataforma Digital do Poder Judiciário, que exige [login no gov.br](https://jtrecenti.github.io/juscraper/setup.html#jusbr-and-pdpj-authentication).

Alguns portais bloqueiam o acesso automatizado. O relato completo de cada caso, com as exceções que o raspador levanta, está em [Blocked portals](https://jtrecenti.github.io/juscraper/setup.html#blocked-portals).

> ⚠️ **TJAP — `cjsg` indisponível:** a busca de jurisprudência exige um CAPTCHA (Cloudflare Turnstile) que o raspador não resolve, e o `cjsg` levanta um erro com a explicação. Ver [issue #279](https://github.com/jtrecenti/juscraper/issues/279).

> ⚠️ **TJGO — sem raspador:** desde 12/11/2026 a busca de jurisprudência exige um CAPTCHA (Cloudflare Turnstile) que pede o clique de uma pessoa e, sem ele, volta vazia, sem mensagem de erro. O raspador foi retirado, e `jus.scraper("tjgo")` levanta um erro com a explicação. Ver [issue #436](https://github.com/jtrecenti/juscraper/issues/436).

> ⚠️ **TSE — sem busca de jurisprudência:** a busca exige um CAPTCHA que o raspador não resolve. O raspador baixa o inteiro teor de decisões do TSE e dos TREs pelo código de cada uma, e os catálogos do formulário de busca. Ver [issue #378](https://github.com/jtrecenti/juscraper/issues/378).

> ⚠️ **TJSE — sem raspador:** a busca de jurisprudência exige um CAPTCHA (Cloudflare Turnstile) que pede o clique de uma pessoa, e não há outra rota pública de busca. `jus.scraper("tjse")` levanta um erro com a explicação. Ver [issue #376](https://github.com/jtrecenti/juscraper/issues/376).

> ⚠️ **TJMA — sem raspador:** a busca de jurisprudência exige um captcha de texto e um reCAPTCHA v2, os dois validados no servidor, e `jus.scraper("tjma")` levanta um erro com a explicação. Ver [issue #375](https://github.com/jtrecenti/juscraper/issues/375).

> ⚠️ **TRF2 — sem raspador:** a consulta processual pública do eproc exige um CAPTCHA (Cloudflare Turnstile) que pede o clique de uma pessoa, e `jus.scraper("trf2")` levanta um erro com a explicação. Ver [issue #373](https://github.com/jtrecenti/juscraper/issues/373).

> ⚠️ **TRF4 — sem raspador:** a consulta processual unificada exige um CAPTCHA (Cloudflare Turnstile) que pede o clique de uma pessoa, e a do eproc está desativada; `jus.scraper("trf4")` levanta um erro com a explicação. Ver [issue #374](https://github.com/jtrecenti/juscraper/issues/374).

> ⚠️ **TJBA — sem `cpopg`:** a consulta pública do PJe de 1º grau exige um captcha de arrastar (Tencent) validado no servidor, e o `cpopg` levanta um erro com a explicação; o `cjsg` funciona. Ver [issue #370](https://github.com/jtrecenti/juscraper/issues/370).

> ⚠️ **STM — bloqueio por IP:** o portal de jurisprudência recusou todos os pedidos de um IP de datacenter fora do Brasil (sonda de 16/11/2026), e o raspador levanta `BotChallengeBlockedError` ou encerra o lote com o motivo `bloqueio_anti_bot`; tente outra conexão, como uma residencial no Brasil. As sessões de julgamento e as pautas (`listar_sessoes` e `pautas`) não passam por esse bloqueio.

## Diferenciais

- **Dados brutos sob controle:** cada método principal se divide em `*_download`, que baixa as respostas do portal, e `*_parse`, que as lê; chamando os dois passos, o HTML ou o JSON original fica guardado ([Download and parse in two steps](https://jtrecenti.github.io/juscraper/api-conventions.html#download-and-parse-in-two-steps)).
- **Coleta longa que retoma de onde parou:** cada página lida pode ser gravada numa pasta, e repetir a chamada baixa só o que falta ([Resumable collection](https://jtrecenti.github.io/juscraper/api-conventions.html#resumable-collection-retomada)).
- **Falhas à vista:** o processo ou documento que falha (não encontrado, bloqueio, resposta inválida) fica na tabela com o motivo, em vez de sumir do resultado ([Per-row failures](https://jtrecenti.github.io/juscraper/api-conventions.html#per-row-failures)).

## Restrições

Por ser um pacote bastante complexo e também nichado, adotamos algumas restrições sobre o escopo do pacote para que seja simples de usar.

- O pacote não utiliza paralelização, ou seja, se o usuário tiver interesse em realizar requisições em paralelo, deverá desenvolver as adaptações necessárias.
- O pacote não possui absolutamente todas as funcionalidades que os tribunais permitem. Se o usuário tiver interesse em consultar processos em mais tribunais, deverá desenvolver os raspadores.

## Documentação

A documentação completa, em inglês, está em <https://jtrecenti.github.io/juscraper/>:

- [Referência da API](https://jtrecenti.github.io/juscraper/reference/): cada raspador, com os parâmetros de cada método;
- [API conventions](https://jtrecenti.github.io/juscraper/api-conventions.html): nomes de parâmetros, datas, paginação, coleta retomável, falhas por linha e guia de migração;
- [Setup and access](https://jtrecenti.github.io/juscraper/setup.html): dependências opcionais, login no gov.br e portais bloqueados;
- [STF collection and checkpoints](https://jtrecenti.github.io/juscraper/stf.html): coleta integral do STF;
- [O que os sistemas fazem sem avisar](https://jtrecenti.github.io/juscraper/condutas-dos-sistemas.html): dados incompletos, trocados ou fora do filtro que os portais entregam sem erro;
- notebooks de exemplo por tribunal e agregador, na seção "Exemplos" da barra lateral do site.

## Contribuição

Interessado em contribuir? O guia de contribuição, com o ambiente de desenvolvimento, os testes e as regras de cada área, está no [CONTRIBUTING.md](https://github.com/jtrecenti/juscraper/blob/main/CONTRIBUTING.md). Este projeto segue um [Código de Conduta](https://github.com/jtrecenti/juscraper/blob/main/CONDUCT.md); ao contribuir, você concorda em respeitá-lo.

## Licença

`juscraper` foi criado por Julio Trecenti. Está licenciado sob os termos da licença MIT.
