# TJCE: Tribunal de Justiça do Ceará

Raspador da consulta de jurisprudência de segundo grau e das turmas recursais (`cjsg`) do Tribunal de Justiça do Ceará, que usa o sistema eSAJ. Este notebook mostra a busca, as colunas, uma ementa (o resumo da decisão), os filtros e o download separado da leitura.

Na tabela abaixo, *Yes* quer dizer que o método está disponível, e *No*, que não está.

| Feature                          | Available   |
|----------------------------------|-------------|
| cjsg                             | Yes         |
| baixar_acordao / baixar_acordaos | Yes         |
| cpopg                            | Yes         |
| vinculos                         | Yes         |
| cposg                            | Yes         |
| cjpg                             | No          |

## Busca básica

```python
import juscraper as jus

tjce = jus.scraper('tjce')
```

```python
df = tjce.cjsg('dano moral', paginas=1)
print(df.shape)
df.head(3)
```

## Colunas disponíveis

```python
df.columns.tolist()
```

## Ver uma ementa

```python
print(df['ementa'].iloc[0][:300])
```

## Filtros

É possível filtrar por data de julgamento, data de publicação, tipo de decisão e outros campos.

```python
df_filtered = tjce.cjsg(
    'direito',
    data_julgamento_inicio='01/01/2024',
    data_julgamento_fim='30/06/2024',
    paginas=1,
)
print(df_filtered.shape)
df_filtered.head(3)
```

## Baixar e ler em etapas separadas

Também é possível baixar os arquivos HTML brutos (as páginas do jeito que o site entrega) e lê-los numa etapa separada.

```python
import tempfile, os

tmp = tempfile.mkdtemp()
pasta = tjce.cjsg_download('direito', paginas=1, diretorio=tmp)
print('Downloaded to:', pasta)
print('Files:', os.listdir(pasta))
```

```python
df_parsed = tjce.cjsg_parse(pasta)
print(df_parsed.shape)
df_parsed.head(3)
```
