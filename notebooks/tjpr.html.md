# TJPR: Tribunal de Justiça do Paraná

O raspador do TJPR coleta a jurisprudência do tribunal (`cjsg`, consulta de jurisprudência de segundo grau). Este notebook busca “direito penal” em duas páginas de resultados e mostra o começo da ementa (o resumo da decisão) de um dos resultados.

```ipython3
import juscraper as jus

# cria um objeto tjpr
tjpr = jus.scraper('tjpr')
```

```ipython3
# baixa dados da jurisprudência
dados_cjsg = tjpr.cjsg('direito penal', paginas=range(1,3))

print(dados_cjsg.shape)
dados_cjsg.head(3)
```

```ipython3
print(dados_cjsg['ementa'].iloc[23][:200])
```

```myst-ansi
DIREITO
PENAL
. APELAÇÃO CRIMINAL. CRIME DE AMEAÇA NO ÂMBITO DE VIOLÊNCIA DOMÉSTICA. RECURSO DEFENSIVO. ALEGAÇÃO DE EXCLUDENTE DE ILICITUDE E PEDIDO SUBSIDIÁRIO DE DESCLASSIFICAÇÃO PARA CONTRAVENÇÃO
P
```
