# TJDFT: Tribunal de Justiça do Distrito Federal e dos Territórios

O raspador do TJDFT coleta a jurisprudência do tribunal (`cjsg`, consulta de jurisprudência de segundo grau): acórdãos com ementa (o resumo da decisão), resultado do julgamento e datas de julgamento e de publicação. Este notebook busca “direito penal” em duas páginas de resultados, mostra o começo de uma ementa e o número do processo da primeira decisão.

```ipython3
import juscraper as jus

# cria um objeto tjdft
tjdft = jus.scraper('tjdft')
```

```ipython3
# baixa dados da jurisprudência
dados_cjsg = tjdft.cjsg('direito penal', paginas=range(1,3))

print(dados_cjsg.shape)
dados_cjsg.head(3)
```

```myst-ansi
(20, 22)
```

```ipython3
print(dados_cjsg['ementa'].iloc[0][:300])
```

```myst-ansi
APELAÇÃO CRIMINAL. DIREITO PENAL. FURTO SIMPLES. PRINCÍPIO DA INSIGNIFICÂNCIA. TIPICIDADE MATERIAL. INTERVENÇÃO MÍNIMA. INEXPRESSIVIDADE DA LESÃO JURÍDICA. RESTITUIÇÃO INTEGRAL DOS BENS. REINCIDÊNCIA. VULNERABILIDADE SOCIAL. ATIPICIDADE MATERIAL. ABSOLVIÇÃO.
1. O princípio da insignificância afasta
```

```ipython3
dados_cjsg['processo'].iloc[0]
```
