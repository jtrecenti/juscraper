# TJPB: Tribunal de Justiça da Paraíba

Raspador de jurisprudência do TJPB, pela API JSON do PJe/TJRN. Este notebook mostra a busca (`cjsg`), as colunas, uma ementa (o resumo da decisão) e os filtros.

| Funcionalidade   | Disponível   |
|------------------|--------------|
| cjsg             | Sim          |
```ipython3
import juscraper as jus

tjpb = jus.scraper('tjpb')
```

## Busca básica

```ipython3
df = tjpb.cjsg('dano moral', paginas=1)

print(df.shape)
df.head(3)
```

```myst-ansi
(10, 6)
```

## Colunas disponíveis

```ipython3
brutos = tjpb.cjsg_download('dano moral', paginas=1)
df_parsed = tjpb.cjsg_parse(brutos)

print(df_parsed.shape)
df_parsed.head(3)
```

```myst-ansi
(10, 6)
```

## Ver uma ementa

```ipython3
print(df['ementa'].iloc[1][:300])
```

```myst-ansi
Ementa: DIREITO DO CONSUMIDOR. RECURSO INOMINADO. INDENIZAÇÃO POR DANOS MORAIS. PESSOA JURÍDICA. FALHA NA PRESTAÇÃO DE SERVIÇO DE INTERNET. NECESSIDADE DE COMPROVAÇÃO DO ABALO À HONRA OBJETIVA. IMPROCEDÊNCIA DO PEDIDO. I. CASO EM EXAME Ação de indenização por danos materiais e morais ajuizada por V
```

## Filtros

Filtros disponíveis: `numero_processo`, `id_classe`, `id_orgao_julgador`, `id_relator`, `id_origem`, `decisoes`, `data_julgamento_inicio`, `data_julgamento_fim`. Com um termo de busca, as datas valem para `data_julgamento`, a data da ementa; sem termo, para `data_documento`, a data da própria decisão.

```ipython3
df_filtered = tjpb.cjsg(
    'direito',
    data_julgamento_inicio='01/01/2024',
    data_julgamento_fim='30/06/2024',
    paginas=range(1,3),
)

print(df_filtered.shape)
df_filtered.head(3)
```

```myst-ansi
(20, 6)
```

```myst-ansi
Baixando páginas TJPB: 100%|██████████| 2/2 [00:01<00:00,  1.66it/s]
```
