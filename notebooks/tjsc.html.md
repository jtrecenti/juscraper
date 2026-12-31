# TJSC: Tribunal de Justiça de Santa Catarina

Raspador de jurisprudência do TJSC, pelo sistema eproc (escrito em PHP). Este notebook mostra a busca (`cjsg`), as colunas, uma ementa (o resumo da decisão) e os filtros, entre eles o de data de julgamento.

| Funcionalidade   | Disponível   |
|------------------|--------------|
| cjsg             | Sim          |
| listar_diario    | Sim          |
```ipython3
import juscraper as jus

tjsc = jus.scraper('tjsc')
```

## Busca básica

```ipython3
df = tjsc.cjsg('dano moral', paginas=range(1, 3))

print(df.shape)
df.head(3)
```

```myst-ansi
(1000, 13)
```

```myst-ansi
/tmp/ipykernel_123015/577885342.py:1: TermoSoNaEmentaWarning: TJSC: o termo é procurado na ementa: monocráticas, sentenças e despachos quase nunca têm uma, e a busca traz na prática só acórdãos. Para buscar no texto da decisão, use buscar_em="inteiro_teor".
  df = tjsc.cjsg('dano moral', paginas=range(1, 3))
Baixando páginas TJSC: 100%|██████████| 2/2 [00:08<00:00,  4.21s/it]
```

## Colunas disponíveis

```ipython3
brutos = tjsc.cjsg_download('dano moral', paginas=1)
df_parsed = tjsc.cjsg_parse(brutos)

print(df_parsed.shape)
df_parsed.head(3)
```

```myst-ansi
(500, 13)
```

```myst-ansi
/tmp/ipykernel_123015/2380171617.py:1: TermoSoNaEmentaWarning: TJSC: o termo é procurado na ementa: monocráticas, sentenças e despachos quase nunca têm uma, e a busca traz na prática só acórdãos. Para buscar no texto da decisão, use buscar_em="inteiro_teor".
  brutos = tjsc.cjsg_download('dano moral', paginas=1)
```

## Ver uma ementa

```ipython3
if 'ementa' in df.columns and len(df) > 0:
    print(df['ementa'].iloc[0][:300])
```

```myst-ansi
DIREITO CIVIL E PROCESSUAL CIVIL. APELAÇÕES CÍVEIS. AÇÃO DECLARATÓRIA DE INEXISTÊNCIA DE RELAÇÃO JURÍDICA CUMULADA COM REPETIÇÃO DE INDÉBITO E INDENIZAÇÃO POR DANOS MORAIS. EMPRÉSTIMO CONSIGNADO. CONTRATAÇÃO ELETRÔNICA MEDIANTE UTILIZAÇÃO DE SENHA PESSOAL. INSUFICIÊNCIA DOS ELEMENTOS PROBATÓRIOS PAR
```

## Filtros

Filtros disponíveis: `buscar_em` (`"ementa"` ou `"inteiro_teor"`), `processo`, `data_julgamento_inicio`/`data_julgamento_fim`, `data_publicacao_inicio`/`data_publicacao_fim`. As datas aceitam `AAAA-MM-DD` ou `DD/MM/AAAA`.

```ipython3
df_filtered = tjsc.cjsg(
    'direito',
    buscar_em='ementa',
    paginas=1,
)

print(df_filtered.shape)
df_filtered.head(3)
```

```myst-ansi
(500, 13)
```

### Filtro por data de julgamento

`data_julgamento_inicio` e `data_julgamento_fim` restringem a busca às decisões julgadas no intervalo (as duas pontas incluídas).

```ipython3
df_datas = tjsc.cjsg(
    'direito',
    paginas=1,
    data_julgamento_inicio='2025-03-10',
    data_julgamento_fim='2025-03-13',
)

print(df_datas.shape)
print(df_datas['data_julgamento'].min(), df_datas['data_julgamento'].max())
df_datas[['processo', 'orgao_julgador', 'data_julgamento']].head(3)
```

```myst-ansi
(500, 13)
2025-03-13 2025-03-13
```

```myst-ansi
/tmp/ipykernel_123015/834682297.py:1: TermoSoNaEmentaWarning: TJSC: o termo é procurado na ementa: monocráticas, sentenças e despachos quase nunca têm uma, e a busca traz na prática só acórdãos. Para buscar no texto da decisão, use buscar_em="inteiro_teor".
  df_datas = tjsc.cjsg(
```

## Diário da Justiça eletrônico

`listar_diario` busca no texto do diário, desde 03/07/2006. Cada linha da tabela é uma **página do diário**, e não um ato: a mesma página traz atos de vários processos, e um ato pode continuar na página seguinte. O portal manda 20 páginas por pedido; informe o período, a edição ou o caderno para não baixar mais do que precisa.

O diário traz nomes de partes e de advogados. Ele é público, mas juntar e republicar esses nomes cria riscos que a página do tribunal não tem: guarde só o que a pesquisa precisa, retire os nomes do que for divulgar e veja [Dado público não é dado aberto](../condutas-dos-sistemas.html.md).

```ipython3
diario = tjsc.listar_diario(
    '"voo cancelado"',
    data_disponibilizacao_inicio='2015-01-01',
    data_disponibilizacao_fim='2016-12-31',
)

print(diario.shape)
diario[['edicao', 'data_disponibilizacao', 'caderno', 'pagina']].head(3)
```

```myst-ansi
(9, 8)
```
