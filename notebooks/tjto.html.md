# TJTO: Tribunal de Justiça do Estado do Tocantins

Raspador da busca de jurisprudência do TJTO, de segundo grau e das turmas recursais (`cjsg`) e de primeiro grau (`cjpg`). Este notebook mostra a busca, as colunas, os campos de um resultado, o texto das decisões, os filtros e tipos de documento e o download separado da leitura.

| Funcionalidade                                           | Situação         |
|----------------------------------------------------------|------------------|
| cjsg (acórdãos, 2º grau e turmas recursais)              | Disponível       |
| cjsg (decisões monocráticas, 2º grau e turmas recursais) | Disponível       |
| cjpg (sentenças, 1º grau)                                | Disponível       |
| cjsg_ementa (ementa de um documento pelo UUID)           | Disponível       |
| cpopg                                                    | Não implementado |
| cposg                                                    | Não implementado |

O portal de busca fica atrás de um WAF da AWS (um filtro que bloqueia acessos automáticos), que bloqueia um IP depois de cerca de 7 buscas seguidas e o libera de novo depois de 10 minutos ou mais. Cada página é uma busca; por isso, este notebook pede uma só página por chamada e reaproveita cada resultado em várias células. Quando o WAF bloqueia antes de qualquer página, a chamada levanta `BotChallengeBlockedError`; quando bloqueia no meio da paginação, levanta `ColetaParcialError`, com as páginas já baixadas em `.resultado`.

## Busca básica (2º grau e turmas recursais)

```ipython3
import juscraper as jus

tjto = jus.scraper('tjto')

dados_cjsg = tjto.cjsg('dano moral', paginas=1)
print(dados_cjsg.shape)
dados_cjsg.head(3)
```

```myst-ansi
(100, 12)
```

## Colunas disponíveis

```ipython3
dados_cjsg.columns.tolist()
```

## Campos de um resultado

O texto vem na própria busca, sem pedido a mais. Nos acórdãos, a ementa sai em `ementa`; nas decisões monocráticas e nas sentenças, a decisão inteira, até a assinatura, sai em `inteiro_teor`. A outra coluna fica vazia (`None`). O `cjsg_ementa(uuid)` busca a mesma ementa no portal, um pedido por documento, para quando só se tem o `uuid`.

```ipython3
row = dados_cjsg.iloc[0]
print(f"Processo: {row['processo']}")
print(f"Classe: {row['classe']}")
print(f"Relator: {row['relator']}")
print(f"Competencia: {row['competencia']}")
print(f"Data Julgamento: {row['data_julgamento']}")
print(f"Ementa: {row['ementa'][:300]}...")
```

```myst-ansi
Processo: 0017731-25.2026.8.27.2700
Classe: Conflito de competência cível
Relator: ANGELA MARIA RIBEIRO PRUDENTE
Competencia: TRIBUNAL PLENO
Data Julgamento: 2026-10-15
Ementa: EMENTA: DIREITO PROCESSUAL CIVIL. CONFLITO NEGATIVO DE COMPETÊNCIA. AGRAVO DE INSTRUMENTO EM AÇÃO DEMARCATÓRIA E DIVISÓRIA C/C MANUTENÇÃO DE POSSE. IMÓVEL PARTICULAR. COMPETÊNCIA INTERNA DO TRIBUNAL. TEORIA DA ASSERÇÃO. PEDIDO E CAUSA DE PEDIR. NATUREZA CIVIL E REAL DA CONTROVÉRSIA. PARTICIPAÇÃO DE ...
```

## Filtros e tipos de documento

É possível filtrar por intervalo de datas de julgamento e escolher o tipo de documento: `acordaos` (padrão), `decisoes` (decisões monocráticas) ou `sentencas`. A coluna `instancia` separa o tribunal das turmas recursais, e `turmas_recursais=False` ou `segundo_grau=False` deixa um dos dois de fora. A ordem é definida por `ordenacao`: `"DESC"` (mais recentes primeiro, o padrão), `"ASC"` ou `"RELEV"`.

```ipython3
dados_decisoes = tjto.cjsg(
    'direito',
    paginas=1,
    tipo_documento='decisoes',
    turmas_recursais=False,
    data_julgamento_inicio='01/01/2025',
    data_julgamento_fim='30/06/2025',
)
print(dados_decisoes.shape)
print(dados_decisoes['inteiro_teor'].str.len().describe())
dados_decisoes[['processo', 'classe', 'data_julgamento']].head(3)
```

```myst-ansi
(100, 12)
count      100.00000
mean      8846.03000
std       3716.26728
min       1173.00000
25%       6346.25000
50%       8790.50000
75%      11359.00000
max      20348.00000
Name: inteiro_teor, dtype: float64
```

## Busca de primeiro grau (`cjpg`) e download separado da leitura

Use `cjpg()` para buscar a jurisprudência de primeiro grau; ele aceita os mesmos parâmetros de `cjsg()`, menos os das instâncias, e traz sentenças por padrão. Os dois fazem um download seguido de uma leitura, e as duas etapas também existem sozinhas: `cjpg_download()` devolve as páginas HTML brutas e `cjpg_parse()` as transforma no mesmo DataFrame (`cjsg_download()` e `cjsg_parse()` fazem o mesmo no 2º grau).

```ipython3
brutos = tjto.cjpg_download('direito', paginas=1)
print(f"Pages downloaded: {len(brutos)}")
print(f"Raw HTML size (page 1): {len(brutos[0])} chars")

dados_cjpg = tjto.cjpg_parse(brutos)
print(f"\nParsed shape: {dados_cjpg.shape}")
dados_cjpg.head(3)
```

```myst-ansi
Pages downloaded: 1
Raw HTML size (page 1): 2824020 chars

Parsed shape: (100, 12)
```
