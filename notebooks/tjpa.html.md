# TJPA: Tribunal de Justiça do Estado do Pará

Raspador da busca de jurisprudência do Tribunal de Justiça do Estado do Pará (TJPA). Este notebook mostra a busca (`cjsg`), as colunas, uma ementa (o resumo da decisão), os filtros e o download separado da leitura.

| Funcionalidade   | Disponível   |
|------------------|--------------|
| cjsg             | Sim          |
| cpopg            | Não          |
| cposg            | Não          |

## Busca básica

```python
import juscraper as jus

# Create the TJPA scraper
tjpa = jus.scraper('tjpa')
```

```python
# Search for jurisprudence
dados_cjsg = tjpa.cjsg('dano moral', paginas=range(1,3))

print(dados_cjsg.shape)
dados_cjsg.head(3)
```

```myst-ansi
(50, 21)
```

```myst-ansi
Baixando páginas TJPA: 100%|██████████| 2/2 [00:06<00:00,  3.15s/it]
```

## Colunas disponíveis

```python
dados_cjsg.columns.tolist()
```

## Ver uma ementa

```python
# Monocratic decisions have no ementa (None); show the first one present.
print(dados_cjsg['ementa'].dropna().iloc[0][:300])
```

## Filtros

O raspador do TJPA aceita vários filtros: intervalos de datas, relator, órgão julgador colegiado, classe e assunto.

```python
# Filter by judgment date range
dados_filtrados = tjpa.cjsg(
    'dano moral',
    data_julgamento_inicio='2024-01-01',
    data_julgamento_fim='2024-06-30',
    paginas=1,
)

print(dados_filtrados.shape)
dados_filtrados.head(3)
```

```myst-ansi
(25, 21)
```

```myst-ansi
Baixando páginas TJPA: 100%|██████████| 1/1 [00:01<00:00,  1.78s/it]
```

## Baixar e ler em etapas separadas

Também é possível baixar as respostas brutas e lê-las numa segunda etapa.

```python
# Download raw JSON responses
brutos = tjpa.cjsg_download('dano moral', paginas=1)

# Inspect the raw response structure
print(f"Number of pages downloaded: {len(brutos)}")
print(f"Total results: {brutos[0]['data']['totalElements']}")
print(f"Results in first page: {len(brutos[0]['data']['content'])}")
```

```myst-ansi
Number of pages downloaded: 1
Total results: 10000
Results in first page: 25
```

```myst-ansi
Baixando páginas TJPA: 100%|██████████| 1/1 [00:03<00:00,  3.24s/it]
```

```python
# Parse raw responses into a DataFrame
df_parsed = tjpa.cjsg_parse(brutos)

print(df_parsed.shape)
df_parsed.head(3)
```

```myst-ansi
(25, 21)
```
