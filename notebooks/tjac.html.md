# TJAC: Tribunal de Justiça do Acre

Raspador da consulta de jurisprudência de segundo grau (`cjsg`) do Tribunal de Justiça do Acre, que usa o sistema eSAJ. Este notebook mostra a busca, as colunas, uma ementa (o resumo da decisão), os filtros e o download separado da leitura.

Na tabela abaixo, *Yes* quer dizer que o método está disponível, e *No*, que não está.

| Feature                                                    | Available   |
|------------------------------------------------------------|-------------|
| cjsg                                                       | Yes         |
| baixar_acordao_por_processo / baixar_acordaos_por_processo | Yes         |
| cpopg                                                      | Yes         |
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
(40, 10)
```

```myst-ansi
Baixando CJSG TJAC: 100%|██████████| 2/2 [00:01<00:00,  1.48s/it]
Processando CJSG TJAC: 100%|██████████| 2/2 [00:00<00:00, 19.34it/s]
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
CIVIL. PROCESSO CIVIL. APELAÇÃO CÍVEL. BUSCA E APREENSÃO. ALIENAÇÃO FIDUCIÁRIA EM GARANTIA. INADIMPLEMENTO CONTRATUAL. NOTIFICAÇÃO EXTRAJUDICIAL. PURGAÇÃO DA MORA. PAGAMENTO INTEGRAL DA DÍVIDA. DECRETO-LEI Nº 911/69, ARTS. 2º, §2º, E 3º, §§1º E 2º. ALEGAÇÃO DE ABUSO DE DIREITO E VIOLAÇÃO À BOA-FÉ OB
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
(20, 10)
```

```myst-ansi
Processando CJSG TJAC: 100%|██████████| 1/1 [00:00<00:00, 13.16it/s]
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
Downloaded to: C:\Users\jtrec\AppData\Local\Temp\tmpez3zkxep\cjsg\20260409100826
Files: ['cjsg_00001.html']
```

```ipython3
df_parsed = tjac.cjsg_parse(pasta)
print(df_parsed.shape)
df_parsed.head(3)
```

```myst-ansi
(20, 10)
```

```myst-ansi
Processando CJSG TJAC: 100%|██████████| 1/1 [00:00<00:00, 24.95it/s]
```
