# TJRJ: Tribunal de Justiça do Estado do Rio de Janeiro

Raspador da busca de jurisprudência do TJRJ (`ConsultarJurisprudencia.aspx`). O site mostra um reCAPTCHA (o teste “não sou um robô”), mas o servidor não confere a resposta; por isso, o raspador funciona só com pedidos HTTP comuns. Este notebook mostra a busca de acórdãos (`cjsg`) com filtro de ano, as colunas, uma ementa (o resumo da decisão) e o download separado da leitura.

```ipython3
import juscraper as jus

tjrj = jus.scraper('tjrj')
```

## Busca básica

Baixa duas páginas de resultados da 2ª instância, para conferir que a paginação funciona. Sem `turmas_recursais=False`, a busca traz também as duas primeiras páginas da Turma Recursal, e a coluna `instancia` separa as duas.

```ipython3
df = tjrj.cjsg('dano moral', ano_inicio=2024, ano_fim=2024, paginas=range(1, 3), turmas_recursais=False)
print(df.shape)
df.head(3)
```

```myst-ansi
(40, 15)
```

```myst-ansi
Baixando páginas TJRJ: 100%|██████████| 2/2 [00:01<00:00,  1.18it/s]
Baixando páginas TJRJ: 100%|██████████| 2/2 [00:01<00:00,  1.20it/s]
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
AGRAVO DE INSTRUMENTO. DECISÃO PROFERIDA SOB A ÉGIDE DO NOVO CÓDIGO DE PROCESSO CIVIL QUE NÃO SE ENQUADRA NAS HIPÓTESES PREVISTAS NO ARTIGO 1.015. ROL TAXATIVO. A SISTEMÁTICA PROCESSUAL ATUAL RESTRINGIU A INTERPOSIÇÃO DE AGRAVO DE INSTRUMENTO PARA AS HIPÓTESES DO ARTIGO 1.015 DO DIPLOMA PROCESSUAL E
```

## Baixar e ler em etapas separadas

`cjsg_download` devolve as respostas JSON brutas do servidor, o que é útil para guardar os dados originais.

```ipython3
raw = tjrj.cjsg_download('dano moral', ano_inicio=2024, ano_fim=2024, paginas=1, turmas_recursais=False)
print(type(raw), len(raw))
print('Total de documentos na base:', raw[0]['TotalDocs'])
df_raw = tjrj.cjsg_parse(raw)
df_raw.head(3)
```

```myst-ansi
<class 'list'> 2
Total de documentos na base: 78523
```
