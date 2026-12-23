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
(20, 26)
```

```myst-ansi
Baixando páginas TJDFT: 100%|██████████| 2/2 [00:01<00:00,  1.33it/s]
```

```ipython3
print(dados_cjsg['ementa'].iloc[0][:300])
```

```myst-ansi
Ementa.  DIREITO PROCESSUAL PENAL. “HABEAS CORPUS”. VIAS DE FATO E INJÚRIA. VIOLÊNCIA DOMÉSTICA E FAMILIAR CONTRA A MULHER. PRISÃO EM FLAGRANTE CONVERTIDA EM PREVENTIVA. PRÉVIA PROVOCAÇÃO MINISTERIAL PARA APLICAÇÃO DE MEDIDAS CAUTELARES DIVERSAS. DECRETAÇÃO DE OFÍCIO NÃO CONFIGURADA. GRAVIDADE CONCR
```

```ipython3
dados_cjsg['processo'].iloc[0]
```
