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
(10, 13)
```

```myst-ansi
Baixando páginas TJRO: 100%|██████████| 1/1 [00:00<00:00, 21290.88it/s]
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
(10, 13)
```

```myst-ansi
Baixando páginas TJRO: 100%|██████████| 1/1 [00:00<00:00, 16384.00it/s]
```

## Ver uma ementa

```ipython3
print(df['ementa'].iloc[0][:300])
```

```myst-ansi
Ementa:
DIREITO DO CONSUMIDOR. RECURSO INOMINADO. INDENIZAÇÃO POR DANO MORAL. INSCRIÇÃO INDEVIDA EM ÓRGÃO DE PROTEÇÃO AO CRÉDITO. EXISTÊNCIA DE APONTAMENTO PRÉVIO LEGÍTIMO. INCIDÊNCIA DA SÚMULA 385 DO STJ. SENTENÇA MANTIDA. RECURSO NÃO PROVIDO.
1. Recurso Inominado interposto pelo autor em face da s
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
(10, 13)
```

```myst-ansi
Baixando páginas TJRO: 100%|██████████| 1/1 [00:00<00:00, 23831.27it/s]
```

## Linhas repetidas

Às vezes o portal indexa a mesma decisão duas vezes, como dois documentos com identificadores diferentes (`_id` e `id_processo_documento` na resposta bruta) e conteúdo idêntico. Os dois voltam na busca, um ao lado do outro; por isso, `cjsg` pode devolver linhas iguais em todas as colunas. Quando o par cai na divisa entre duas páginas, a linha repetida aparece em duas páginas seguidas. Medição de 16/11/2026: 4 pares assim nos primeiros 400 resultados de `'dano moral'`, sem nenhum `_id` repetido.

O raspador devolve o que o portal devolve. A coluna `id_documento` traz o `_id` de cada documento, e assim as duas linhas de um par só diferem nela: um `id_documento` repetido seria o mesmo documento baixado duas vezes, e linhas iguais com identificadores diferentes são duplicatas do próprio portal. Se você precisa de uma linha por decisão, tire as duplicatas com `df.drop_duplicates(subset=df.columns.drop('id_documento'))`.
