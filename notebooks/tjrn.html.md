# TJRN: Tribunal de Justiça do Rio Grande do Norte

Raspador de jurisprudência do TJRN, pela API do Elasticsearch (o programa de busca do portal). Este notebook mostra a busca (`cjsg`), as colunas, uma ementa (o resumo da decisão), o texto completo, os filtros e a busca no inteiro teor.

| Funcionalidade   | Disponível   |
|------------------|--------------|
| cjsg             | Sim          |
```ipython3
import juscraper as jus

tjrn = jus.scraper('tjrn')
```

## Busca básica

```ipython3
df = tjrn.cjsg('dano moral', paginas=range(1, 3))

print(df.shape)
df.head(3)
```

```myst-ansi
(20, 17)
```

```myst-ansi
TermoSoNaEmentaWarning: TJRN: o termo é procurado na ementa, e só os acórdãos e umas poucas monocráticas de 2008 têm uma: a busca perde as monocráticas e as sentenças. Para buscar no texto da decisão, use buscar_em="inteiro_teor".
  df = tjrn.cjsg('dano moral', paginas=range(1, 3))
Baixando páginas TJRN: 100%|██████████| 2/2 [00:01<00:00,  1.39it/s]
```

## Colunas disponíveis

```ipython3
brutos = tjrn.cjsg_download('dano moral', paginas=1)
df_parsed = tjrn.cjsg_parse(brutos)

print(df_parsed.shape)
df_parsed.head(3)
```

```myst-ansi
(10, 17)
```

```myst-ansi
TermoSoNaEmentaWarning: TJRN: o termo é procurado na ementa, e só os acórdãos e umas poucas monocráticas de 2008 têm uma: a busca perde as monocráticas e as sentenças. Para buscar no texto da decisão, use buscar_em="inteiro_teor".
  brutos = tjrn.cjsg_download('dano moral', paginas=1)
```

## Ver uma ementa

```ipython3
print(df['ementa'].iloc[0].partition('EMENTA:')[2].strip()[:300])
```

```myst-ansi
DIREITO DO CONSUMIDOR E PROCESSUAL CIVIL. APELAÇÃO CÍVEL. AÇÃO DE OBRIGAÇÃO DE FAZER CUMULADA COM INDENIZAÇÃO POR DANOS MORAIS. PRELIMINAR DE NÃO CONHECIMENTO PARCIAL DO RECURSO POR AUSÊNCIA DE INTERESSE RECURSAL, SUSCITADA DE OFÍCIO. ACOLHIMENTO. MÉRITO. CARTÃO DE CRÉDITO. ANTECIPAÇÃO UNILATERAL DE
```

## Texto completo da decisão

A coluna `inteiro_teor` traz o texto completo, com um parágrafo por linha, sem pedido extra ao portal. Nas sentenças e na maior parte das decisões monocráticas, que não têm ementa, é o único texto. Nos acórdãos do SAJ, o sistema antigo do tribunal, o portal corta a ementa em 2.000 caracteres, e a completa está no `inteiro_teor`, que em parte deles vem sem acentos (“Apelacao Civel”).

Os textos são longos. Se não precisar deles, tire a coluna com `df.drop(columns='inteiro_teor')`.

```ipython3
df[['ementa', 'inteiro_teor']].apply(lambda coluna: coluna.str.len()).head(3)
```

## Filtros

Filtros disponíveis: `numero_processo`, `classe`, `orgao_julgador`, `relator`, `colegiado`, `data_julgamento_inicio`/`data_julgamento_fim`, `sistema`, `decisoes`, `jurisdicoes`, `grau`, `buscar_em`.

`sistema`, `decisoes`, `jurisdicoes` e `grau` só aceitam os valores do formulário do portal, ou `""`/`None` para todos; qualquer outro valor levanta `ValidationError` antes do pedido:

- `sistema`: `"PJE"` ou `"SAJ"` (com maiúsculas e minúsculas exatas).
- `decisoes`: `"Decisão"` (de um só juiz, em primeiro e segundo grau), `"Acórdão"` (colegiada, só no segundo grau) ou `"Sentença"` (só no primeiro grau). O portal não devolve nada para um tipo fora da sua instância; por isso, `"Sentença"` com `grau="2"`, `jurisdicoes="TJ"` ou `"TR"`, e `"Acórdão"` com `grau="1"`, levantam `ValidationError`.
- `jurisdicoes`: `"TJ"` (Tribunal de Justiça) ou `"TR"` (Turmas Recursais). Os dois só cobrem decisões de segundo grau; por isso, combinar qualquer um deles com `grau="1"` ou `decisoes="Sentença"` levanta `ValidationError` (o portal não devolve nada nesse caso). `"TJ"` também deixa de fora as decisões do Tribunal que vieram do SAJ, que o portal não marca: para separar as instâncias sem perdê-las, use a coluna `instancia` da tabela.
- `grau`: `"1"` ou `"2"`, como texto.

Por padrão, `pesquisa` procura na ementa (o resumo da decisão), e só os acórdãos têm ementa. Com um termo na ementa, `decisoes="Sentença"`, `grau="1"` e `decisoes="Decisão"` com `jurisdicoes="TJ"`, `"TR"` ou `sistema="PJE"` levantam `ValidationError`, porque o portal não devolve nada para eles: procure o termo com `buscar_em="inteiro_teor"` (veja abaixo) ou deixe `pesquisa` vazia e filtre por data de julgamento. `decisoes="Decisão"` sem esses filtros continua aceito, mas só algumas poucas decisões monocráticas antigas do SAJ (de 2008) têm ementa. O portal ignora preposições e as conjunções “e” e “ou” em minúsculas; assim, um termo feito só delas (`"a"`, `"de"`) conta como busca vazia.

```ipython3
df_filtered = tjrn.cjsg(
    'direito',
    data_julgamento_inicio='2024-01-01',
    data_julgamento_fim='2024-06-30',
    paginas=1,
)

print(df_filtered.shape)
df_filtered.head(3)
```

```myst-ansi
(10, 17)
```

```myst-ansi
TermoSoNaEmentaWarning: TJRN: o termo é procurado na ementa, e só os acórdãos e umas poucas monocráticas de 2008 têm uma: a busca perde as monocráticas e as sentenças. Para buscar no texto da decisão, use buscar_em="inteiro_teor".
  df_filtered = tjrn.cjsg(
```

## Busca no inteiro teor

`buscar_em` escolhe onde procurar `pesquisa`: `"ementa"` (padrão) ou `"inteiro_teor"`, o texto completo da decisão (o campo “Inteiro teor” do portal), que acórdãos, decisões monocráticas e sentenças têm.

```ipython3
df_sentencas = tjrn.cjsg('dano moral', buscar_em='inteiro_teor', decisoes='Sentença', paginas=1)

print(df_sentencas.shape)
df_sentencas[['processo', 'classe', 'orgao_julgador', 'data_julgamento']].head(3)
```

```myst-ansi
(10, 17)
```
