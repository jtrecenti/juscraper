# TJSC: Tribunal de Justiça de Santa Catarina

Raspador de jurisprudência do TJSC, pelo sistema eproc (escrito em PHP). Este notebook mostra a busca (`cjsg`), as colunas, uma ementa (o resumo da decisão) e os filtros, entre eles o de data de julgamento.

| Funcionalidade   | Disponível   |
|------------------|--------------|
| cjsg             | Sim          |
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
(20, 9)
```

```myst-ansi
Baixando páginas TJSC: 100%|██████████| 2/2 [00:01<00:00,  1.27it/s]
```

## Colunas disponíveis

```ipython3
brutos = tjsc.cjsg_download('dano moral', paginas=1)
df_parsed = tjsc.cjsg_parse(brutos)

print(df_parsed.shape)
df_parsed.head(3)
```

```myst-ansi
(10, 9)
```

```myst-ansi
Baixando páginas TJSC: 100%|██████████| 1/1 [00:00<00:00, 4905.62it/s]
```

## Ver uma ementa

```ipython3
if 'ementa' in df.columns and len(df) > 0:
    print(df['ementa'].iloc[0][:300])
```

```myst-ansi
DIREITO PROCESSUAL CIVIL E DIREITO CIVIL. AGRAVO INTERNO EM APELAÇÃO CÍVEL. AÇÃO DE INEXISTÊNCIA DE RELAÇÃO JURÍDICA C/C INEXISTÊNCIA DE DÉBITO C/C TUTELA DE URGÊNCIA E INDENIZAÇÃO POR DANOS MORAIS. EMPRÉSTIMO PESSOAL DIGITAL. CONTRATO DECLARADO INEXISTENTE POR AUSÊNCIA DE REQUISITOS FORMAIS. DECISÃ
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
(10, 9)
```

```myst-ansi
Baixando páginas TJSC: 100%|██████████| 1/1 [00:00<00:00, 4076.10it/s]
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
(10, 9)
2025-03-13 2025-03-13
```

```myst-ansi
Baixando páginas TJSC: 100%|██████████| 1/1 [00:00<00:00, 1139.14it/s]
```
