# juscraper

[![PyPI version](https://badge.fury.io/py/juscraper.svg)](https://badge.fury.io/py/juscraper)
[![Python 3.11.5+](https://img.shields.io/badge/python-3.11.5+-blue.svg)](https://www.python.org/downloads/)
[![Testes](https://github.com/jtrecenti/juscraper/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/jtrecenti/juscraper/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Documentation](https://img.shields.io/badge/docs-available-brightgreen.svg)](https://jtrecenti.github.io/juscraper/)

Raspador de tribunais e outros sistemas relacionados ao poder judiciário brasileiro.

## 📦 Instalação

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

### Versão de Desenvolvimento

Para instalar a versão mais recente do repositório:

```bash
pip install git+https://github.com/jtrecenti/juscraper.git
```

## 🚀 Exemplo Rápido

```python
import juscraper as jus

# Criar scraper para o TJSP
tjsp = jus.scraper('tjsp')

# Buscar jurisprudência
dados = tjsp.cjpg('golpe do pix', paginas=range(1, 4))
print(f"Encontrados {len(dados)} resultados")

# Visualizar primeiros resultados
dados.head()
```

## 📊 Implementações

<!-- tabela-cobertura:inicio | scripts/tabela_cobertura.py -->

### Tribunais Disponíveis

| Tribunal | Funcionalidades Disponíveis |
|----------|-----------------------------|
| STF      | contar_decisoes, listar_decisoes |
| TSE      | baixar_inteiro_teor, baixar_inteiros_teores |
| STM      | cjsg, baixar_inteiro_teor, baixar_inteiros_teores, baixar_modais, listar_processos, listar_sessoes, movimentacoes, pautas |
| TJAC     | cpopg, cjsg, baixar_acordao_por_processo, baixar_acordaos_por_processo |
| TJAL     | cpopg, cjsg |
| TJAM     | cpopg, cjsg |
| TJAP     | cjsg ⚠️ |
| TJBA     | cjsg |
| TJCE     | cpopg, cjsg, baixar_acordao, baixar_acordaos |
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

> ⚠️ **TJAP — `cjsg` indisponível:** desde ~2026 a busca de jurisprudência do TJAP (plataforma Tucujuris) passou a exigir um CAPTCHA [Cloudflare Turnstile](https://www.cloudflare.com/products/turnstile/), validado no servidor. Como o raspador faz requisições HTTP puras (sem navegador), não há como gerar o token e o backend responde `"A verificação de segurança falhou"`. Nesse caso `cjsg` levanta `TJAPSecurityCheckError` com a explicação, em vez de retornar vazio silenciosamente. Não há solução pela API pública. Ver [issue #279](https://github.com/jtrecenti/juscraper/issues/279).

> ⚠️ **TJGO — sem raspador:** desde 12/11/2026 (Projudi 3.194.1), a [busca de jurisprudência do TJGO](https://projudi.tjgo.jus.br/ConsultaJurisprudencia) só traz resultados numa sessão que passou pelo [Cloudflare Turnstile](https://www.cloudflare.com/products/turnstile/), validado no servidor. Sem ela, o portal devolve toda busca vazia (HTTP 200), igual a uma busca que de fato não encontrou nada. O desafio pede o clique de uma pessoa, e a Cloudflare recusa o clique num navegador controlado por automação (revalidado em 10/12/2026). O juscraper não resolve captcha interativo nem usa serviços pagos de resolução, e o raspador do TJGO foi retirado: `jus.scraper("tjgo")` levanta `ValueError` com essa explicação. Diagnóstico em [`docs/captcha/tjgo_captcha.md`](https://github.com/jtrecenti/juscraper/blob/main/docs/captcha/tjgo_captcha.md); ver [issue #436](https://github.com/jtrecenti/juscraper/issues/436).

> ⚠️ **TSE — sem busca de jurisprudência:** a pesquisa do [portal de jurisprudência do TSE](https://jurisprudencia.tse.jus.br/) exige um token de CAPTCHA validado no servidor, que o raspador, por fazer requisições HTTP puras (sem navegador), não tem como gerar; sem ele, a API responde `"Falha na verificação antirrobô."` (sonda de 16/11/2026). O raspador cobre o que o portal entrega sem CAPTCHA: `baixar_inteiro_teor(codigo_decisao)`, que baixa o PDF de uma decisão pelo código dela, `baixar_inteiros_teores(codigos_decisao)`, que faz o mesmo para vários códigos, e os catálogos do formulário (`listar_classes`, `listar_relatores`, `listar_eleicoes` e `listar_normas`). O portal dos TREs usa os mesmos serviços, com o mesmo CAPTCHA na busca: o inteiro teor de uma decisão de TRE baixa pelo código dela, e os catálogos aceitam `tribunal="tre-sp"` (ou `"tres"`, os 27 juntos). `cjsg` levanta `NotImplementedError` com essa explicação. Ver [issue #378](https://github.com/jtrecenti/juscraper/issues/378).

> ⚠️ **TJSE — sem raspador:** a [busca de jurisprudência do TJSE](https://www.tjse.jus.br/Dgorg/paginas/jurisprudencia/consultarJurisprudencia.tjse) exige um token [Cloudflare Turnstile](https://www.cloudflare.com/products/turnstile/), validado no servidor. Sem ele, o portal responde `"Captcha inválido"` (HTTP 200) a qualquer busca, e não há outra rota pública de busca. O desafio pede o clique de uma pessoa ("Confirme que é humano") mesmo num Chrome com janela controlado por automação, então nem um navegador resolveria (revalidado em 10/12/2026). O juscraper não usa serviços pagos de resolução de captcha. `jus.scraper("tjse")` levanta `ValueError` com essa explicação. Diagnóstico completo, com o script de reprodução, em [`docs/captcha/tjse_captcha.md`](https://github.com/jtrecenti/juscraper/blob/main/docs/captcha/tjse_captcha.md); ver [issue #376](https://github.com/jtrecenti/juscraper/issues/376).

> ⚠️ **STM — bloqueio por IP:** o [portal de jurisprudência do STM](https://jurisprudencia.stm.jus.br/) fica atrás de um WAF que recusou todos os pedidos de um IP de datacenter fora do Brasil, com uma página "Request Rejected" em HTTP 200 (sonda de 16/11/2026). Nesse caso `cjsg`, `listar_processos` e `baixar_inteiro_teor` levantam `BotChallengeBlockedError`, e `baixar_modais`, `movimentacoes` e `baixar_inteiros_teores` encerram o lote com `motivo_falha="bloqueio_anti_bot"` (com `retomada=`, levanta `ColetaParcialError`); tente de outra conexão, como uma residencial no Brasil. As sessões de julgamento e as pautas (`listar_sessoes`, `pautas`) vêm do eproc de 2º grau, que não fica atrás desse WAF.

#### Autenticação no JusBR e no PDPJ

JusBR e PDPJ usam o mesmo token JWT do SSO do PJe. Com o extra `govbr`, `auth_govbr()` abre o Google Chrome, o Chromium ou o Microsoft Edge instalado na máquina, num perfil temporário, no portal de serviços do PDPJ; a pessoa faz o login no gov.br, o token é capturado e a janela fecha sozinha:

```bash
pip install 'juscraper[govbr]'
```

```python
import juscraper as jus

jusbr = jus.scraper("jusbr")
jusbr.auth_govbr()
```

O token fica em `~/.config/juscraper/pdpj_token.json` (ou em `$XDG_CONFIG_HOME/juscraper/`), legível só pelo dono do arquivo, e as próximas instâncias do JusBR e do PDPJ o carregam sem novo login. Quando o portal entrega refresh token, o access token é renovado sozinho antes de vencer. Se o navegador não for encontrado, informe o executável em `auth_govbr(navegador=...)`. O login exige navegador com janela e não roda no Google Colab nem em CI; nesses ambientes, passe o token em `auth(token)` ou na variável de ambiente `PDPJ_JWT` (o JusBR também aceita `JUSBR_JWT`).

No JusBR, `auth_firefox()` aproveita a sessão do SSO já aberta no Firefox e exige o extra `firefox` (`pip install 'juscraper[firefox]'`).

### Notebooks de Exemplo

> [!WARNING]
> **Ambiente de execução:** estes notebooks fazem requisições reais a serviços externos e não têm compatibilidade garantida com o Google Colab. Tribunais podem bloquear ou limitar IPs compartilhados de provedores de nuvem e datacenters, mesmo quando a mesma consulta funciona em uma conexão local. Alguns exemplos também dependem de CAPTCHA, tokens de acesso ou dependências opcionais. A execução local no Jupyter é o ambiente de referência do projeto; uma falha de conexão no Colab não indica, por si só, uma regressão do `juscraper`.

- [Exemplo TJAC](docs/notebooks/tjac.ipynb)
- [Exemplo TJAL](docs/notebooks/tjal.ipynb)
- [Exemplo TJAM](docs/notebooks/tjam.ipynb)
- [Exemplo TJAP](docs/notebooks/tjap.ipynb)
- [Exemplo TJBA](docs/notebooks/tjba.ipynb)
- [Exemplo TJCE](docs/notebooks/tjce.ipynb)
- [Exemplo TJDFT](docs/notebooks/tjdft.ipynb)
- [Exemplo TJES](docs/notebooks/tjes.ipynb)
- [Exemplo TJMG](docs/notebooks/tjmg.ipynb)
- [Exemplo TJMS](docs/notebooks/tjms.ipynb)
- [Exemplo TJMT](docs/notebooks/tjmt.ipynb)
- [Exemplo TJPA](docs/notebooks/tjpa.ipynb)
- [Exemplo TJPB](docs/notebooks/tjpb.ipynb)
- [Exemplo TJPE](docs/notebooks/tjpe.ipynb)
- [Exemplo TJPI](docs/notebooks/tjpi.ipynb)
- [Exemplo TJPR](docs/notebooks/tjpr.ipynb)
- [Exemplo TJRJ](docs/notebooks/tjrj.ipynb)
- [Exemplo TJRN](docs/notebooks/tjrn.ipynb)
- [Exemplo TJRO](docs/notebooks/tjro.ipynb)
- [Exemplo TJRR](docs/notebooks/tjrr.ipynb)
- [Exemplo TJRS](docs/notebooks/tjrs.ipynb)
- [Exemplo TJSC](docs/notebooks/tjsc.ipynb)
- [Exemplo TJSP](docs/notebooks/tjsp.ipynb)
- [Exemplo TJTO](docs/notebooks/tjto.ipynb)
- [Exemplo TRF3](docs/notebooks/trf3.ipynb)
- [Exemplo TRF5](docs/notebooks/trf5.ipynb)
- [Exemplo TRF6](docs/notebooks/trf6.ipynb)
- [Exemplo TSE](docs/notebooks/tse.ipynb)
- [Exemplo STM](docs/notebooks/stm.ipynb)
- [Exemplo Datajud](docs/notebooks/datajud.ipynb)
- [Exemplo Falcao](docs/notebooks/falcao.ipynb)
- [Exemplo JusBR](docs/notebooks/jusbr.ipynb)
- [Exemplo PDPJ](docs/notebooks/pdpj.ipynb)

## Detalhes

O pacote foi pensado para atender a requisitos básicos de consulta de dados de processos judiciais em alguns tribunais.

A maior parte dos tribunais implementa alguns dos métodos abaixo; as tabelas da seção Implementações dizem quais cada tribunal e agregador tem (o STF, por exemplo, tem `listar_decisoes` e `contar_decisoes` no lugar deles):

- `.cpopg()`: consulta de processos originários do primeiro grau
- `.cposg()`: consulta de processos originários do segundo grau
- `.cjsg()`: consulta de jurisprudência de segundo grau
- `.cjpg()`: consulta de julgados de primeiro grau

Os métodos `.cpopg()` e `.cposg()` recebem como *input* um número de processo no padrão CNJ (NNNNNNN-DD.AAAA.J.TT.OOOO), com ou sem separadores, e retorna um `dict` com tabelas dos elementos do processo (dados básicos, partes, movimentações, entre outros específicos por tribunal).

O método `.cjsg()` recebe como *input* parâmetros de busca de jurisprudência (que variam por tribunal) e retorna uma tabela com os resultados da consulta. Boa parte dos tribunais apresentam limites de paginação ao realizar buscas muito gerais (i.e. que retornam muitos resultados). Nesses casos, o método dará um aviso ao usuário com o número total de resultados, confirmando se deseja mesmo baixar todos os resultados.

### Controle de arquivos

Caso o usuário queira controlar o armazenamento dos arquivos brutos dos processos, deverá implementar as seguintes funções:

- `.cpopg_download()`: baixa o arquivo bruto da consulta de processos originários do primeiro grau, retornando o caminho do arquivo baixado.
- `.cpopg_parse()`: lê e processa um arquivo bruto ou arquivos dentro de uma pasta resultantes da consulta de processos, retornando o `dict` com tabelas dos elementos do processo, como na função `.cpopg()`.

O mesmo se aplica para as funções `.cposg_download()` e `.cposg_parse()`.

Observação: Em alguns tribunais ou situações específicas, a consulta a um processo pode gerar vários arquivos brutos. Por esse motivo, toda consulta cria uma pasta com o número do processo e, dentro dessa pasta, cria os arquivos correspondentes ao download.

Para a função `.cjsg()`, uma consulta pode resultar

### Diferenciais do `juscraper`

- Controle sobre arquivos brutos: o pacote fornece uma interface para baixar e armazenar arquivos brutos (HTML e JSON, por exemplo) dos processos. Por padrão, no entanto, esses arquivos brutos são descartados assim que os dados são processados, com exceção dos arquivos que apresentaram algum problema na leitura.

### Restrições

Por ser um pacote bastante complexo e também nichado, adotamos algumas restrições sobre o escopo do pacote para que seja simples de usar.

- O pacote não utiliza paralelização, ou seja, se o usuário tiver interesse em realizar requisições em paralelo, deverá desenvolver as adaptações necessárias.
- O pacote não possui absolutamente todas as funcionalidades que os tribunais permitem. Se o usuário tiver interesse em consultar processos em mais tribunais, deverá desenvolver os raspadores.

### Por que não um `juscraper` no R?

O pacote `juscraper` foi criado em python inicialmente com o propósito de ser usado em aulas de Ciência de Dados no Direito do Insper. Portanto, não houve incentivo nem fôlego para criar uma alternativa em R.

Já existem soluções usando o R para esses raspadores, como os pacotes `tjsp` e `stj`, mas a comunidade convergiu para soluções em python, que atualmente são mais populares.

### Observação sobre o parâmetro `paginas`

O parâmetro `paginas` é **1-based** em todos os scrapers. Ao utilizar as funções de download, `range(1, n+1)` faz o download das páginas 1 até n, ou seja, `range(1, 4)` baixa as páginas 1, 2 e 3. Onde suportado, passar um inteiro (ex: `paginas=3`) é equivalente a `range(1, 4)`.

Exemplo de uso:

```python
scraper.cjsg_download(pesquisa="dano moral", paginas=range(1, 6))  # Baixa as páginas 1 a 5
scraper.cjpg_download(pesquisa="contrato", paginas=range(1, 3))    # Baixa as páginas 1 e 2
```

## Instalação em desenvolvimento

Para instalar o pacote em modo desenvolvimento, siga os passos abaixo:

```bash
# Clone o repositório (caso ainda não tenha feito)
$ git clone https://github.com/jtrecenti/juscraper.git
$ cd juscraper

# Instale as dependências e o pacote em modo editável
$ uv pip install -e .
```

## Contribuição

Interessado em contribuir? Verifique as diretrizes de contribuição. Por favor, note que este projeto é lançado com um Código de Conduta. Ao contribuir para este projeto, você concorda em obedecer às suas termos.

## Licença

`juscraper` foi criado por Julio Trecenti. Está licenciado sob os termos da licença MIT.

## Créditos

`juscraper` foi criado com [`cookiecutter`](https://cookiecutter.readthedocs.io/en/latest/) e o [template](https://github.com/py-pkgs/py-pkgs-cookiecutter) `py-pkgs-cookiecutter`.
