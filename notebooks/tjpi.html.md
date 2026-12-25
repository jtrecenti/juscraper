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
(50, 9)
```

```myst-ansi
Baixando páginas TJPI: 100%|██████████| 2/2 [00:02<00:00,  1.47s/it]
```

## Colunas disponíveis

```ipython3
brutos = tjpi.cjsg_download('dano moral', paginas=1)
df_parsed = tjpi.cjsg_parse(brutos)

print(df_parsed.shape)
df_parsed.head(3)
```

```myst-ansi
(25, 9)
```

## Ver uma ementa

```ipython3
print(df['ementa'].iloc[0][:300])
```

```myst-ansi
AÇÃO DECLARATÓRIA DE NULIDADE DE CLÁUSULA CONTRATUAL C/C REPETIÇÃO DE INDÉBITO E INDENIZAÇÃO POR DANOS MORAIS. ENCARGOS DE LIMITE DE CRÉDITO. AUSÊNCIA DE COMPROVAÇÃO DA CONTRATAÇÃO. DESCONTOS INDEVIDOS. RESTITUIÇÃO EM DOBRO. DANOS MORAIS CONFIGURADOS. QUANTUM INDENIZATÓRIO. RAZOABILIDADE E PROPORCIO
```

## Filtros

Filtros disponíveis: `tipo` (`Acórdão`, `Decisão Terminativa`, `Súmula`, `Tese de Turma de Uniformização`), `relator`, `classe`, `orgao`.

```ipython3
df_filtered = tjpi.cjsg('direito', tipo='Acórdão', paginas=1)

print(df_filtered.shape)
df_filtered.head(3)
```

```myst-ansi
(25, 7)
```
