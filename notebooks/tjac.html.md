# TJAC: Tribunal de Justiça do Acre

Raspador da consulta de jurisprudência de segundo grau e das turmas recursais (`cjsg`) do Tribunal de Justiça do Acre, que usa o sistema eSAJ. Este notebook mostra a busca, as colunas, uma ementa (o resumo da decisão), os filtros e o download separado da leitura.

Na tabela abaixo, *Yes* quer dizer que o método está disponível, e *No*, que não está.

| Feature                                                    | Available   |
|------------------------------------------------------------|-------------|
| cjsg                                                       | Yes         |
| baixar_acordao_por_processo / baixar_acordaos_por_processo | Yes         |
| cpopg                                                      | Yes         |
| vinculos                                                   | Yes         |
| cposg                                                      | Yes         |
| cjpg                                                       | No          |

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
(40, 14)
```

```myst-ansi
Baixando CJSG TJAC: 100%|██████████| 2/2 [00:01<00:00,  1.55s/it]
Processando documentos: 100%|██████████| 2/2 [00:00<00:00, 39.56it/s]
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
JUÍZO DE RETRATAÇÃO. DIREITO CONSTITUCIONAL E CIVIL. JUIZADO ESPECIAL CÍVEL. PUBLICAÇÃO EM REDE SOCIAL. RETRATAÇÃO PÚBLICA E INDENIZAÇÃO POR DANOS MORAIS . LIBERDADE DE EXPRESSÃO. DIREITOS À HONRA E À IMAGEM. TEMA 837 DO STF. AUSÊNCIA DE INCOMPATIBILIDADE ENTRE O ACÓRDÃO RECORRIDO E A TESE DE REPERC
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
(20, 14)
```

```myst-ansi
Processando documentos: 100%|██████████| 1/1 [00:00<00:00, 52.29it/s]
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
Downloaded to: /var/folders/rv/jfmtd5hx5kv11464k5s9yjg80000gn/T/tmplg1ce78d/cjsg/20261226015248_slqw7wk1
Files: ['cjsg_00001.html']
```

```ipython3
df_parsed = tjac.cjsg_parse(pasta)
print(df_parsed.shape)
df_parsed.head(3)
```

```myst-ansi
(20, 14)
```

```myst-ansi
Processando documentos: 100%|██████████| 1/1 [00:00<00:00, 45.30it/s]
```
