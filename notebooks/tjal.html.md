# TJAL: Tribunal de Justiça de Alagoas

Raspador da consulta de jurisprudência de segundo grau e das turmas recursais (`cjsg`) do Tribunal de Justiça de Alagoas, que usa o sistema eSAJ. Este notebook mostra a busca, as colunas, uma ementa (o resumo da decisão), os filtros e o download separado da leitura.

| Funcionalidade   | Disponível   |
|------------------|--------------|
| cjsg             | Sim          |
| cpopg            | Sim          |
| cposg            | Não          |

## Busca básica

```ipython3
import juscraper as jus

tjal = jus.scraper('tjal')
```

```ipython3
df = tjal.cjsg('dano moral', paginas=range(1, 3))
print(df.shape)
df.head(3)
```

```myst-ansi
(40, 12)
```

```myst-ansi
Baixando CJSG TJAL: 100%|██████████| 2/2 [00:01<00:00,  1.88s/it]
Processando documentos: 100%|██████████| 2/2 [00:00<00:00, 105.02it/s]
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
DIREITO DO CONSUMIDOR E PROCESSUAL CIVIL. APELAÇÕES CÍVEIS. NEGATIVAÇÃO INDEVIDA. CONTRATAÇÃO NÃO COMPROVADA. ÔNUS PROBATÓRIO DA INSTITUIÇÃO FINANCEIRA. DOCUMENTOS UNILATERAIS INSUFICIENTES. INEXISTÊNCIA DO DÉBITO E NULIDADE CONTRATUAL. DANO MORAL IN RE IPSA. MAJORAÇÃO DA INDENIZAÇÃO. PARCIAL PROVIM
```

## Filtros

É possível filtrar por data de julgamento, data de publicação, tipo de decisão e outros campos.

```ipython3
df_filtered = tjal.cjsg(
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
Processando documentos: 100%|██████████| 1/1 [00:00<00:00, 243.61it/s]
```

## Baixar e ler em etapas separadas

Também é possível baixar os arquivos HTML brutos (as páginas do jeito que o site entrega) e lê-los numa etapa separada.

```ipython3
import tempfile, os

tmp = tempfile.mkdtemp()
pasta = tjal.cjsg_download('direito', paginas=1, diretorio=tmp)
print('Downloaded to:', pasta)
print('Files:', os.listdir(pasta))
```

```myst-ansi
Downloaded to: /var/folders/rv/jfmtd5hx5kv11464k5s9yjg80000gn/T/tmpg49qo8cy/cjsg/20261224105150_eksjrcj5
Files: ['cjsg_00001.html']
```

```ipython3
df_parsed = tjal.cjsg_parse(pasta)
print(df_parsed.shape)
df_parsed.head(3)
```

```myst-ansi
(20, 12)
```

```myst-ansi
Processando documentos: 100%|██████████| 1/1 [00:00<00:00, 191.13it/s]
```
