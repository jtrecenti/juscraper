# TJPE: Tribunal de Justiça de Pernambuco

Raspador da busca de jurisprudência do TJPE (+Jurisprudência, `consultajurisprudencia.app.tjpe.jus.br`) e da consulta pública de processos de 1º grau. Este notebook mostra a busca de jurisprudência (`cjsg`), as colunas, o texto das decisões, os filtros de data e o download separado da leitura.

| Funcionalidade   | Disponível   |
|------------------|--------------|
| `cjsg`           | Sim          |
| `cpopg`          | Sim          |
| `cposg`          | Não          |
| `vinculos`       | Sim          |

## Busca básica

```ipython3
import juscraper as jus

tjpe = jus.scraper('tjpe')

df = tjpe.cjsg('dano moral', paginas=1)
print(df.shape)
df.head(3)
```

```myst-ansi
(100, 17)
```

## Colunas disponíveis

```ipython3
df.columns.tolist()
```

## Ver o texto da decisão

Os acórdãos de processos físicos (em papel) trazem `ementa` (o resumo da decisão); os de processos eletrônicos trazem o texto completo em `acordao`; as decisões monocráticas o trazem em `decisao`.

```ipython3
# The first decision with an ementa (physical-record acórdãos)
com_ementa = df.dropna(subset=['ementa'])
print(com_ementa['meio_tramitacao'].value_counts().to_dict())
print(com_ementa['ementa'].iloc[0][:300])
```

```myst-ansi
{'ELETRONICO': 15}
Tribunal de Justiça de Pernambuco
Poder Judiciário
4ª Câmara de Direito Público - 1º Gabinete
 
 
4ª CÂMARA DE DIREITO PÚBLICO
APELAÇÃO Nº 0000280-94.2026.8.17.2140
APELANTE: TIBÉRIO PAULO FIRMINO DO AMARAL
APELADO: MUNICÍPIO DE AGUA PRETA  
RELATOR: DES. JOSUÉ ANTÔNIO FONSECA DE SENA
RELATOR CONVOC
```

## Filtros de data

```ipython3
# Date filters use DD/MM/YYYY format
df_filtered = tjpe.cjsg(
    'direito',
    data_julgamento_inicio='01/01/2024',
    data_julgamento_fim='30/06/2024',
    paginas=1,
)
print(df_filtered.shape)
df_filtered.head(3)
```

```myst-ansi
(100, 17)
```

## Baixar e ler em etapas separadas

```ipython3
# Download the raw pages: one dict per page, with the decisions under 'jurisprudencias'
raw = tjpe.cjsg_download('direito', paginas=1)
print(f"Downloaded {len(raw)} page(s)")
if raw:
    print(f"Total reported by the API: {raw[0].get('total')}")
    print(f"Decisions on page 1: {len(raw[0]['jurisprudencias'])}")

# Parse into DataFrame
df_parsed = tjpe.cjsg_parse(raw)
print(f"Parsed {len(df_parsed)} results")
df_parsed.head(3)
```

```myst-ansi
Downloaded 1 page(s)
Total reported by the API: 10000
Decisions on page 1: 100
Parsed 100 results
```
