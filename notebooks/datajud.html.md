# DataJud: base nacional de dados processuais do CNJ

O DataJud é a base do CNJ (Conselho Nacional de Justiça) que reúne os metadados dos processos dos tribunais brasileiros, como classe, assunto, órgão julgador e movimentações. O agregador `datajud` consulta a API pública dessa base. Este notebook mostra como buscar processos pelo número (`listar_processos` com `numero_processo`) e por filtros como classe, assunto e tribunal.

Para usar o juscraper, crie o raspador assim:

```ipython3
import juscraper as jus

# cria um objeto datajud
datajud = jus.scraper('datajud')
```

```myst-ansi
/Users/bdcdo/.t3/worktrees/juscraper/t3-3317be93-ccbe1bde8ab90f74/.venv/lib/python3.15/site-packages/tqdm/auto.py:21: TqdmWarning: IProgress not found. Please update jupyter and ipywidgets. See https://ipywidgets.readthedocs.io/en/stable/user_install.html
  from .autonotebook import tqdm as notebook_tqdm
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
(2, 17)
```

```myst-ansi
Paginando api_publica_tjsp: 1 página [00:42, 43.00s/ página]
Paginando api_publica_tjrj: 1 página [00:17, 17.43s/ página]
```

```ipython3
listagem = datajud.listar_processos(numero_processo=processos)
listagem
```

```myst-ansi
Paginando api_publica_tjsp: 1 página [00:48, 48.52s/ página]
Paginando api_publica_tjrj: 1 página [00:33, 33.10s/ página]
```

Uma busca por filtro pode abranger o índice inteiro de um tribunal. Sem `paginas`, `listar_processos` baixa todos os resultados, em páginas de 5.000 processos (`tamanho_pagina`). O assunto 12503, por exemplo, tinha mais de 21.000 processos no TJMG em novembro de 2026. Os exemplos abaixo pedem poucas páginas pequenas, e assim cada célula faz só algumas buscas leves. Para ver o volume antes de um download completo, use `contar_processos` com os mesmos filtros. Os processos vêm na ordem do identificador interno do DataJud, que começa pelo tribunal, pela classe e pelo grau: as primeiras páginas não servem de amostra da busca.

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

```myst-ansi
(300, 16)
```

```myst-ansi
Paginando api_publica_tjrj: 100%|██████████| 3/3 [01:45<00:00, 35.19s/ página]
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

```myst-ansi
Paginando api_publica_tjmg:   0%|          | 0/1 [00:00<?, ? página/s]DataJud: HTTP 429 em https://api-publica.datajud.cnj.jus.br/api_publica_tjmg/_search: {"error":{"root_cause":[],"type":"search_phase_execution_exception","reason":"","phase":"fetch","grouped":true,"failed_shards":[],"caused_by":{"type":"es_rejected_execution_exception","reason":"rejected execution of TimedRunnable{original=org.elasticsearch.action.search.FetchSearchPhase$1@35a8b299, creationTimeNanos=20059764187819291, startTimeNanos=0, finishTimeNanos=-1, failedOrRejected=false} on TaskExecutionTimeTrackingEsThreadPoolExecutor[name = instance-0000000003/search, queue capacity = 1000, task execution EWMA = 5.4s, total task execution time = 199.3d, org.elasticsearch.common.util.concurrent.TaskExecutionTimeTrackingEsThreadPoolExecutor@21d561c9[Running, pool size = 10, active threads = 10, queued tasks = 1001, completed tasks = 75965694]]"}},"status":429}
HTTP 429 em POST https://api-publica.datajud.cnj.jus.br/api_publica_tjmg/_search (tentativa 1/3). Aguardando 2.00s.
DataJud: HTTP 429 em https://api-publica.datajud.cnj.jus.br/api_publica_tjmg/_search: {"error":{"root_cause":[],"type":"search_phase_execution_exception","reason":"","phase":"fetch","grouped":true,"failed_shards":[],"caused_by":{"type":"es_rejected_execution_exception","reason":"rejected execution of TimedRunnable{original=org.elasticsearch.action.search.FetchSearchPhase$1@4b4bca63, creationTimeNanos=21758568407768985, startTimeNanos=0, finishTimeNanos=-1, failedOrRejected=false} on TaskExecutionTimeTrackingEsThreadPoolExecutor[name = instance-0000000011/search, queue capacity = 1000, task execution EWMA = 126.4ms, total task execution time = 198.9d, org.elasticsearch.common.util.concurrent.TaskExecutionTimeTrackingEsThreadPoolExecutor@4e451f9a[Running, pool size = 10, active threads = 10, queued tasks = 1000, completed tasks = 70433475]]"}},"status":429}
HTTP 429 em POST https://api-publica.datajud.cnj.jus.br/api_publica_tjmg/_search (tentativa 2/3). Aguardando 4.00s.
Paginando api_publica_tjmg: 100%|██████████| 1/1 [00:37<00:00, 37.94s/ página]
```
