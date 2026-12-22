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
(10, 3)
```

```myst-ansi
Baixando CJSG TJPB: 100%|██████████| 1/1 [00:01<00:00,  1.55s/it]
```

## Colunas disponíveis

```ipython3
brutos = tjpb.cjsg_download('dano moral', paginas=1)
df_parsed = tjpb.cjsg_parse(brutos)

print(df_parsed.shape)
df_parsed.head(3)
```

```myst-ansi
(10, 3)
```

```myst-ansi
Baixando CJSG TJPB: 100%|██████████| 1/1 [00:01<00:00,  1.17s/it]
```

## Ver uma ementa

```ipython3
print(df['ementa'].iloc[0][:300])
```

```myst-ansi
  Processo nº: 0802057-88.2013.8.15.0751 Classe: RECURSO INOMINADO (460) Assuntos: [Indenização por Dano Moral, Indenização por Dano Moral] RECORRENTE: TNL PCS S/A RECORRIDO: CLAUDIA DE FATIMA DA SILVA
```

## Filtros

Filtros disponíveis: `nr_processo`, `id_classe_judicial`, `id_orgao_julgador`, `id_relator`, `id_origem`, `decisoes`.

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
(20, 3)
```

```myst-ansi
Baixando CJSG TJPB: 100%|██████████| 2/2 [00:02<00:00,  1.18s/it]
```
