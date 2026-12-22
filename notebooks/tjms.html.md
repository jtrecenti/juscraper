# TJMS: Tribunal de Justiça de Mato Grosso do Sul

Raspador das buscas de jurisprudência do Tribunal de Justiça de Mato Grosso do Sul, de segundo grau (`cjsg`) e de primeiro grau (`cjpg`), e dos PDFs das decisões que elas devolvem. O tribunal usa o sistema eSAJ. Este notebook mostra as duas buscas, os filtros, o download separado da leitura e o download dos PDFs das sentenças.

| Funcionalidade                     | Disponível   |
|------------------------------------|--------------|
| cjsg                               | Sim          |
| cjpg                               | Sim          |
| baixar_acordao / baixar_acordaos   | Sim          |
| baixar_sentenca / baixar_sentencas | Sim          |
| cpopg                              | Não          |
| cposg                              | Não          |

## Busca básica

```ipython3
import juscraper as jus

tjms = jus.scraper('tjms')
```

```ipython3
df = tjms.cjsg('dano moral', paginas=range(1, 3))
print(df.shape)
df.head(3)
```

```myst-ansi
(200, 10)
```

```myst-ansi
Baixando CJSG TJMS: 100%|██████████| 2/2 [00:01<00:00,  1.74s/it]
Processando documentos: 100%|██████████| 2/2 [00:00<00:00, 10.62it/s]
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
DIREITO PROCESSUAL CIVIL. AGRAVO INTERNO. RECURSO ESPECIAL. CONTA VINCULADA AO PASEP. DISTRIBUIÇÃO DO ÔNUS DA PROVA. TEMA REPETITIVO 1.300 DO STJ. LANÇAMENTOS REGISTRADOS SOB A RUBRICA FOPAG. PRETENSÃO DE REEXAME DA NATUREZA DAS MOVIMENTAÇÕES. IMPOSSIBILIDADE DE REEXAME FÁTICO-PROBATÓRIO. CONFORMIDA
```

## Filtros

É possível filtrar por data de julgamento, data de publicação, tipo de decisão e outros campos.

```ipython3
df_filtered = tjms.cjsg(
    'direito',
    data_julgamento_inicio='01/01/2024',
    data_julgamento_fim='30/06/2024',
    paginas=1,
)
print(df_filtered.shape)
df_filtered.head(3)
```

```myst-ansi
(100, 10)
```

```myst-ansi
Processando documentos: 100%|██████████| 1/1 [00:00<00:00, 15.07it/s]
```

## Baixar e ler em etapas separadas

Também é possível baixar os arquivos HTML brutos (as páginas do jeito que o site entrega) e lê-los numa etapa separada.

```ipython3
import tempfile, os

tmp = tempfile.mkdtemp()
pasta = tjms.cjsg_download('direito', paginas=1, diretorio=tmp)
print('Downloaded to:', pasta)
print('Files:', os.listdir(pasta))
```

```myst-ansi
Downloaded to: /var/folders/rv/jfmtd5hx5kv11464k5s9yjg80000gn/T/tmpwusew_y1/cjsg/20261115215445
Files: ['cjsg_00001.html']
```

```ipython3
df_parsed = tjms.cjsg_parse(pasta)
print(df_parsed.shape)
df_parsed.head(3)
```

```myst-ansi
(100, 10)
```

```myst-ansi
Processando documentos: 100%|██████████| 1/1 [00:00<00:00, 13.88it/s]
```

## Decisões de primeiro grau (`cjpg`)

`cjpg()` busca as decisões de primeiro grau (sentenças) do TJMS. Diferente do `cjsg`, aqui `pesquisa` pode ficar vazia, para buscar só por filtros (por exemplo `classe`, `vara`, `data_julgamento_inicio`). Cada linha traz o texto da decisão em `decisao` e os códigos que `baixar_sentencas` usa para baixar o PDF.

```ipython3
sentencas = tjms.cjpg('dano moral', paginas=1)
print(sentencas.shape)
sentencas.head(3)
```

```myst-ansi
(10, 13)
```

```myst-ansi
Baixando documentos: 100%|██████████| 1/1 [00:00<?, ?it/s]
Processando documentos: 100%|██████████| 1/1 [00:00<00:00, 53.33it/s]
```

## PDFs das sentenças (`baixar_sentencas`)

`baixar_sentencas()` baixa o PDF da sentença de cada linha do `cjpg`, sem login nem captcha (o teste que alguns sites usam para barrar robôs), e acrescenta as colunas `caminho_sentenca` (`None` quando o download falhou) e `motivo_falha`. `baixar_sentenca()` baixa uma sentença só.

```ipython3
pdfs = tjms.baixar_sentencas(sentencas.head(3), diretorio=tmp)
pdfs[['id_processo', 'caminho_sentenca', 'motivo_falha']]
```
