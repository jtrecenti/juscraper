# TJRO: Tribunal de Justiça de Rondônia

Raspador de jurisprudência do TJRO, pela API do Elasticsearch (o programa de busca) do sistema JURIS. Este notebook mostra a busca (`cjsg`), o download separado da leitura, uma ementa (o resumo da decisão), os filtros e as linhas repetidas que o portal às vezes devolve.

| Funcionalidade   | Disponível   |
|------------------|--------------|
| cjsg             | Sim          |
```ipython3
import juscraper as jus

tjro = jus.scraper('tjro')
```

## Busca básica

```ipython3
df = tjro.cjsg('dano moral', paginas=1)

print(df.shape)
df.head(3)
```

```myst-ansi
(100, 18)
```

## Baixar e ler em etapas separadas

`cjsg` é `cjsg_download` seguido de `cjsg_parse`. Chamar os dois separadamente permite guardar as respostas brutas antes da leitura.

```ipython3
brutos = tjro.cjsg_download('dano moral', paginas=1)
df_parsed = tjro.cjsg_parse(brutos)

print(df_parsed.shape)
df_parsed.head(3)
```

```myst-ansi
(100, 18)
```

## Ver uma ementa

A busca traz, por padrão, a ementa e o acórdão de cada julgamento, cada um numa linha (coluna `tipo`). A ementa sai na coluna `ementa`.

```ipython3
print(df.loc[df['tipo'] == 'EMENTA', 'ementa'].iloc[0][:300])
```

```myst-ansi
Ementa:
DIREITO DO CONSUMIDOR. RECURSO INOMINADO. INDENIZAÇÃO POR DANO MORAL. INSCRIÇÃO INDEVIDA EM ÓRGÃO DE PROTEÇÃO AO CRÉDITO. EXISTÊNCIA DE APONTAMENTO PRÉVIO LEGÍTIMO. INCIDÊNCIA DA SÚMULA 385 DO STJ. SENTENÇA MANTIDA. RECURSO NÃO PROVIDO.
1. Recurso Inominado interposto pelo autor em face da s
```

## O documento inteiro

O filtro `tipo` escolhe os documentos: `EMENTA`, `ACÓRDÃO`, `DECISÃO` (monocrática), `SENTENÇA` e `VOTO`, sempre em maiúsculas e com acento. O padrão é `['EMENTA', 'ACÓRDÃO']`; só as ementas, `tipo=['EMENTA']`. Cada documento vem numa linha. A ementa sai na coluna `ementa`; o documento inteiro dos outros tipos, do cabeçalho à assinatura, sai em `inteiro_teor`.

Para ter a ementa e o acórdão de um processo, busque pelo número com os dois tipos. O `id_documento_principal` da ementa é o `id_processo_documento` do acórdão. Cada sistema do tribunal (`sistema_origem`) numera os seus documentos, e por isso as duas linhas se juntam pelo sistema e pelo id.

```ipython3
docs = tjro.cjsg('', numero_processo='7003741-17.2026.8.22.0005', tipo=['EMENTA', 'ACÓRDÃO'])
ementas = docs[docs['tipo'] == 'EMENTA']
acordaos = docs[docs['tipo'] == 'ACÓRDÃO']
pares = ementas.merge(
    acordaos[['sistema_origem', 'id_processo_documento', 'inteiro_teor']],
    left_on=['sistema_origem', 'id_documento_principal'],
    right_on=['sistema_origem', 'id_processo_documento'],
    suffixes=('', '_acordao'),
)

print(len(pares['ementa'].iloc[0]), 'caracteres na ementa e', len(pares['inteiro_teor_acordao'].iloc[0]), 'no acórdão')
print(pares['inteiro_teor_acordao'].iloc[0][-250:])
```

```myst-ansi
3438 caracteres na ementa e 16925 no acórdão
 julgamentos, em, PRELIMINAR REJEITADA. NO MÉRITO, RECURSO NÃO PROVIDO, COM ADEQUAÇÃO DE OFÍCIOS DOS CONSECTÁRIOS LEGAIS, NOS TERMOS DO VOTO DO RELATOR, POR UNANIMIDADE.
Porto Velho, 09 de novembro de 2026
Juiz Convocado HARUO MIZUSAKI
Relator
Rodapé
```

## Filtros

Filtros disponíveis: `tipo` (lista), `numero_processo`, `relator`, `orgao_julgador`, `orgao_julgador_colegiado`, `classe`, `instancia`, `termo_exato` (bool, isto é, `True` ou `False`) e o intervalo de datas `data_julgamento_inicio` / `data_julgamento_fim`.

Os nomes antigos `nr_processo`, `magistrado`, `classe_judicial` e `data_inicio` / `data_fim` foram removidos na versão 0.7.0 e levantam `TypeError`.

```ipython3
df_filtered = tjro.cjsg(
    'direito',
    data_julgamento_inicio='2024-01-01',
    data_julgamento_fim='2024-06-30',
    paginas=1,
)

print(df_filtered.shape)
df_filtered.head(3)
```

```myst-ansi
(100, 18)
```

## Linhas repetidas

Às vezes o portal indexa a mesma decisão duas vezes, como dois documentos com identificadores diferentes (`_id` e `id_processo_documento` na resposta bruta) e conteúdo idêntico. Os dois voltam na busca, um ao lado do outro; por isso, `cjsg` pode devolver linhas iguais em todas as colunas. Quando o par cai na divisa entre duas páginas, a linha repetida aparece em duas páginas seguidas. Medição de 16/11/2026: 4 pares assim nas primeiras 400 ementas de `'dano moral'`, sem nenhum `_id` repetido.

O raspador devolve o que o portal devolve. A coluna `id_documento` traz o `_id` de cada documento, e `id_processo_documento`, o número do documento; as duas linhas de um par só diferem nessas duas colunas. Um `id_documento` repetido seria o mesmo documento baixado duas vezes, e linhas iguais com identificadores diferentes são duplicatas do próprio portal. Se você precisa de uma linha por decisão, tire as duplicatas com `df.drop_duplicates(subset=df.columns.drop(['id_documento', 'id_processo_documento']))`.
