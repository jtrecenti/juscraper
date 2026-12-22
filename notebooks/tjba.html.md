# TJBA: Tribunal de Justiça do Estado da Bahia

Raspador da busca de jurisprudência do TJBA (`cjsg`). Este notebook mostra a busca, as colunas, uma ementa (o resumo da decisão), os filtros por data e por tipo de decisão e o download separado da leitura.

| Funcionalidade   | Disponível   |
|------------------|--------------|
| cjsg             | Sim          |
| cpopg            | Não          |
| cposg            | Não          |

## Busca básica

```ipython3
import juscraper as jus

tjba = jus.scraper('tjba')

df = tjba.cjsg('dano moral', paginas=1)
print(df.shape)
df.head(3)
```

```myst-ansi
(10, 11)
```

```myst-ansi
Baixando paginas TJBA: 100%|██████████| 1/1 [00:00<00:00,  1.15it/s]
```

## Colunas disponíveis

```ipython3
df.columns.tolist()
```

## Ver uma ementa

```ipython3
print(df['ementa'].iloc[0][:300])
```

```myst-ansi
PODER JUDICIÁRIO TRIBUNAL  DE JUSTIÇA DO ESTADO DA BAHIA   Terceira Câmara Cível  Processo: APELAÇÃO CÍVEL n. 8000948-61.2020.8.05.0041 Órgão Julgador: Terceira Câmara Cível APELANTE: EVERISSIMO FRANCISCO DA GAMA Advogado(s): MICHELLE GODINHO DOS SANTOS, MICHEL GODINHO DOS SANTOS, CAROLINA RODRIGUES
```

## Filtros

O TJBA permite filtrar por intervalo de datas de publicação.

```ipython3
df_filtrado = tjba.cjsg(
    'direito',
    data_publicacao_inicio='2024-01-01',
    data_publicacao_fim='2024-06-30',
    paginas=1,
)
print(df_filtrado.shape)
df_filtrado.head(3)
```

```myst-ansi
(10, 11)
```

```myst-ansi
Baixando paginas TJBA: 100%|██████████| 1/1 [00:00<00:00,  5.64it/s]
```

## Filtro por tipo de decisão

É possível filtrar pela instância (2º grau, turmas recursais) e pelo tipo de decisão (acórdãos ou decisões monocráticas, isto é, de um só juiz).

```ipython3
# Only acordaos from 2nd degree
df_acordaos = tjba.cjsg(
    'direito',
    segundo_grau=True,
    turmas_recursais=False,
    tipo_acordaos=True,
    paginas=1,
)
print(df_acordaos.shape)
df_acordaos['tipo_decisao'].value_counts()
```

```myst-ansi
(10, 11)
```

```myst-ansi
Baixando paginas TJBA: 100%|██████████| 1/1 [00:00<00:00,  4.20it/s]
```

## Baixar e ler em etapas separadas

```ipython3
# Download raw results
brutos = tjba.cjsg_download('direito', paginas=1)

# Inspect raw response structure
print(type(brutos), len(brutos))
print(brutos[0]['data']['filter'].keys())

# Parse into DataFrame
df_parsed = tjba.cjsg_parse(brutos)
df_parsed.head(3)
```

```myst-ansi
<class 'list'> 1
dict_keys(['decisoes', 'relatores', 'orgaos', 'classes', 'pageCount', 'itemCount'])
```

```myst-ansi
Baixando paginas TJBA: 100%|██████████| 1/1 [00:00<00:00,  1.03it/s]
```
