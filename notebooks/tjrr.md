# TJRR: Tribunal de Justiça de Roraima

Raspador de jurisprudência do TJRR. O portal usa JSF/PrimeFaces, uma tecnologia que guarda o estado da página num campo chamado ViewState, e o raspador cuida desse estado entre os pedidos. Este notebook mostra a busca (`cjsg`), as colunas, uma ementa (o resumo da decisão) e os filtros.

| Funcionalidade   | Disponível   |
|------------------|--------------|
| cjsg             | Sim          |
```ipython3
import juscraper as jus

tjrr = jus.scraper('tjrr')
```

## Busca básica

```ipython3
df = tjrr.cjsg('dano moral', paginas=range(1,3))

print(df.shape)
df.head(3)
```

```myst-ansi
(40, 8)
```

```myst-ansi
Baixando CJSG TJRR: 100%|██████████| 2/2 [00:02<00:00,  1.39s/it]
```

## Colunas disponíveis

```ipython3
brutos = tjrr.cjsg_download('dano moral', paginas=1)
df_parsed = tjrr.cjsg_parse(brutos)

print(df_parsed.shape)
df_parsed.head(3)
```

```myst-ansi
(20, 8)
```

```myst-ansi
Baixando CJSG TJRR: 100%|██████████| 1/1 [00:00<00:00, 12595.51it/s]
```

## Ver uma ementa

```ipython3
print(df['ementa'].iloc[0][:300])
```

```myst-ansi
DIREITO DO CONSUMIDOR E DIREITO BANCÁRIO. APELAÇÃO CÍVEL. EMPRÉSTIMO CONSIGNADO. JUROS ABAIXO DA MÉDIA DE MERCADO E TABELA PRICE. LEGALIDADE. SEGURO PRESTAMISTA SEM LIBERDADE DE ESCOLHA DA SEGURADORA. VENDA CASADA. RESTITUIÇÃO SIMPLES.DANOMORALNÃO CONFIGURADO. RECURSO PARCIALMENTE PROVIDO.  I. CASO
```

## Filtros

Filtros disponíveis: `relator`, `orgao_julgador` (lista de códigos). Acórdãos e decisões monocráticas vêm em tabelas separadas; a coluna `tipo_decisao` diz de qual cada linha veio.

```ipython3
df_filtered = tjrr.cjsg(
    'direito',
    data_julgamento_inicio='2024-01-01',
    data_julgamento_fim='2024-06-30',
    paginas=1,
)

print(df_filtered.shape)
df_filtered.head(3)
```

```myst-ansi
(20, 8)
```

```myst-ansi
Baixando CJSG TJRR: 100%|██████████| 1/1 [00:00<00:00, 18978.75it/s]
```
