# TRF1: Tribunal Regional Federal da 1ª Região

Consulta processual pública da Justiça Federal da 1ª Região (Distrito Federal e estados do AC, AM, AP, BA, GO, MA, MT, PA, PI, RO, RR e TO), pela API JSON por trás dos aplicativos de consulta pública do PJe: [pje1g-consultapublica.trf1.jus.br](https://pje1g-consultapublica.trf1.jus.br/consultapublica/ConsultaPublica/) (primeira instância, `cpopg`) e [pje2g-consultapublica.trf1.jus.br](https://pje2g-consultapublica.trf1.jus.br/consultapublica/ConsultaPublica/) (segunda instância, `cposg`). É a mesma API que o raspador do TRF3 usa, e por isso as colunas são as mesmas.

O endereço da primeira instância responde ao `requests` comum. O da segunda instância fica atrás do Cloudflare (um serviço que filtra o acesso), que respondeu 403, com um desafio, ao `requests` e 200 a uma impressão digital TLS de navegador, isto é, a uma conexão aberta do jeito que um navegador abre (medição de 2 de dezembro de 2026). Por isso, o `cposg` precisa do extra `tls` (`pip install 'juscraper[tls]'`) e levanta `ExtraAusenteError` sem ele.

## Consulta de um processo

```ipython3
import juscraper as jus

trf1 = jus.scraper("trf1")
```

```ipython3
df = trf1.cpopg("1008828-35.2021.4.01.3502")
print(df.shape)
df[["id_cnj", "processo", "classe", "data_distribuicao", "orgao_julgador"]]
```

```myst-ansi
(1, 16)
```

```myst-ansi
TRF1 cpopg: 100%|██████████| 1/1 [00:08<00:00,  8.25s/it]
```

## Colunas disponíveis

```ipython3
df.columns.tolist()
```

As colunas escalares vêm primeiro; `polo_ativo`, `polo_passivo`,
`outros_interessados`, `movimentacoes` e `documentos` são listas de
dicionários. As seções paginadas (as movimentações vêm de 15 em 15) são
baixadas inteiras.

## Movimentações

```ipython3
movs = df.iloc[0]["movimentacoes"]
print(f"{len(movs)} events recorded")
for m in movs[:3]:
    print(f"  {m['data']} - {m['descricao']}")
```

```myst-ansi
106 events recorded
  2026-03-14 - Arquivado Definitivamente
  2026-03-14 - Juntada de termo
  2026-03-14 - Juntada de certidão de decurso de prazo
```

## Partes

```ipython3
for polo in ["polo_ativo", "polo_passivo"]:
    print(polo)
    for p in df.iloc[0][polo]:
        print(f"  - {p['nome']} ({p['tipo']})")
```

```myst-ansi
polo_ativo
  - ALTAIR DA SILVA JUNQUEIRA registrado(a) civilmente como ALTAIR DA SILVA JUNQUEIRA (APELANTE)
  - HIDERALDO LUIZ SILVA (ADVOGADO)
polo_passivo
  - ESTADO DE GOIAS (APELADO)
  - JOSE RODRIGUES DE MOURA JUNIOR (ADVOGADO)
  - MARCELO BORGES PROTO DE OLIVEIRA (ADVOGADO)
  - BARBARA MARCELLE LUCIA DUARTE GIGONZAC (ADVOGADO)
  - ARIANA VIEIRA NUNES CAIXETA (ADVOGADO)
  - MUNICIPIO DE ANAPOLIS (APELADO)
  - LUCIANA MUNIZ (ADVOGADO)
  - UNIÃO FEDERAL (APELADO)
```

## Vários processos de uma vez

`cpopg` recebe uma lista de números CNJ, com ou sem formatação, e devolve uma
linha por número, na ordem dada.

```ipython3
df_lote = trf1.cpopg(["10088283520214013502", "1003063-27.2023.4.01.3304"])
df_lote[["id_cnj", "processo", "classe", "orgao_julgador"]]
```

```myst-ansi
TRF1 cpopg: 100%|██████████| 2/2 [00:12<00:00,  6.25s/it]
```

## Segunda instância (`cposg`)

`cposg` recebe os mesmos argumentos e devolve as mesmas colunas, consultando o
aplicativo da segunda instância. O recurso costuma manter o número CNJ do
processo de origem; `orgao_julgador_colegiado` traz a turma. O processo do
Juizado Especial Federal (JEF) sobe para uma turma recursal, fora desse
aplicativo, e por isso o segundo número abaixo volta só com `id_cnj`.

```ipython3
df_2g = trf1.cposg(["1008828-35.2021.4.01.3502", "1003063-27.2023.4.01.3304"])
df_2g[["id_cnj", "processo", "classe", "orgao_julgador", "orgao_julgador_colegiado"]]
```

```myst-ansi
TRF1 cposg: 100%|██████████| 2/2 [00:04<00:00,  2.44s/it]
```

## Processos que o portal público não devolve

Quando um CNJ não aparece na consulta pública (sob sigilo ou simplesmente não
encontrado), a linha traz só `id_cnj`, com `motivo_falha` igual a `nao_encontrado`. Uma
consulta que falha (erro de rede ou HTTP depois das novas tentativas, resposta
inesperada, erro do parser) também gera uma linha só com `id_cnj`, mas
`motivo_falha` diz o motivo (`timeout`, `conexao`,
`retry_esgotado_<status>`, `resposta_inesperada`), e as falhas vêm num único
`UserWarning` no fim.

```ipython3
df_missing = trf1.cpopg("00000000019994010000")
df_missing
```

```myst-ansi
TRF1 cpopg: 100%|██████████| 1/1 [00:00<00:00, 13.77it/s]
/tmp/ipykernel.py:1: UserWarning: TRF1Scraper.cpopg: 1 consulta(s) de processo falharam. Falhas: processo 00000000019994010000: nao_encontrado. nao_encontrado: o processo não está na consulta pública ou está sob sigilo. As linhas correspondentes saem com o conteúdo None, ou só com a parte que chegou antes da falha.
  df_missing = trf1.cpopg("00000000019994010000")
```

## Download das peças

Com `download_pecas=True`, cada documento listado é salvo em PDF em
`<diretorio>/<cnj>/<id>.pdf`, e a coluna `pecas` lista os caminhos. Os
documentos que não puderam ser baixados vão para `pecas_falhas`, como
`{"id": ..., "motivo_falha": ...}`.

```ipython3
import tempfile
from pathlib import Path

with tempfile.TemporaryDirectory() as pasta:
    df_pecas = trf1.cpopg("1008828-35.2021.4.01.3502", download_pecas=True, diretorio=pasta)
    row = df_pecas.iloc[0]
    print(len(row["pecas"]), "PDFs saved;", len(row["pecas_falhas"]), "failures")
    for caminho in row["pecas"][:3]:
        print(Path(caminho).parent.name, Path(caminho).stat().st_size, "bytes")
```

```myst-ansi
11 PDFs saved; 0 failures
10088283520214013502 17396 bytes
10088283520214013502 17103 bytes
10088283520214013502 28850 bytes
```

```myst-ansi
TRF1 cpopg: 100%|██████████| 1/1 [00:22<00:00, 22.41s/it]
```

## Download separado do parse

`cpopg_download` devolve, para cada CNJ, um dicionário com os envelopes JSON
brutos de cada rota da API (ou `None` quando o processo não foi encontrado ou
a consulta falhou, com as falhas num `UserWarning`); `cpopg_parse` transforma
essa lista no DataFrame, sem a coluna `motivo_falha`. `cposg_download` e
`cposg_parse` fazem o mesmo na segunda instância. Serve para guardar as
respostas brutas antes de processá-las.

```ipython3
brutos = trf1.cpopg_download("1008828-35.2021.4.01.3502")
if brutos[0] is None:
    print("download failed (see the warning)")
else:
    print(sorted(brutos[0]))

df_again = trf1.cpopg_parse(brutos, ["10088283520214013502"])
df_again[["id_cnj", "processo", "data_distribuicao"]]
```

```myst-ansi
['busca', 'dados', 'documentos', 'movimentacoes', 'outrosInteressados', 'poloAtivo', 'poloPassivo']
```

```myst-ansi
TRF1 cpopg: 100%|██████████| 1/1 [00:07<00:00,  7.95s/it]
```
