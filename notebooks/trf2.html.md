# TRF2: Tribunal Regional Federal da 2ª Região

Raspador de jurisprudência do TRF2, pela pesquisa do eproc, que não pede captcha. Este notebook mostra a busca (`cjsg`), os filtros e o inteiro teor (`baixar_acordaos`).

| Funcionalidade   | Disponível                                                |
|------------------|-----------------------------------------------------------|
| cjsg             | Sim                                                       |
| baixar_acordaos  | Sim                                                       |
| cpopg e cposg    | Não: a consulta de processos exige o Cloudflare Turnstile |
```ipython3
import juscraper as jus

trf2 = jus.scraper('trf2')
```

## Busca básica

O termo é procurado no inteiro teor, como no site, e a busca traz o tribunal e as turmas recursais. Cada página tem até 500 documentos e pesa de 7 a 11 MB quando vem cheia; o período curto abaixo a deixa menor.

```ipython3
df = trf2.cjsg(
    'dano moral',
    data_julgamento_inicio='2024-03-06',
    data_julgamento_fim='2024-03-06',
)

print(df.shape)
df.head(3)
```

```myst-ansi
(69, 15)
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
ADMINISTRATIVO. FINANCIAMENTO ESTUDANTIL (FIES). PRETENSÃO AUTORAL DE DEVOLUÇÃO, EM DOBRO, DE COBRANÇAS INDEVIDAS RELATIVAS A CONTRATO DE FINANCIAMENTO ESTUDANTIL (FIES) E DE PAGAMENTO DE INDENIZAÇÃO POR DANO MORAL. SENTENÇA DE IMPROCEDÊNCIA DO PEDIDO AUTORAL, AO FUNDAMENTO DE QUE A PRETENSÃO DEVIA 

A 7ª Turma Recursal do Rio de Janeiro decidiu, por unanimidade, conhecer do recurso interposto pela ré Companhia Nilza Cordeiro Herdy de Educação e Cultura e dar-lhe provimento para reconhecer a coisa julgada em relação ao processo n. 0022514-14.2020.8.19.0204, que tramitou no 29º Juizado Especial C
```

## Filtros

Filtros disponíveis: `buscar_em` (`"inteiro_teor"`, `"ementa"` ou `"caput"`), `processo`, `classe`, `relator`, `orgao_julgador`, `tipo_documento` (`"Acórdão"`, `"Decisão monocrática"`, `"Despacho/Decisão da Vice-Presidência"`), `so_precedentes_relevantes`, `agrupar_resultados`, `segundo_grau`, `turmas_recursais`, `data_julgamento_inicio`/`data_julgamento_fim`, `data_publicacao_inicio`/`data_publicacao_fim`. As datas aceitam `AAAA-MM-DD` ou `DD/MM/AAAA`.

`classe`, `relator` e `orgao_julgador` aceitam o nome sem diferença de acento e caixa, sozinho ou em lista, e são conferidos na lista do formulário.

```ipython3
df_filtrado = trf2.cjsg(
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
(5, 14)
```

## Inteiro teor

O portal serve o documento em HTML. A tabela volta com `caminho_acordao` e `motivo_falha`.

```ipython3
import tempfile

pasta = tempfile.mkdtemp()
baixados = trf2.baixar_acordaos(df_filtrado.head(2), diretorio=pasta)
baixados[['processo', 'motivo_falha']]
```
