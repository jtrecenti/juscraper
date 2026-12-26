# TJPA: Tribunal de Justiça do Estado do Pará

Raspador da busca de jurisprudência do Tribunal de Justiça do Estado do Pará (TJPA). Este notebook mostra a busca (`cjsg`), as colunas, uma ementa (o resumo da decisão), os filtros e o download separado da leitura.

| Funcionalidade   | Disponível   |
|------------------|--------------|
| cjsg             | Sim          |
| cpopg            | Não          |
| cposg            | Não          |

## Busca básica

```ipython3
import juscraper as jus

# Create the TJPA scraper
tjpa = jus.scraper('tjpa')
```

```ipython3
# Search for jurisprudence
dados_cjsg = tjpa.cjsg('dano moral', paginas=range(1,3))

print(dados_cjsg.shape)
dados_cjsg.head(3)
```

```myst-ansi
(200, 21)
```

```myst-ansi
Baixando páginas TJPA: 100%|██████████| 2/2 [00:12<00:00,  6.34s/it]
```

## Colunas disponíveis

```ipython3
dados_cjsg.columns.tolist()
```

## Ver uma ementa

```ipython3
# Monocratic decisions have no ementa (None); show the first one present.
print(dados_cjsg['ementa'].dropna().iloc[0][:300])
```

```myst-ansi
Ementa: DIREITO PENAL E PROCESSUAL PENAL. APELAÇÃO CRIMINAL. ORGANIZAÇÃO CRIMINOSA. COMANDO VERMELHO. CADASTRO EXTRAÍDO DE APARELHO CELULAR DE ORIENTADORA-GERAL. CONFISSÃO JUDICIAL. AUTORIA E MATERIALIDADE COMPROVADAS. COAÇÃO MORAL IRRESISTÍVEL NÃO DEMONSTRADA. NULIDADE DA DOSIMETRIA. INOCORRÊNCIA.
```

## Filtros

O raspador do TJPA aceita vários filtros: intervalos de datas, relator, órgão julgador colegiado, classe e assunto. A busca traz as decisões do tribunal e das turmas recursais, que a coluna `instancia` separa; `turmas_recursais=False` ou `segundo_grau=False` deixa uma das duas de fora.

```ipython3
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
(100, 21)
```

```myst-ansi
/var/folders/rv/jfmtd5hx5kv11464k5s9yjg80000gn/T/ipykernel_3151/627805158.py:2: FiltroDeDataIncompletoWarning: TJPA: o filtro de data de julgamento deixa de fora as decisões monocráticas que o índice do portal guarda com a data 01/01/1970 ou sem data, que são quase todas as julgadas desde 2022 e a maior parte das turmas recursais. Os acórdãos têm a data. Nas decisões monocráticas, a data está na coluna data_documento, que o portal não filtra: para tê-las, busque sem o filtro de data e filtre essa coluna.
  dados_filtrados = tjpa.cjsg(
```

## Baixar e ler em etapas separadas

Também é possível baixar as respostas brutas e lê-las numa segunda etapa.

```ipython3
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
Results in first page: 100
```

```ipython3
# Parse raw responses into a DataFrame
df_parsed = tjpa.cjsg_parse(brutos)

print(df_parsed.shape)
df_parsed.head(3)
```

```myst-ansi
(100, 21)
```
