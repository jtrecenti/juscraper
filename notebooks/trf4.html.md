# TRF4: Tribunal Regional Federal da 4ª Região

Raspador de jurisprudência do TRF4, pela pesquisa do eproc, que não pede captcha. Este notebook mostra a busca (`cjsg`), os filtros, as sentenças (`cjpg`) e o inteiro teor (`baixar_acordaos`).

| Funcionalidade   | Disponível                                                |
|------------------|-----------------------------------------------------------|
| cjsg             | Sim                                                       |
| cjpg             | Sim, com poucas sentenças                                 |
| baixar_acordaos  | Sim                                                       |
| cpopg e cposg    | Não: a consulta de processos exige o Cloudflare Turnstile |
```ipython3
import juscraper as jus

trf4 = jus.scraper('trf4')
```

## Busca básica

O termo é procurado no inteiro teor, como no site, e a busca traz o tribunal e as turmas recursais. Cada página tem até 500 documentos e pesa de 7 a 11 MB quando vem cheia; o período curto abaixo a deixa menor.

```ipython3
df = trf4.cjsg(
    'dano moral',
    data_julgamento_inicio='2024-03-06',
    data_julgamento_fim='2024-03-06',
)

print(df.shape)
df.head(3)
```

```myst-ansi
(91, 15)
```

## Colunas

`instancia` separa o tribunal das turmas recursais, e `tipo_documento` traz o tipo como o portal o escreve.

```ipython3
df.groupby(['instancia', 'tipo_documento']).size()
```

## Ver uma ementa e um resultado

Nos acórdãos, `decisao` é o resultado do julgamento; nas monocráticas, que não têm ementa, é o texto da decisão.

```ipython3
acordao = df[df['ementa'].notna()].iloc[0]
print(acordao['ementa'][:300])
print()
print(acordao['decisao'][:300])
```

```myst-ansi
PREVIDENCIÁRIO. AGRAVO DE INSTRUMENTO. COMPETÊNCIA ABSOLUTA. VALOR DA CAUSA. DANOS MORAIS. IAC 5050013-65.2020.4.04.0000/RS. QUANTIFICAÇÃO.
- Nos termos do julgamento do Incidente de Assunção de Competência n.º 50500136520204040000/RS, o valor da indenização por danos morais não pode ser limitado de

Vistos e relatados estes autos em que são partes as acima indicadas, a Egrégia 6ª Turma do Tribunal Regional Federal da 4ª Região decidiu, por unanimidade, dar provimento ao agravo de instrumento, nos termos do relatório, votos e notas de julgamento que ficam fazendo parte integrante do presente jul
```

## Filtros

Filtros disponíveis: `buscar_em` (`"inteiro_teor"`, `"ementa"` ou `"caput"`), `processo`, `classe`, `relator`, `orgao_julgador`, `tipo_documento` (`"Acórdão"`, `"Decisão monocrática"`, `"Despacho/Decisão da Vice-Presidência"`), `so_precedentes_relevantes`, `agrupar_resultados`, `segundo_grau`, `turmas_recursais`, `data_julgamento_inicio`/`data_julgamento_fim`, `data_publicacao_inicio`/`data_publicacao_fim`. As datas aceitam `AAAA-MM-DD` ou `DD/MM/AAAA`.

`classe`, `relator` e `orgao_julgador` aceitam o nome sem diferença de acento e caixa, sozinho ou em lista, e são conferidos na lista do formulário.

```ipython3
df_filtrado = trf4.cjsg(
    'dano moral',
    classe='apelacao civel',
    tipo_documento='Acórdão',
    turmas_recursais=False,
    data_julgamento_inicio='2024-03-06',
    data_julgamento_fim='2024-03-06',
)

print(df_filtrado.shape)
df_filtrado[['processo', 'classe', 'orgao_julgador', 'data_julgamento']].head(3)
```

```myst-ansi
(49, 13)
```

## Sentenças

O TRF4 publica na mesma pesquisa algumas sentenças das varas federais: 279 em 26/12/2026, quase todas de 2026. Não servem de amostra do primeiro grau.

```ipython3
sentencas = trf4.cjpg('aposentadoria')

print(sentencas.shape)
sentencas[['processo', 'orgao_julgador', 'data_julgamento']].head(3)
```

```myst-ansi
(32, 12)
```

## Inteiro teor

O portal serve o documento em HTML. A tabela volta com `caminho_acordao` e `motivo_falha`.

```ipython3
import tempfile

pasta = tempfile.mkdtemp()
baixados = trf4.baixar_acordaos(df_filtrado.head(2), diretorio=pasta)
baixados[['processo', 'motivo_falha']]
```
