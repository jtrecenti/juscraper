# STM: Superior Tribunal Militar

Notebook de exemplo do raspador do STM, que busca as decisões do tribunal na [Consulta Judicial Unificada da Justiça Militar da União](https://jurisprudencia.stm.jus.br/). Ele mostra a busca de jurisprudência (`cjsg`), os operadores de busca, os filtros, o intervalo de datas e o download separado da leitura.

| Funcionalidade   | Disponível   |
|------------------|--------------|
| cjsg             | Sim          |

O portal fica atrás de um WAF (um filtro que bloqueia acessos automáticos), que recusa pedidos conforme o endereço IP de origem: ele recusou todos os pedidos de um IP de datacenter fora do Brasil e aceitou um IP residencial no Brasil (16 de novembro de 2026). Quando recusado, `cjsg` levanta `BotChallengeBlockedError` em vez de devolver uma busca vazia. Rode este notebook de uma conexão que o portal aceite.

```ipython3
import juscraper as jus

stm = jus.scraper("stm")
```

## Busca básica

Cada página tem 200 decisões, do julgamento mais recente ao mais antigo. `paginas` começa em 1; `None` (o padrão) baixa todas as páginas.

```ipython3
df = stm.cjsg("deserção", paginas=1)

print(df.shape)
df.head(3)
```

```myst-ansi
(200, 13)
```

## Colunas disponíveis

```ipython3
df.dtypes
```

```ipython3
print(df["ementa"].iloc[0][:300])
```

```myst-ansi
EMENTA: DIREITO PENAL MILITAR E PROCESSO PENAL MILITAR. APELAÇÃO CRIMINAL. DESERÇÃO. CONDIÇÃO DE PROCEDIBILIDADE. REINCLUSÃO AO SERVIÇO ATIVO. LICENCIAMENTO SUPERVENIENTE. IRRELEVÂNCIA PARA O PROSSEGUIMENTO DA AÇÃO PENAL. RECURSO PROVIDO. I. CASO EM EXAME 1. Apelação criminal interposta contra Sente
```

## Operadores e campos de busca

`pesquisa` aceita os operadores do portal: `E` (o padrão entre palavras), `OU`, `NÃO`, aspas para frase exata, e `*` e `?` como curingas. `buscar_em` escolhe onde o termo é procurado: `"ementa"` (padrão), `"inteiro_teor"` (o texto completo do acórdão, que inclui a ementa) ou `"numero"` (número do processo, completo ou parcial).

```ipython3
df_ou = stm.cjsg("peculato OU furto", paginas=1)
df_frase = stm.cjsg('"corrupção ativa"', buscar_em="inteiro_teor", paginas=1)

print(df_ou.shape, df_frase.shape)
```

```myst-ansi
(200, 13) (200, 13)
```

```ipython3
stm.cjsg("7000612-54.2022.7.00.0000", buscar_em="numero").drop(columns="ementa")
```

## Filtros

`classe`, `relator`, `relator_acordao`, `revisor` e `assunto` são os filtros da coluna “Filtrar por” do portal. Os nomes são os que o portal mostra, sem diferença de maiúsculas, acento e espaços; o que não existe levanta `ValueError`, com os mais parecidos.

```ipython3
df_apelacao = stm.cjsg("deserção", classe="APELAÇÃO", paginas=1)

print(df_apelacao.shape)
df_apelacao["classe"].value_counts()
```

```myst-ansi
(200, 13)
```

## Intervalo de datas

`data_julgamento_inicio`/`data_julgamento_fim` e `data_publicacao_inicio`/`data_publicacao_fim` aceitam `DD/MM/AAAA`, `AAAA-MM-DD` ou um objeto `date`.

O portal só filtra por intervalo de datas na busca avançada; por isso, com esses filtros, a busca passa por ela. A busca avançada procura `pesquisa` como frase exata no campo escolhido em `buscar_em` e não aplica `E`, `OU`, `NÃO` nem os curingas. Um termo com mais de uma palavra fora de aspas emite um `UserWarning` (um aviso do Python); ponha o termo entre aspas para confirmar a frase exata.

```ipython3
df_datas = stm.cjsg(
    "deserção",
    data_julgamento_inicio="2025-03-01",
    data_julgamento_fim="2025-03-31",
)

print(df_datas.shape)
print(df_datas["data_julgamento"].min(), df_datas["data_julgamento"].max())
df_datas.head(3)
```

```myst-ansi
(3, 13)
2025-03-13 2025-03-20
```

Uma `pesquisa` vazia devolve tudo o que está no intervalo.

```ipython3
df_semana = stm.cjsg("", data_julgamento_inicio="10/03/2025", data_julgamento_fim="13/03/2025")

print(df_semana.shape)
df_semana["classe"].value_counts().head()
```

```myst-ansi
(29, 13)
```

## Baixar e ler em etapas separadas

`cjsg_download` devolve o HTML bruto de cada página, e `cjsg_parse` transforma esse HTML no DataFrame.

```ipython3
brutos = stm.cjsg_download("deserção", paginas=1)
df_parsed = stm.cjsg_parse(brutos)

print(len(brutos), df_parsed.shape)
```

```myst-ansi
1 (200, 13)
```
