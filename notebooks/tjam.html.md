# TJAM: Tribunal de Justiça do Amazonas

Raspador da consulta de jurisprudência de segundo grau e das turmas recursais (`cjsg`) do Tribunal de Justiça do Amazonas, que usa o sistema eSAJ. Este notebook mostra a busca, as colunas, uma ementa (o resumo da decisão), os filtros e o download separado da leitura.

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
(20, 12)
```

```myst-ansi
Baixando CJSG TJAM: 100%|██████████| 2/2 [00:01<00:00,  1.28s/it]
Processando documentos: 100%|██████████| 2/2 [00:00<00:00, 239.44it/s]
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
(10, 12)
```

```myst-ansi
Processando documentos: 100%|██████████| 1/1 [00:00<00:00, 222.62it/s]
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
Downloaded to: /var/folders/rv/jfmtd5hx5kv11464k5s9yjg80000gn/T/tmp1raxnj9i/cjsg/20261224105203_85pdc5w8
Files: ['cjsg_00001.html']
```

```ipython3
df_parsed = tjam.cjsg_parse(pasta)
print(df_parsed.shape)
df_parsed.head(3)
```

```myst-ansi
(10, 12)
```

```myst-ansi
Processando documentos: 100%|██████████| 1/1 [00:00<00:00, 297.72it/s]
```
