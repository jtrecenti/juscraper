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

> ⚠️ **TJAP — `cjsg` indisponível:** desde ~2026 a busca de jurisprudência do TJAP (plataforma Tucujuris) passou a exigir um CAPTCHA [Cloudflare Turnstile](https://www.cloudflare.com/products/turnstile/), validado no servidor. Como o raspador faz requisições HTTP puras (sem navegador), não há como gerar o token e o backend responde `"A verificação de segurança falhou"`. Nesse caso `cjsg` levanta `TJAPSecurityCheckError` com a explicação, em vez de retornar vazio silenciosamente. Não há solução pela API pública. Ver [issue #279](https://github.com/jtrecenti/juscraper/issues/279).

> ⚠️ **TJGO — sem raspador:** desde 12/11/2026 (Projudi 3.194.1), a [busca de jurisprudência do TJGO](https://projudi.tjgo.jus.br/ConsultaJurisprudencia) só traz resultados numa sessão que passou pelo [Cloudflare Turnstile](https://www.cloudflare.com/products/turnstile/), validado no servidor. Sem ela, o portal devolve toda busca vazia (HTTP 200), igual a uma busca que de fato não encontrou nada. O desafio pede o clique de uma pessoa, e a Cloudflare recusa o clique num navegador controlado por automação (revalidado em 10/12/2026). O juscraper não resolve captcha interativo nem usa serviços pagos de resolução, e o raspador do TJGO foi retirado: `jus.scraper("tjgo")` levanta `ValueError` com essa explicação. Diagnóstico em [`docs/captcha/tjgo_captcha.md`](https://github.com/jtrecenti/juscraper/blob/main/docs/captcha/tjgo_captcha.md); ver [issue #436](https://github.com/jtrecenti/juscraper/issues/436).

> ⚠️ **TSE — sem busca de jurisprudência:** a pesquisa do [portal de jurisprudência do TSE](https://jurisprudencia.tse.jus.br/) exige um token de CAPTCHA validado no servidor, que o raspador, por fazer requisições HTTP puras (sem navegador), não tem como gerar; sem ele, a API responde `"Falha na verificação antirrobô."` (sonda de 16/11/2026). O raspador cobre o que o portal entrega sem CAPTCHA: `baixar_inteiro_teor(codigo_decisao)`, que baixa o PDF de uma decisão pelo código dela, `baixar_inteiros_teores(codigos_decisao)`, que faz o mesmo para vários códigos, e os catálogos do formulário (`listar_classes`, `listar_relatores`, `listar_eleicoes` e `listar_normas`). O portal dos TREs usa os mesmos serviços, com o mesmo CAPTCHA na busca: o inteiro teor de uma decisão de TRE baixa pelo código dela, e os catálogos aceitam `tribunal="tre-sp"` (ou `"tres"`, os 27 juntos). `cjsg` levanta `NotImplementedError` com essa explicação. Ver [issue #378](https://github.com/jtrecenti/juscraper/issues/378).

> ⚠️ **TJSE — sem raspador:** a [busca de jurisprudência do TJSE](https://www.tjse.jus.br/Dgorg/paginas/jurisprudencia/consultarJurisprudencia.tjse) exige um token [Cloudflare Turnstile](https://www.cloudflare.com/products/turnstile/), validado no servidor. Sem ele, o portal responde `"Captcha inválido"` (HTTP 200) a qualquer busca, e não há outra rota pública de busca. O desafio pede o clique de uma pessoa ("Confirme que é humano") mesmo num Chrome com janela controlado por automação, então nem um navegador resolveria (revalidado em 10/12/2026). O juscraper não usa serviços pagos de resolução de captcha. `jus.scraper("tjse")` levanta `ValueError` com essa explicação. Diagnóstico completo, com o script de reprodução, em [`docs/captcha/tjse_captcha.md`](https://github.com/jtrecenti/juscraper/blob/main/docs/captcha/tjse_captcha.md); ver [issue #376](https://github.com/jtrecenti/juscraper/issues/376).

> ⚠️ **STM — bloqueio por IP:** o [portal de jurisprudência do STM](https://jurisprudencia.stm.jus.br/) fica atrás de um WAF que recusou todos os pedidos de um IP de datacenter fora do Brasil, com uma página "Request Rejected" em HTTP 200 (sonda de 16/11/2026). Nesse caso `cjsg`, `listar_processos` e `baixar_inteiro_teor` levantam `BotChallengeBlockedError`, e `baixar_modais`, `movimentacoes` e `baixar_inteiros_teores` encerram o lote com `motivo_falha="bloqueio_anti_bot"` (com `retomada=`, levanta `ColetaParcialError`); tente de outra conexão, como uma residencial no Brasil. As sessões de julgamento e as pautas (`listar_sessoes`, `pautas`) vêm do eproc de 2º grau, que não fica atrás desse WAF.

<!-- status:inicio -->
## Implementações e status

Status observado no cenário informado, sem garantia de disponibilidade atual. Sem evidência ou após 30 dias, o estado passa a não verificado na próxima geração. A data limite permanece visível entre atualizações. O último relato de falha continua abaixo.

Tabelas geradas em 2026-12-10.

[Critérios e atualização](https://github.com/jtrecenti/juscraper/blob/main/CONTRIBUTING.md#status-dos-raspadores)

### Tribunais

| Fonte | Endpoint | Estado | Verificação | Válido até |
|---|---|---|---|---|
| STF | `listar_decisoes` | Não verificado (último: Funcionando) | 2026-10-03 | 2026-11-02 |
| STF | `contar_decisoes` | Não verificado (último: Funcionando) | 2026-10-03 | 2026-11-02 |
| STM | `cjsg` | Não verificado | - | - |
| STM | `listar_processos` | Não verificado | - | - |
| STM | `movimentacoes` | Não verificado | - | - |
| STM | `baixar_modais` | Não verificado | - | - |
| STM | `listar_sessoes` | Não verificado | - | - |
| STM | `pautas` | Não verificado | - | - |
| STM | `baixar_inteiro_teor` | Não verificado | - | - |
| STM | `baixar_inteiros_teores` | Não verificado | - | - |
| TJAC | `cjsg` | Não verificado (último: Funcionando) | 2026-10-03 | 2026-11-02 |
| TJAC | `baixar_acordao_por_processo` | Não verificado | - | - |
| TJAC | `baixar_acordaos_por_processo` | Não verificado | - | - |
| TJAL | `cjsg` | Não verificado (último: Funcionando) | 2026-10-03 | 2026-11-02 |
| TJAM | `cjsg` | Não verificado (último: Funcionando) | 2026-10-03 | 2026-11-02 |
| TJAP | `cjsg` | Não verificado (último: Indisponível) | 2026-10-03 | 2026-11-02 |
| TJBA | `cjsg` | Não verificado (último: Funcionando) | 2026-10-03 | 2026-11-02 |
| TJCE | `cjsg` | Não verificado (último: Funcionando) | 2026-10-03 | 2026-11-02 |
| TJCE | `baixar_acordao` | Não verificado | - | - |
| TJCE | `baixar_acordaos` | Não verificado | - | - |
| TJDFT | `cjsg` | Não verificado (último: Funcionando) | 2026-10-03 | 2026-11-02 |
| TJES | `cjsg` | Não verificado (último: Funcionando) | 2026-10-03 | 2026-11-02 |
| TJES | `cjpg` | Não verificado (último: Degradado) | 2026-10-03 | 2026-11-02 |
| TJMG | `cjsg` | Não verificado (último: Funcionando) | 2026-10-03 | 2026-11-02 |
| TJMG | `cposg` | Não verificado (último: Funcionando) | 2026-10-03 | 2026-11-02 |
| TJMS | `cjsg` | Não verificado (último: Funcionando) | 2026-10-03 | 2026-11-02 |
| TJMS | `cjpg` | Não verificado | - | - |
| TJMS | `baixar_acordao` | Não verificado | - | - |
| TJMS | `baixar_acordaos` | Não verificado | - | - |
| TJMS | `baixar_sentenca` | Não verificado | - | - |
| TJMS | `baixar_sentencas` | Não verificado | - | - |
| TJMT | `cjsg` | Funcionando | 2026-11-14 | 2026-12-14 |
| TJPA | `cjsg` | Não verificado (último: Funcionando) | 2026-10-03 | 2026-11-02 |
| TJPB | `cjsg` | Não verificado (último: Funcionando) | 2026-10-03 | 2026-11-02 |
| TJPE | `cjsg` | Não verificado (último: Funcionando) | 2026-10-03 | 2026-11-02 |
| TJPE | `cpopg` | Não verificado (último: Funcionando) | 2026-10-03 | 2026-11-02 |
| TJPI | `cjsg` | Não verificado (último: Funcionando) | 2026-10-03 | 2026-11-02 |
| TJPR | `cjsg` | Não verificado (último: Funcionando) | 2026-10-03 | 2026-11-02 |
| TJRJ | `cjsg` | Não verificado (último: Funcionando) | 2026-10-03 | 2026-11-02 |
| TJRN | `cjsg` | Não verificado (último: Funcionando) | 2026-10-03 | 2026-11-02 |
| TJRO | `cjsg` | Não verificado (último: Indisponível) | 2026-10-03 | 2026-11-02 |
| TJRR | `cjsg` | Não verificado (último: Funcionando) | 2026-10-03 | 2026-11-02 |
| TJRS | `cjsg` | Não verificado (último: Funcionando) | 2026-10-14 | 2026-11-13 |
| TJSC | `cjsg` | Não verificado (último: Funcionando) | 2026-10-03 | 2026-11-02 |
| TJSP | `cpopg` | Não verificado (último: Funcionando) | 2026-10-03 | 2026-11-02 |
| TJSP | `cposg` | Funcionando | 2026-11-14 | 2026-12-14 |
| TJSP | `cjsg` | Não verificado (último: Funcionando) | 2026-10-03 | 2026-11-02 |
| TJSP | `cjpg` | Não verificado (último: Funcionando) | 2026-10-03 | 2026-11-02 |
| TJSP | `baixar_acordao` | Não verificado | - | - |
| TJSP | `baixar_acordaos` | Não verificado | - | - |
| TJSP | `baixar_acordao_por_processo` | Não verificado | - | - |
| TJSP | `baixar_acordaos_por_processo` | Não verificado | - | - |
| TJSP | `baixar_sentenca` | Não verificado | - | - |
| TJSP | `baixar_sentencas` | Não verificado | - | - |
| TJTO | `cjsg` | Não verificado (último: Indisponível) | 2026-10-03 | 2026-11-02 |
| TJTO | `cjpg` | Não verificado (último: Indisponível) | 2026-10-03 | 2026-11-02 |
| TRF1 | `cpopg` | Não verificado (último: Funcionando) | 2026-10-03 | 2026-11-02 |
| TRF1 | `cposg` | Não verificado | - | - |
| TRF3 | `cpopg` | Não verificado | 2026-10-14 | - |
| TRF3 | `cposg` | Não verificado | - | - |
| TRF3 | `cjsg` | Não verificado | - | - |
| TRF5 | `cpopg` | Não verificado (último: Indisponível) | 2026-10-14 | 2026-11-13 |
| TRF6 | `cpopg` | Não verificado (último: Indisponível) | 2026-10-03 | 2026-11-02 |
| TSE | `baixar_inteiro_teor` | Não verificado | - | - |
| TSE | `baixar_inteiros_teores` | Não verificado | - | - |

### Agregadores

| Fonte | Endpoint | Estado | Verificação | Válido até |
|---|---|---|---|---|
| Comunica CNJ | `listar_comunicacoes` | Não verificado (último: Funcionando) | 2026-10-03 | 2026-11-02 |
| Datajud | `listar_processos` | Não verificado (último: Funcionando) | 2026-10-03 | 2026-11-02 |
| Datajud | `contar_processos` | Não verificado (último: Funcionando) | 2026-10-14 | 2026-11-13 |
| Falcão | `listar_decisoes` | Não verificado (último: Funcionando) | 2026-10-14 | 2026-11-13 |
| JusBR | `cpopg` | Não verificado | - | - |
| JusBR | `download_documents` | Não verificado | - | - |
| PDPJ | `existe` | Não verificado | - | - |
| PDPJ | `cpopg` | Não verificado | - | - |
| PDPJ | `documentos` | Não verificado | - | - |
| PDPJ | `movimentos` | Não verificado | - | - |
| PDPJ | `partes` | Não verificado | - | - |
| PDPJ | `pesquisa` | Não verificado | - | - |
| PDPJ | `contar` | Não verificado | - | - |
| PDPJ | `download_documents` | Não verificado | - | - |

### Evidências e limitações

#### STF: `listar_decisoes`

Retornou 5 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('stf').listar_decisoes(pesquisa='pejotização', classe='Rcl', paginas=1, tamanho_pagina=5). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L362)

#### STF: `contar_decisoes`

Retornou 52 linhas de total e facetas; o total foi positivo.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('stf').contar_decisoes(pesquisa='pejotização', classe='Rcl'). Somente os parâmetros informados, sem validar outros processos ou filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L469)

#### TJAC: `cjsg`

Retornou 20 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('tjac').cjsg(pesquisa='direito', paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L519)

#### TJAL: `cjsg`

Retornou 20 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('tjal').cjsg(pesquisa='direito', paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L586)

#### TJAM: `cjsg`

Retornou 10 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('tjam').cjsg(pesquisa='direito', paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L653)

#### TJAP: `cjsg`

A busca foi bloqueada pela verificação de segurança e levantou TJAPSecurityCheckError. O bloqueio documentado anteriormente continua presente no cenário testado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('tjap').cjsg(pesquisa='direito', paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L720) · [Evidência 2](https://github.com/jtrecenti/juscraper/issues/279) · [Evidência 3](https://github.com/jtrecenti/juscraper/pull/282)

Exceção relacionada: juscraper.courts.tjap.exceptions.TJAPSecurityCheckError.

#### TJBA: `cjsg`

Retornou 10 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('tjba').cjsg(pesquisa='direito', paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L762)

#### TJCE: `cjsg`

Retornou 20 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('tjce').cjsg(pesquisa='direito', paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L823)

#### TJDFT: `cjsg`

Retornou 10 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('tjdft').cjsg(pesquisa='direito', paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L890)

#### TJES: `cjsg`

Retornou 20 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('tjes').cjsg(pesquisa='direito', paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L962)

#### TJES: `cjpg`

Retornou 20 registros com processo e classe preenchidos, mas ementa e acordao estavam vazios nos 20. A coleta de metadados funcionou; o conteúdo textual não foi confirmado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('tjes').cjpg(pesquisa='direito', paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L1036)

#### TJMG: `cjsg`

Retornou 10 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('tjmg').cjsg(pesquisa='dano moral presumido', paginas=1, data_julgamento_inicio='2025-01-01', data_julgamento_fim='2025-03-31'). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L1214)

#### TJMG: `cposg`

Retornou três recursos do CNJ consultado, com processo, classe, partes e advogados. Os três registros passaram pelo schema de saída após converter datas ausentes de NaT para None.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('tjmg').cposg(id_cnj='5000344-57.2025.8.13.0461'). Somente esse CNJ; outros processos e recursos não foram verificados.. Versão ou commit testado: 0.4.0; código 85b2a2267bbb2322a5403904879ea8ce4d9b0813.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/7ab5eb287483c346cf264f4d60d24f71a96b2917/docs/status/2026-10-03-tjmg.json#L8)

#### TJMS: `cjsg`

Retornou 100 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('tjms').cjsg(pesquisa='direito', paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L1299)

#### TJMT: `cjsg`

Retornou 10 registros, com processo e ementa preenchidos; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: macOS local, Wi-Fi residencial sem VPN ativa; jus.scraper('tjmt').cjsg(pesquisa='direito', paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.5.0; código 38bb88fcaa7f6b509b0e836cb317468ba29e7110.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/f93cc9adf23f9f1e1368b1b2dbc1a8ee20e5903c/docs/status/2026-11-14.json#L583)

#### TJPA: `cjsg`

Retornou 25 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('tjpa').cjsg(pesquisa='direito', paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L1442)

#### TJPB: `cjsg`

Retornou 10 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('tjpb').cjsg(pesquisa='direito', paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L1513)

#### TJPE: `cjsg`

Retornou 5 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('tjpe').cjsg(pesquisa='direito', paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L1581)

#### TJPE: `cpopg`

Retornou 1 registro; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('tjpe').cpopg(id_cnj='00963022520218172001'). Somente os parâmetros informados, sem validar outros processos ou filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L1651)

#### TJPI: `cjsg`

Retornou 25 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('tjpi').cjsg(pesquisa='direito', paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L1816)

#### TJPR: `cjsg`

Retornou 50 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('tjpr').cjsg(pesquisa='direito', paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L1874)

#### TJRJ: `cjsg`

Retornou 10 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('tjrj').cjsg(pesquisa='dano moral', paginas=1, ano_inicio=2024, ano_fim=2024). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L2256)

#### TJRN: `cjsg`

Retornou 10 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('tjrn').cjsg(pesquisa='direito', paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L2342)

#### TJRO: `cjsg`

As duas tentativas terminaram em JSONDecodeError. A resposta HTTP 200 inspecionada contém uma página que declara bloqueio por suspeita de robotização.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('tjro').cjsg(pesquisa='direito', paginas=1), executada duas vezes. Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L2403)

#### TJRR: `cjsg`

Retornou 20 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('tjrr').cjsg(pesquisa='direito', paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L2479)

#### TJRS: `cjsg`

Retornou 10 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado. O erro Solr que esvaziou as buscas de 03/10 não se repetiu.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('tjrs').cjsg(pesquisa='direito', paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código ea68b715d35bc45b07612911c1348a13d6e1fb3b.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/6892e5f2417ecc945648c99b05d0bd8bb79d976c/docs/status/2026-10-14.json#L400)

#### TJSC: `cjsg`

Retornou 10 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('tjsc').cjsg(pesquisa='direito', paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L2636)

#### TJSP: `cpopg`

Retornou 1 registro; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('tjsp').cpopg(id_cnj='1000149-71.2024.8.26.0346', method='html'). Somente os parâmetros informados, sem validar outros processos ou filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L2704)

#### TJSP: `cposg`

As consultas HTML pelos dois CNJs retornaram 1 e 2 registros, com processo e classe preenchidos; as movimentações vieram pela rota Ajax carregarMovimentacoes. Colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: macOS local, Wi-Fi residencial sem VPN ativa; jus.scraper('tjsp').cposg(id_cnj='1000149-71.2024.8.26.0346', method='html'); depois jus.scraper('tjsp').cposg(id_cnj='00221752420038260344', method='html'). Somente os parâmetros informados, sem validar outros processos ou filtros. Versão ou commit testado: 0.5.0; código 38bb88fcaa7f6b509b0e836cb317468ba29e7110.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/f93cc9adf23f9f1e1368b1b2dbc1a8ee20e5903c/docs/status/2026-11-14.json#L18)

#### TJSP: `cjsg`

Retornou 20 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('tjsp').cjsg(pesquisa='direito', paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L3008)

#### TJSP: `cjpg`

Retornou 10 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('tjsp').cjpg(pesquisa='direito', paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L3075)

#### TJTO: `cjsg`

A busca foi recusada com HTTP 403 nas três tentativas internas do cliente e terminou em RetryExhaustedError. A causa do bloqueio não foi determinada.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('tjto').cjsg(pesquisa='direito', paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L3149)

Exceção relacionada: juscraper.core.exceptions.RetryExhaustedError.

#### TJTO: `cjpg`

A busca foi recusada com HTTP 403 nas três tentativas internas do cliente e terminou em RetryExhaustedError. A causa do bloqueio não foi determinada.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('tjto').cjpg(pesquisa='direito', paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L3207)

Exceção relacionada: juscraper.core.exceptions.RetryExhaustedError.

#### TRF1: `cpopg`

Retornou 1 registro; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('trf1').cpopg(id_cnj='10088283520214013502'). Somente os parâmetros informados, sem validar outros processos ou filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L3265)

#### TRF3: `cpopg`

As duas consultas, às 12:31 e 12:34 UTC, receberam HTTP 403 do bot manager Akamai e levantaram BotChallengeBlockedError antes do formulário. O mesmo IP vinha fazendo dezenas de requisições ao TRF3 desde 11:28 UTC, e às 11:30 UTC o cpopg do portal JSF trouxe um processo completo, com HTTP 200 e sem bloqueio. O 403 indica bloqueio por uso intenso do IP, não indisponibilidade do endpoint. Em 03/10 o mesmo CNJ recebeu HTTP 200 e retornou só id_cnj; esta reamostra não chegou ao formulário e não esclarece aquele resultado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('trf3').cpopg(id_cnj='50059460920254036324'), executada duas vezes. Somente os parâmetros informados, sem validar outros processos ou filtros. Versão ou commit testado: 0.4.0; código ea68b715d35bc45b07612911c1348a13d6e1fb3b.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/6892e5f2417ecc945648c99b05d0bd8bb79d976c/docs/status/2026-10-14.json#L683) · [Evidência 2](https://github.com/jtrecenti/juscraper/pull/398#issuecomment-6167865676)

Exceção relacionada: juscraper.core.exceptions.BotChallengeBlockedError.

#### TRF5: `cpopg`

A consulta retornou somente id_cnj, sem processo, classe ou movimentações. O formulário da consulta pública passou a usar o componente classeJudicial e o bloco dataAutuacaoDecoration; o raspador procura o campo classeProcessualProcessoHidden, registra a falha como aviso e devolve a linha sem dados. A coleta falha por incompatibilidade do raspador com o formulário atual.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('trf5').cpopg(id_cnj='00584573120254058000'). Somente os parâmetros informados, sem validar outros processos ou filtros. Versão ou commit testado: 0.4.0; código ea68b715d35bc45b07612911c1348a13d6e1fb3b.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/6892e5f2417ecc945648c99b05d0bd8bb79d976c/docs/status/2026-10-14.json#L759)

#### TRF6: `cpopg`

As duas tentativas falharam ao localizar o CAPTCHA esperado. A resposta inspecionada exige JavaScript antes de exibir o conteúdo; o fluxo HTTP do cliente não chegou à consulta.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('trf6').cpopg(id_cnj='10052295520234063801'), executada duas vezes. Somente os parâmetros informados, sem validar outros processos ou filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L3594)

Exceção relacionada: builtins.RuntimeError.

#### Comunica CNJ: `listar_comunicacoes`

Retornou 5 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado. A primeira tentativa terminou em timeout; a repetição da mesma consulta retornou 5 comunicações.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('comunica_cnj').listar_comunicacoes(pesquisa='resolucao', paginas=1, itens_por_pagina=5, data_disponibilizacao_inicio='2026-09-28', data_disponibilizacao_fim='2026-10-02'), executada duas vezes. Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L26)

#### Datajud: `listar_processos`

Retornou 1 registro; colunas exigidas e preenchimento mínimo conferidos no cenário informado. A consulta por CNJ funcionou; a tentativa anterior sem CNJ recebeu HTTP 504 e retornou vazio. O estado se limita à consulta por CNJ.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('datajud').listar_processos(tribunal='TJSP', paginas=1, tamanho_pagina=10); depois jus.scraper('datajud').listar_processos(tribunal='TJSP', paginas=1, tamanho_pagina=10, numero_processo='1000413-22.2017.8.26.0415'). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L142)

#### Datajud: `contar_processos`

Retornou 1 linha para o TJSP, com contagem 1 e relação exata (eq); colunas exigidas, preenchimento mínimo e total positivo conferidos no cenário informado. A resposta levou cerca de 40 segundos. O estado se limita à contagem por CNJ.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('datajud').contar_processos(tribunal='TJSP', numero_processo='1000413-22.2017.8.26.0415'). Somente a contagem pelo CNJ informado, sem validar filtros por classe, assunto, ano, data ou movimentação. Versão ou commit testado: 0.4.0; código ea68b715d35bc45b07612911c1348a13d6e1fb3b.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/6892e5f2417ecc945648c99b05d0bd8bb79d976c/docs/status/2026-10-14.json#L23)

#### Falcão: `listar_decisoes`

Retornou 5 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado. A chamada única recebeu HTTP 200; o HTTP 429 de 03/10 não se repetiu. A ementa veio preenchida em 3 dos 5 registros.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper('falcao').listar_decisoes(pesquisa='dano moral', paginas=1, tamanho_pagina=5). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código ea68b715d35bc45b07612911c1348a13d6e1fb3b.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/6892e5f2417ecc945648c99b05d0bd8bb79d976c/docs/status/2026-10-14.json#L77)

<!-- status:fim -->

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
