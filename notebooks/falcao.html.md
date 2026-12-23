# Falcão: jurisprudência nacional da Justiça do Trabalho (CSJT)

`FalcaoScraper` consulta o sistema **Jurisprudência Nacional** da Justiça do Trabalho, mantido pelo CSJT (Conselho Superior da Justiça do Trabalho) em [https://jurisprudencia.jt.jus.br](https://jurisprudencia.jt.jus.br). Uma só busca cobre o **TST** e os **24 TRTs**, em cinco coleções de documentos. Este notebook mostra a busca, os filtros, as coleções, a retomada de coletas interrompidas e a cobertura do TST.

| Método                     | O que faz                                                              |
|----------------------------|------------------------------------------------------------------------|
| `listar_decisoes`          | Busca de jurisprudência; devolve um `DataFrame` (uma tabela do pandas) |
| `listar_decisoes_download` | Baixa para o disco as páginas de resposta em JSON, sem tratamento      |
| `listar_decisoes_parse`    | Lê uma pasta criada por `listar_decisoes_download` e devolve a tabela  |

**Coleções** (argumento `colecao`): `acordaos` (padrão), `sentencas`, `decisoesmonocraticas`, `precedentes`, `recursorevista`.

> Observação: a busca pública (sem login) só aceita páginas de **5** ou **10** resultados (`tamanho_pagina`). A contagem para em 10.000, e, desde 05/12/2026, só os 200 primeiros documentos de cada busca são entregues sem login.

## Busca básica

Este exemplo pede duas páginas. Em buscas exploratórias, peça sempre um número limitado de páginas. O servidor pode responder com HTTP 429 (código de “muitas requisições”) e um tempo de espera longo. Aumentar `sleep_time` (a pausa entre pedidos) não desfaz um bloqueio que já começou.

Em 22/12/2026, sem outra consulta ao Falcão do mesmo IP no dia, 181 pedidos seguidos, com pausa de 3 segundos entre eles, foram atendidos, e o 182º recebeu HTTP 429 com espera de 28.140 segundos, até as 23:59:03 no horário de Brasília. Os bloqueios de 23/09 e 03/10/2026 também terminavam às 23:59: a cota se renova à meia-noite. Com 10 documentos por página, ela cabe em cerca de nove buscas completas de 200 documentos. O cabeçalho `x-rate-limit-remaining` das respostas ficou entre 33 e 39 até o bloqueio e não o antecipa, por isso o raspador não o usa para recusar buscas maiores de antemão. Veja a [issue #350](https://github.com/jtrecenti/juscraper/issues/350) e o documento [O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.html.md).

Se `listar_decisoes` falhar depois de receber algumas páginas, ele guarda os arquivos JSON dessas páginas numa pasta própria, dentro da pasta temporária do sistema; o `download_path` do raspador não é usado. A nota da exceção informa a pasta, que pode ser passada a `listar_decisoes_parse` para obter um resultado parcial. Para continuar uma busca interrompida, use `retomada` (veja *Retomar uma coleta interrompida*, abaixo). Quando a chamada dá certo, os arquivos temporários são apagados.

A ordem por relevância do servidor muda entre chamadas da mesma busca, e por isso as páginas de uma coleta podem repetir ou omitir documentos. Com `paginas` explícito e sem `ordenacao`, como abaixo, a busca mantém essa ordem e emite um `UserWarning` (um aviso do Python) quando pede mais de uma página. Sem `ordenacao`, uma coleta de todas as páginas (`paginas=None`) ou com `retomada` é enviada com `ordenacao="menos_recente"`, exceto na coleção `precedentes`, que não tem data de juntada (veja *Retomar uma coleta interrompida*, abaixo).

```ipython3
import juscraper as jus

falcao = jus.scraper("falcao")
df = falcao.listar_decisoes("dano moral", paginas=2, tamanho_pagina=10)
print(df.shape)
df.head(3)
```

```myst-ansi
(20, 21)
```

```myst-ansi
/var/folders/rv/jfmtd5hx5kv11464k5s9yjg80000gn/T/ipykernel_92756/3884074537.py:4: UserWarning: A ordem de relevância do Falcao (mais_relevante) varia entre chamadas da mesma busca: páginas requisitadas em momentos diferentes podem repetir ou omitir documentos. Para coleta de várias páginas, use ordenacao='menos_recente' com data_juntada_fim fechado no passado, ou confira duplicatas no resultado.
  df = falcao.listar_decisoes("dano moral", paginas=2, tamanho_pagina=10)
Falcao/acordaos: 100%|██████████| 2/2 [00:01<00:00,  1.31s/it]
```

## Colunas disponíveis

```ipython3
df.columns.tolist()
```

## Ver uma ementa

A coleção `acordaos` traz a ementa (o resumo da decisão) em texto simples, sem as marcas de HTML.

```ipython3
print(df["ementa"].iloc[0][:300])
```

```myst-ansi
DANO MORAL COLETIVO. CARACTERIZAÇÃO. Comprovado o ato ilícito praticado pela reclamada, com violação ao ordenamento jurídico e sonegação de direito trabalhista assegurado aos empregados (descanso semanal remunerado), é inegável a ofensa aos direitos fundamentais dos trabalhadores, sobretudo a dignid
```

## Filtros

Os filtros são conferidos pelo schema pydantic `InputListarDecisoesFalcao` (um modelo que valida os nomes e os tipos dos argumentos). Os filtros que aceitam vários valores recebem um texto ou uma lista de textos.

```ipython3
df_filtrado = falcao.listar_decisoes(
    "hora extra",
    paginas=1,
    tribunais=["TST", "TRT3"],       # court(s)
    ordenacao="mais_recente",         # mais_relevante | mais_recente | menos_recente
    data_juntada_inicio="2023-01-01",  # ISO or DD/MM/YYYY, filters dataJuntada
    data_juntada_fim="2023-12-31",
)
print(df_filtrado.shape)
df_filtrado[["processo", "tribunal", "data_juntada"]].head()
df_filtrado.head()
```

```myst-ansi
(10, 21)
```

## Outras coleções

A mesma busca funciona em todas as coleções. Cada uma devolve documentos com formato próprio, padronizados num núcleo comum de colunas (`processo`, `colecao`, `tribunal`, …).

Os precedentes regionais podem usar `idTema` no lugar de `id`. Nesses casos, a coluna `processo` guarda esse identificador com o prefixo do tribunal; não é um número CNJ de processo.

```ipython3
df_sent = falcao.listar_decisoes("acidente de trabalho", paginas=1, colecao="sentencas")
print("sentencas:", df_sent.shape)

df_sum = falcao.listar_decisoes("dano moral", paginas=1, colecao="precedentes")
print("precedentes:", df_sum.shape)
df_sum[["processo", "colecao", "tribunal"]].head()
```

```myst-ansi
sentencas: (10, 21)
precedentes: (10, 72)
```

## Baixar e ler em etapas separadas

Cada chamada de `listar_decisoes_download` cria uma subpasta própria e salva nela um arquivo JSON bruto (sem tratamento) por página, com o nome `{colecao}_{page}.json`. `listar_decisoes_parse` lê uma pasta dessas e devolve um `DataFrame`.

```ipython3
import tempfile, os, json

with tempfile.TemporaryDirectory() as tmp:
    pasta = falcao.listar_decisoes_download("dano moral", paginas=1, diretorio=tmp)
    arquivos = os.listdir(pasta)
    print("files:", arquivos)

    raw = json.load(open(os.path.join(pasta, arquivos[0])))
    print("quantidadeTotal:", raw["quantidadeTotal"])
    print("raw keys:", list(raw.keys()))

    df_parsed = falcao.listar_decisoes_parse(pasta)
    print("parsed:", df_parsed.shape)
```

```myst-ansi
files: ['acordaos_0001.json']
quantidadeTotal: 10000
raw keys: ['documentos', 'quantidadeTotal', 'temasTopFive']
parsed: (10, 21)
```

## Retomar uma coleta interrompida

O servidor bloqueia o IP por horas depois de um número pequeno de pedidos (HTTP 429, ao que parece uma cota diária), e por isso uma busca grande pode não caber em um dia. Passe `retomada` a `listar_decisoes` ou a `listar_decisoes_download` para guardar cada página num banco `retomada.sqlite`, numa pasta escolhida por você. Depois, repita a mesma chamada: ela pede só as páginas que ainda faltam.

```python
import requests

from juscraper.core.exceptions import ColetaParcialError

filtros = dict(colecao="acordaos", tribunais="TST", ordenacao="menos_recente",
               data_juntada_fim="2024-12-31")

try:
    df = falcao.listar_decisoes("dano moral", retomada="coleta_dano_moral", **filtros)
except (ColetaParcialError, requests.HTTPError):
    pass  # cota esgotada: as páginas recebidas até aqui ficam na pasta

# mais tarde, quando o IP for liberado
df = falcao.listar_decisoes("dano moral", retomada="coleta_dano_moral", **filtros)
```

- Uma pasta vazia ou inexistente começa uma coleta nova (um caminho errado não dá erro). Uma pasta com a mesma busca (termo, coleção, filtros, `tamanho_pagina`, `paginas` e `auto_chunk`) retoma a coleta. Outra busca, uma pasta corrompida ou uma pasta com outros arquivos levantam `PastaRecusadaError` (um `ValueError`) antes de qualquer pedido, e a pasta nunca é sobrescrita. A ordem dos valores num filtro de lista não importa.
- As páginas já gravadas nunca são pedidas de novo, e uma coleta já completa não faz nenhum pedido.
- Uma falha depois de alguma página gravada levanta `ColetaParcialError`, com todas as páginas da pasta em `.resultado`; uma falha antes de qualquer página gravada levanta o erro do próprio pedido.
- O `DataFrame` devolvido traz todas as páginas da pasta; `listar_decisoes_parse(retomada)` também lê a pasta. A pasta guarda a tabela de cada página, não o JSON bruto enviado pelo servidor.
- O índice pode mudar entre sessões. Sem a divisão por data, uma retomada incompleta pede de novo a primeira página pedida, para ler o total atual; se ele mudou, as páginas guardadas são descartadas e a busca recomeça, com um `UserWarning`. Na divisão por data (o padrão, `paginas=None` com `auto_chunk=True`), uma janela completa não é contada de novo, e uma janela interrompida é contada de novo e recomeça se o total dela mudou. Uma mudança que mantém o total (o que sempre acontece acima do teto de 10.000) passa sem ser notada. Um `data_juntada_fim` fechado no passado, com `ordenacao="menos_recente"`, impede que documentos novos desloquem as páginas.
- A ordem por relevância muda entre chamadas da mesma busca: numa medição feita em 16/11/2026, a página 3 de “dano moral” voltou em três versões diferentes em três minutos, enquanto `ordenacao="menos_recente"` com `data_juntada_fim` fechado devolveu a mesma página nas três chamadas. Por isso, uma coleta com `retomada` e sem `ordenacao` é enviada como `menos_recente`; com `ordenacao="mais_relevante"`, ela emite um `UserWarning`, porque páginas pedidas em momentos diferentes podem repetir ou omitir documentos.
- A pasta fica travada: uma segunda execução na mesma pasta, ao mesmo tempo, levanta `PastaRecusadaError`.

## Cobertura do TST

O filtro `tribunais="TST"` restringe qualquer coleção ao Tribunal Superior do Trabalho (TST). A célula abaixo confere cada coleção com um termo amplo (`dano moral`): quantos documentos do TST são encontrados, quais tribunais aparecem na primeira página e as datas mais antiga e mais recente quando a primeira página é ordenada nos dois sentidos (`menos_recente` / `mais_recente`). Ela faz até 10 pedidos, que contam para a cota do servidor descrita acima. A célula imprime o dia da execução.

Como ler a tabela:

- `total_tst` tem teto de 10.000 no servidor: 10000 quer dizer 10.000 ou mais. Para contar além do teto, divida a busca em janelas de `data_juntada_inicio` / `data_juntada_fim`.
- `tribunais` deve listar só `TST`; qualquer outro valor quer dizer que o filtro não é aplicado nessa coleção.
- Total zero quer dizer que a coleção não tem documento do TST para o termo. O TST não profere decisões de primeira instância, então é esperado que `sentencas` venha vazia.
- `campo_data` diz o campo de data usado (`data_juntada` é a data em que o documento foi juntado ao processo). As datas são os limites da primeira página em cada ordem, não da coleção inteira.
- Os precedentes do TST são súmulas, orientações jurisprudenciais (inclusive as transitórias) e temas de recursos repetitivos, identificados como `TST-SUM-392`, `TST-OJ-SBDI2-130`, `TST-OJT-SBDI1-50` ou `TST-idIRR-10-13221-TST`; não são decisões.

Em 15/11/2026, a execução abaixo devolveu só `TST` em todas as coleções com resultados. `acordaos` e `decisoesmonocraticas` chegaram ao teto de 10.000, com datas de juntada na primeira página de 08/01/2016 a 29/10/2026 e de 07/01/2016 a 24/09/2026; `precedentes` tinha 32 documentos do TST, com datas de publicação na primeira página de 27/09/2012 a 26/04/2016. `sentencas` devolveu 0, como esperado. `recursorevista` também devolveu 0 para o TST, o que é uma lacuna de cobertura, e não uma falha do filtro: a mesma busca devolveu só documentos do `TRT22` sem filtro e só documentos do `TRT2` com `tribunais="TRT2"`.

O Falcão cobre só jurisprudência. Para metadados e movimentações de processos do TST, use o agregador `datajud`, que tem um índice público para o `TST`.

```ipython3
import json
import tempfile
import time
from datetime import date
from pathlib import Path

import pandas as pd

falcao_tst = jus.scraper("falcao", verbose=0)  # no progress bar per request


def primeira_pagina_tst(colecao, ordenacao, diretorio):
    """First page (5 documents) of a TST-only search: raw total and parsed rows."""
    pasta = falcao_tst.listar_decisoes_download(
        "dano moral", paginas=1, tamanho_pagina=5, colecao=colecao,
        tribunais="TST", ordenacao=ordenacao, diretorio=diretorio,
    )
    bruto = json.loads(next(Path(pasta).glob("*.json")).read_text(encoding="utf-8"))
    time.sleep(falcao_tst.sleep_time)
    return bruto["quantidadeTotal"], falcao_tst.listar_decisoes_parse(pasta)


def limites_de_data(df):
    """First date field with values in ``df`` and its earliest and latest dates."""
    for campo in [c for c in ("data_juntada", "data_julgamento", "dataPublicacao") if c in df]:
        datas = pd.to_datetime(df[campo], format="%d/%m/%Y", errors="coerce").dropna()
        if len(datas):
            return {"campo_data": campo, "mais_antigo": datas.min(), "mais_recente": datas.max()}
    return {}


linhas = []
with tempfile.TemporaryDirectory() as tmp:
    for colecao in falcao_tst.COLECOES:
        total, antigos = primeira_pagina_tst(colecao, "menos_recente", tmp)
        linha = {"colecao": colecao, "total_tst": total}
        if total:
            # With 5 or fewer hits, the first page already holds every document.
            recentes = antigos if total <= 5 else primeira_pagina_tst(colecao, "mais_recente", tmp)[1]
            paginas = pd.concat([antigos, recentes])
            linha["tribunais"] = ", ".join(sorted(paginas["tribunal"].dropna().unique()))
            linha.update(limites_de_data(paginas))
        linhas.append(linha)

print("Checked on", date.today().isoformat())
pd.DataFrame(linhas)
```

```myst-ansi
Checked on 2026-12-23
```
