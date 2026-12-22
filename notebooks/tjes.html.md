# TJES: Tribunal de Justiça do Espírito Santo

Notebook de exemplo dos raspadores de jurisprudência do TJES: `cjsg` (segundo grau) e `cjpg` (primeiro grau).

O raspador do TJES consulta a API pública em `sistemas.tjes.jus.br/consulta-jurisprudencia/`, que oferece cinco bases de busca (*cores* do Solr, o programa de busca do portal):

| Core                    | Descrição                                   | Método                               |
|-------------------------|---------------------------------------------|--------------------------------------|
| `pje1g`                 | Primeiro grau (PJe)                         | `cjpg()`                             |
| `pje2g`                 | Segundo grau (PJe)                          | `cjsg()`, **padrão**                 |
| `pje2g_mono`            | Decisões monocráticas de segundo grau (PJe) | `cjsg(core="pje2g_mono")`            |
| `legado`                | Segundo grau, sistema antigo                | `cjsg(core="legado")`                |
| `turma_recursal_legado` | Turmas recursais, sistema antigo (Projudi)  | `cjsg(core="turma_recursal_legado")` |

## Busca básica

```python
import juscraper as jus

# Create a TJES scraper
tjes = jus.scraper('tjes')
```

```python
# Search jurisprudence (default core: pje2g)
dados_cjsg = tjes.cjsg('dano moral', paginas=range(1, 3))

print(dados_cjsg.shape)
dados_cjsg.head(3)
```

```myst-ansi
(40, 23)
```

```myst-ansi
Baixando páginas TJES: 100%|██████████| 2/2 [00:01<00:00,  1.05it/s]
```

```python
# Available columns
dados_cjsg.columns.tolist()
```

```python
# Preview ementa
print(dados_cjsg['ementa'].iloc[0][:300])
```

```myst-ansi

DIREITO CIVIL E DO CONSUMIDOR. APELAÇÃO CÍVEL. RESPONSABILIDADE CIVIL. TRANSPORTE PÚBLICO. DESVIO DE ROTA. CAMINHADA ADICIONAL REDUZIDA. MERO ABORRECIMENTO. AUSÊNCIA DE DANO MORAL. REFORMA DA SENTENÇA. RECURSO PROVIDO.


I. CASO EM EXAME






Apelação cível interposta por VIAÇÃO GRANDE VITÓRIA S/A
```

## Filtros

O raspador do TJES aceita vários filtros: `relator`, `orgao_julgador`, `classe`, `jurisdicao`, `assunto`, intervalo de datas (`data_julgamento_inicio` / `data_julgamento_fim`), `busca_exata` e `ordenacao`.

```python
# Filter by date range and relator
dados_filtrados = tjes.cjsg(
    'direito',
    data_julgamento_inicio='2024-01-01',
    data_julgamento_fim='2024-06-30',
    relator='HELIMAR PINTO',
    paginas=1,
)

print(dados_filtrados.shape)
dados_filtrados[['processo', 'relator', 'classe', 'dt_juntada']].head(5)
```

```myst-ansi
(20, 23)
```

```myst-ansi
Baixando páginas TJES: 100%|██████████| 1/1 [00:00<00:00, 18893.26it/s]
```

## Outras bases (cores)

Por padrão, o raspador consulta `pje2g` (segundo grau). Para trocar de base, use o parâmetro `core`.

```python
# Search monocratic decisions (2nd instance)
dados_mono = tjes.cjsg('dano moral', core='pje2g_mono', paginas=1)

print(f"Monocratic results: {len(dados_mono)} rows")
dados_mono[['processo', 'relator', 'classe']].head(3)
```

```myst-ansi
Monocratic results: 20 rows
```

```myst-ansi
Baixando páginas TJES: 100%|██████████| 1/1 [00:00<00:00, 18315.74it/s]
```

## Primeiro grau (`cjpg`)

Use `cjpg()` para buscar decisões de primeiro grau (core `pje1g`). Ele aceita os mesmos filtros de `cjsg`, menos `core`.

Observação: `cjsg()` **não** aceita `core="pje1g"`; para o primeiro grau, use `cjpg()`.

```python
# Search first-instance decisions
dados_1g = tjes.cjpg('dano moral', paginas=1)

print(f"First instance results: {len(dados_1g)} rows")
dados_1g[['processo', 'relator', 'classe', 'dt_juntada']].head(5)
```

```myst-ansi
First instance results: 20 rows
```

```myst-ansi
Baixando páginas TJES: 100%|██████████| 1/1 [00:00<00:00, 16912.52it/s]
```

## Baixar e ler em etapas separadas

Para ter mais controle, use `cjsg_download` e `cjsg_parse` separadamente. Isso serve para guardar as respostas brutas ou examiná-las antes da leitura.

```python
# Download raw JSON responses
brutos = tjes.cjsg_download('direito', paginas=1)

# Inspect raw response structure
print(f"Pages downloaded: {len(brutos)}")
print(f"Keys in response: {list(brutos[0].keys())}")
print(f"Total results available: {brutos[0]['total']}")
print(f"Docs in this page: {len(brutos[0]['docs'])}")
```

```myst-ansi
Pages downloaded: 1
Keys in response: ['core_used', 'docs', 'facets', 'page', 'per_page', 'total', 'total_pages']
Total results available: 221610
Docs in this page: 20
```

```myst-ansi
Baixando páginas TJES: 100%|██████████| 1/1 [00:00<00:00, 21183.35it/s]
```

```python
# Parse into DataFrame
df = tjes.cjsg_parse(brutos)
df.head(3)
```
