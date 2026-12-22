# DataJud: base nacional de dados processuais do CNJ

O DataJud é a base do CNJ (Conselho Nacional de Justiça) que reúne os metadados dos processos dos tribunais brasileiros, como classe, assunto, órgão julgador e movimentações. O agregador `datajud` consulta a API pública dessa base. Este notebook mostra como buscar processos pelo número (`listar_processos` com `numero_processo`) e por filtros como classe, assunto e tribunal.

Para usar o juscraper, crie o raspador assim:

```ipython3
import juscraper as jus

# cria um objeto datajud
datajud = jus.scraper('datajud', verbose=False)
```

Quando o servidor do DataJud está sobrecarregado, a fila de buscas enche e a API pública responde devagar ou não responde. Em novembro de 2026, a consulta de um único número CNJ levou de 30 a 60 s; o índice do TJSP devolveu HTTP 429 (código de “muitas requisições”) com `es_rejected_execution_exception`; e o índice do TJRJ contou 1 processo, mas devolveu uma página vazia, porque uma parte do índice (um *shard*) recusou a busca. São falhas da fonte, não da consulta. `listar_processos` tenta de novo quando recebe 429, 502 e 503, e levanta `ColetaParcialError` com a causa (tempo esgotado, código HTTP ou shards que falharam) e com os registros já recebidos em `erro.resultado`. Se as células abaixo falharem assim, rode de novo mais tarde, ou aumente o tempo limite com `jus.scraper('datajud', politica={'busca': {'timeout': 180}})`.

```ipython3

# lista os processos
processos = ['10092161720238260016', '00665754820248190000']
listagem = datajud.listar_processos(numero_processo=processos, mostrar_movs=True)

print(listagem.shape)
listagem.head(3)
```

```myst-ansi
(2, 14)
```

```ipython3
listagem = datajud.listar_processos(numero_processo=processos)
listagem
```

Uma busca por filtro pode abranger o índice inteiro de um tribunal. Sem `paginas`, `listar_processos` baixa todos os resultados, em páginas de 5.000 processos (`tamanho_pagina`). O assunto 12503, por exemplo, tinha mais de 21.000 processos no TJMG em novembro de 2026. Os exemplos abaixo pedem poucas páginas pequenas, e assim cada célula faz só algumas buscas leves. Para ver o volume antes de um download completo, use `contar_processos` com os mesmos filtros.

```ipython3
listagem = datajud.listar_processos(
    classe='282',
    tribunal='TJRJ',
    mostrar_movs=False,
    paginas=range(1, 4),
    tamanho_pagina=100,
)

print(listagem.shape)
listagem.head(3)
```

```ipython3
listagem = datajud.listar_processos(
    assunto=[12503],
    mostrar_movs=False,
    tribunal='TJMG',
    paginas=1,
    tamanho_pagina=100,
)

listagem.head(3)
```
