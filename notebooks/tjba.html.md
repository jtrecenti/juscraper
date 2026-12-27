# TJBA: Tribunal de Justiça do Estado da Bahia

Raspador da busca de jurisprudência do TJBA (`cjsg`). Este notebook mostra a busca, as colunas, uma ementa (o resumo da decisão), os filtros por data e por tipo de decisão, o inteiro teor e o download separado da leitura.

| Funcionalidade   | Disponível   |
|------------------|--------------|
| cjsg             | Sim          |
| baixar_acordaos  | Sim          |
| cpopg            | Não          |
| cposg            | Não          |

## Busca básica

```ipython3
import juscraper as jus

tjba = jus.scraper('tjba')

df = tjba.cjsg('dano moral', paginas=1)
print(df.shape)
df.head(3)
```

```myst-ansi
(250, 14)
```

```myst-ansi
MonocraticasDeForaWarning: TJBA: na busca com termo, o portal deixa de fora as decisões monocráticas do PJe, publicadas de 2020 em diante, mesmo com os dois tipos ligados. Para tê-las, busque também com tipo_acordaos=False.
  df = tjba.cjsg('dano moral', paginas=1)
```

## Colunas disponíveis

```ipython3
df.columns.tolist()
```

## Ver uma ementa

```ipython3
print(df['ementa'].iloc[0][:120])
```

```myst-ansi
  PODER JUDICIÁRIO TRIBUNAL  DE JUSTIÇA DO ESTADO DA BAHIA   6ª Turma Recursal  Processo: RECURSO INOMINADO CÍVEL n. 800
```

## Filtros

O TJBA permite filtrar por intervalo de datas de publicação.

```ipython3
df_filtrado = tjba.cjsg(
    'direito',
    data_publicacao_inicio='2024-01-01',
    data_publicacao_fim='2024-06-30',
    paginas=1,
)
print(df_filtrado.shape)
df_filtrado.head(3)
```

```myst-ansi
(250, 14)
```

```myst-ansi
MonocraticasDeForaWarning: TJBA: na busca com termo, o portal deixa de fora as decisões monocráticas do PJe, publicadas de 2020 em diante, mesmo com os dois tipos ligados. Para tê-las, busque também com tipo_acordaos=False.
  df_filtrado = tjba.cjsg(
```

## Filtro por tipo de decisão

É possível filtrar pela instância (2º grau, turmas recursais) e pelo tipo de decisão: `tipo_decisoes_monocraticas=False` traz só os acórdãos, e `tipo_acordaos=False`, só as decisões monocráticas, isto é, de um só juiz.

O filtro segue o rótulo do portal, que chama de monocráticas também os acórdãos das Câmaras vindos do SAJ, publicados de 2012 a junho de 2022. A busca só de acórdãos que alcança esse período os deixa de fora e avisa.

```ipython3
# Só os acórdãos do 2º grau, depois do período do SAJ
df_acordaos = tjba.cjsg(
    'direito',
    turmas_recursais=False,
    tipo_decisoes_monocraticas=False,
    data_publicacao_inicio='2025-01-01',
    data_publicacao_fim='2025-12-31',
    paginas=1,
)
print(df_acordaos.shape)
df_acordaos['tipo_decisao'].value_counts()
```

```myst-ansi
(250, 14)
```

## Inteiro teor

A coluna `inteiro_teor` traz o texto inteiro onde a busca o entrega: nas decisões do Projudi (Turmas Recursais), do SAJ (Câmaras, até 2022) e nas monocráticas do PJe. Nos acórdãos do PJe, ela vem vazia, porque a busca só traz o cabeçalho, a ementa e o acórdão. O relatório e o voto vêm por `baixar_acordaos`, que grava um arquivo por decisão.

```ipython3
import tempfile

sem_texto = df_acordaos[df_acordaos['inteiro_teor'].isna()].head(2)
baixados = tjba.baixar_acordaos(sem_texto, diretorio=tempfile.mkdtemp())
baixados[['processo', 'motivo_falha']].assign(arquivo=baixados['caminho_acordao'].str.split('/').str[-1])
```

## Baixar e ler em etapas separadas

```ipython3
# Download raw results
brutos = tjba.cjsg_download('direito', paginas=1)

# Inspect raw response structure
print(type(brutos), len(brutos))
print(brutos[0]['data']['filter'].keys())

# Parse into DataFrame
df_parsed = tjba.cjsg_parse(brutos)
df_parsed.head(3)
```

```myst-ansi
<class 'list'> 1
dict_keys(['decisoes', 'relatores', 'orgaos', 'classes', 'pageCount', 'itemCount'])
```

```myst-ansi
MonocraticasDeForaWarning: TJBA: na busca com termo, o portal deixa de fora as decisões monocráticas do PJe, publicadas de 2020 em diante, mesmo com os dois tipos ligados. Para tê-las, busque também com tipo_acordaos=False.
  brutos = tjba.cjsg_download('direito', paginas=1)
```
