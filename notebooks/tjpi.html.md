# TJPI: Tribunal de Justiça do Piauí

Raspador de jurisprudência do TJPI, que lê o HTML da plataforma JusPI. Este notebook mostra a busca (`cjsg`), as colunas, uma ementa (o resumo da decisão) e os filtros.

| Funcionalidade   | Disponível   |
|------------------|--------------|
| cjsg             | Sim          |
```ipython3
import juscraper as jus

tjpi = jus.scraper('tjpi')
```

## Busca básica

```ipython3
df = tjpi.cjsg('dano moral', paginas=range(1, 3))

print(df.shape)
df.head(3)
```

```myst-ansi
(50, 8)
```

```myst-ansi
Baixando CJSG TJPI: 100%|██████████| 2/2 [00:04<00:00,  2.39s/it]
```

## Colunas disponíveis

```ipython3
brutos = tjpi.cjsg_download('dano moral', paginas=1)
df_parsed = tjpi.cjsg_parse(brutos)

print(df_parsed.shape)
df_parsed.head(3)
```

```myst-ansi
(25, 8)
```

```myst-ansi
Baixando CJSG TJPI: 100%|██████████| 1/1 [00:02<00:00,  2.29s/it]
```

## Ver uma ementa

```ipython3
print(df['ementa'].iloc[0][:300])
```

```myst-ansi
AÇÃO DE INDENIZAÇÃO PORDANOSMORAISC/C REPETIÇÃO DE INDÉBITO. JUNTADA DE CONTRATO. NÃO COMPROVAÇÃO DE TRANSFERÊNCIA. APLICAÇÃO DA SÚMULA Nº 18 DO TJ/PI.DANOMORALCONFIGURADO. DEVOLUÇÃO DE VALORES. MÁ-FÉ CONFIGURADA.DANOMORALDEVIDO. RECURSO CONHECIDO E IMPROVIDO.   Vistos etc. Cuida-se de APELAÇÃO CÍVE
```

## Filtros

Filtros disponíveis: `tipo` (`acordao`, `decisao_terminativa`, `sumula`), `relator`, `classe`, `orgao`.

```ipython3
df_filtered = tjpi.cjsg('direito', tipo='acordao', paginas=1)

print(df_filtered.shape)
df_filtered.head(3)
```

```myst-ansi
(0, 0)
```

```myst-ansi
Baixando CJSG TJPI: 100%|██████████| 1/1 [00:01<00:00,  1.90s/it]
```
