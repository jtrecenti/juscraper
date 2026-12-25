# TJAC: Tribunal de Justiça do Acre

Raspador da consulta de jurisprudência de segundo grau (`cjsg`) do Tribunal de Justiça do Acre, que usa o sistema eSAJ. Este notebook mostra a busca, as colunas, uma ementa (o resumo da decisão), os filtros e o download separado da leitura.

Na tabela abaixo, *Yes* quer dizer que o método está disponível, e *No*, que não está.

| Feature                                                    | Available   |
|------------------------------------------------------------|-------------|
| cjsg                                                       | Yes         |
| baixar_acordao_por_processo / baixar_acordaos_por_processo | Yes         |
| cpopg                                                      | Yes         |
| vinculos                                                   | Yes         |
| cposg                                                      | No          |

## Busca básica

```ipython3
import juscraper as jus

tjac = jus.scraper('tjac')
```

```ipython3
df = tjac.cjsg('dano moral', paginas=range(1, 3))
print(df.shape)
df.head(3)
```

```myst-ansi
(40, 12)
```

```myst-ansi
Baixando CJSG TJAC: 100%|██████████| 2/2 [00:01<00:00,  1.49s/it]
Processando documentos: 100%|██████████| 2/2 [00:00<00:00, 107.75it/s]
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
EMBARGOS DE DECLARAÇÃO EM APELAÇÃO CÍVEL. AÇÃO CIVIL PÚBLICA. ESCOLA ESTADUAL INDÍGENA NISHIUAKÁ. CONSTRUÇÃO, ESTRUTURAÇÃO E EQUIPAGEM DE UNIDADE ESCOLAR. ACÓRDÃO EMBARGADO QUE, APESAR DE IDENTIFICAR CORRETAMENTE A DEMANDA NO RELATÓRIO, DESENVOLVE FUNDAMENTAÇÃO SOBRE OBJETO E FATOS ESTRANHOS AOS AUT
```

## Filtros

É possível filtrar por data de julgamento, data de publicação, tipo de decisão e outros campos.

```ipython3
df_filtered = tjac.cjsg(
    'direito',
    data_julgamento_inicio='01/01/2024',
    data_julgamento_fim='30/06/2024',
    paginas=1,
)
print(df_filtered.shape)
df_filtered.head(3)
```

```myst-ansi
(20, 12)
```

```myst-ansi
Processando documentos: 100%|██████████| 1/1 [00:00<00:00, 135.34it/s]
```

## Baixar e ler em etapas separadas

Também é possível baixar os arquivos HTML brutos (as páginas do jeito que o site entrega) e lê-los numa etapa separada.

```ipython3
import tempfile, os

tmp = tempfile.mkdtemp()
pasta = tjac.cjsg_download('direito', paginas=1, diretorio=tmp)
print('Downloaded to:', pasta)
print('Files:', os.listdir(pasta))
```

```myst-ansi
Downloaded to: /var/folders/rv/jfmtd5hx5kv11464k5s9yjg80000gn/T/tmp1_v8m4_z/cjsg/20261224105135_xqi4cr3f
Files: ['cjsg_00001.html']
```

```ipython3
df_parsed = tjac.cjsg_parse(pasta)
print(df_parsed.shape)
df_parsed.head(3)
```

```myst-ansi
(20, 12)
```

```myst-ansi
Processando documentos: 100%|██████████| 1/1 [00:00<00:00, 263.51it/s]
```
