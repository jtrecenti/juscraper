# TJRS: Tribunal de Justiça do Estado do Rio Grande do Sul

O raspador do TJRS coleta a jurisprudência do tribunal (`cjsg`, consulta de jurisprudência de segundo grau): número do processo, relator, órgão julgador, datas, classe, assunto, ementa (o resumo da decisão) e o link de cada decisão. Este notebook busca “golpe do pix” em duas páginas de resultados, decodifica o documento da primeira decisão (a coluna `documento_text` vem em base64, um jeito de escrever arquivos como texto), lista as colunas e mostra o link da primeira decisão.

```ipython3
import juscraper as jus

# cria um objeto tjrs
tjrs = jus.scraper('tjrs')
```

```ipython3
# baixa dados da jurisprudência
dados_cjsg = tjrs.cjsg('golpe do pix', paginas=range(1,3))

print(dados_cjsg.shape)
dados_cjsg.head(3)
```

```ipython3
import base64
from IPython.display import display, HTML

txt = dados_cjsg['documento_text'].iloc[0]
decoded_bytes = base64.b64decode(txt)
decoded_str = decoded_bytes.decode('latin1', errors='replace')

#display(HTML(decoded_str))
```

```ipython3
dados_cjsg.columns
```

```ipython3
dados_cjsg['url'].iloc[0]
```
