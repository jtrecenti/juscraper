# TJAM: Tribunal de Justiça do Amazonas

Raspador da consulta de jurisprudência de segundo grau (`cjsg`) do Tribunal de Justiça do Amazonas, que usa o sistema eSAJ. Este notebook mostra a busca, as colunas, uma ementa (o resumo da decisão), os filtros e o download separado da leitura.

| Funcionalidade   | Disponível   |
|------------------|--------------|
| cjsg             | Sim          |
| cpopg            | Sim          |
| cposg            | Não          |

## Busca básica

```ipython3
import juscraper as jus

tjam = jus.scraper('tjam')
```

```ipython3
df = tjam.cjsg('dano moral', paginas=range(1, 3))
print(df.shape)
df.head(3)
```

```myst-ansi
(20, 10)
```

```myst-ansi
Baixando CJSG TJAM: 100%|██████████| 2/2 [00:01<00:00,  1.29s/it]
Processando CJSG TJAM: 100%|██████████| 2/2 [00:00<00:00, 38.67it/s]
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
APELAÇÕES CÍVEIS. DIREITO CIVIL. DIREITO CONSUMERISTA. PLANO DE SAÚDE. RECUSA DE ATENDIMENTO NA REDE CREDENCIADA. FALHA NA PRESTAÇÃO DO SERVIÇO. DANO MORAL ARBITRADO EM FAVOR DO MENOR AUTOR-APELANTE E DE SUA GENITORA. RECURSO DE APELAÇÃO MANEJADO APENAS PELO MENOR. MAJORAÇÃO. POSSIBILIDADE. PRIMEIRO
```

## Filtros

É possível filtrar por data de julgamento, data de publicação, tipo de decisão e outros campos.

```ipython3
df_filtered = tjam.cjsg(
    'direito',
    data_julgamento_inicio='01/01/2024',
    data_julgamento_fim='30/06/2024',
    paginas=1,
)
print(df_filtered.shape)
df_filtered.head(3)
```

```myst-ansi
(10, 10)
```

```myst-ansi
Processando CJSG TJAM: 100%|██████████| 1/1 [00:00<00:00, 42.78it/s]
```

## Baixar e ler em etapas separadas

Também é possível baixar os arquivos HTML brutos (as páginas do jeito que o site entrega) e lê-los numa etapa separada.

```ipython3
import tempfile, os

tmp = tempfile.mkdtemp()
pasta = tjam.cjsg_download('direito', paginas=1, diretorio=tmp)
print('Downloaded to:', pasta)
print('Files:', os.listdir(pasta))
```

```myst-ansi
Downloaded to: C:\Users\jtrec\AppData\Local\Temp\tmps2ze6xni\cjsg\20260409100832
Files: ['cjsg_00001.html']
```

```ipython3
df_parsed = tjam.cjsg_parse(pasta)
print(df_parsed.shape)
df_parsed.head(3)
```

```myst-ansi
(10, 10)
```

```myst-ansi
Processando CJSG TJAM: 100%|██████████| 1/1 [00:00<00:00, 28.65it/s]
```
