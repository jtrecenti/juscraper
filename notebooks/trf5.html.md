# TRF5: Tribunal Regional Federal da 5ª Região

Consulta processual pública (`cpopg`) da Justiça Federal da 5ª Região (AL, CE, PB, PE, RN, SE), pelo sistema `ConsultaPublica` do PJe, em [pje1g.trf5.jus.br/pjeconsulta/](https://pje1g.trf5.jus.br/pjeconsulta/ConsultaPublica/listView.seam). Este notebook mostra a consulta de um ou vários processos, as movimentações, as partes e o download das peças.

| Funcionalidade   | Disponível   |
|------------------|--------------|
| cpopg            | Sim          |
| cposg            | Não          |
| cjsg             | Não          |
| cjpg             | Não          |
| vinculos         | Sim          |

## Consulta de um processo

```ipython3
import juscraper as jus

trf5 = jus.scraper("trf5")
```

```ipython3
df = trf5.cpopg("0058457-31.2025.4.05.8000")
print(df.shape)
df[["id_cnj", "processo", "classe", "orgao_julgador"]]
```

```myst-ansi
(1, 14)
```

```myst-ansi
TRF5 cpopg: 100%|██████████| 1/1 [00:01<00:00,  1.38s/it]
```

## Colunas disponíveis

```ipython3
df.columns.tolist()
```

As colunas antes de `polo_ativo`, e também `id_cnj` e `motivo_falha`, têm um valor por célula; `polo_ativo`, `polo_passivo`, `outros_interessados` (Ministério Público como fiscal da lei, terceiros, peritos), `movimentacoes` e `documentos` são listas e trazem os dados aninhados.

## Movimentações

```ipython3
movs = df.iloc[0]["movimentacoes"]
print(f"{len(movs)} events recorded")
for m in movs[:5]:
    print(f"  {m['data']} - {m['descricao']}")
```

```myst-ansi
15 events recorded
  2026-04-10 - Arquivado Definitivamente
  2026-03-16 - Decorrido prazo de NADIR BARBOSA DE ALMEIDA em 13/03/2026 23:59.
  2026-03-10 - Decorrido prazo de CONSELHO REGIONAL DE ODONTOLOGIA em 09/03/2026 23:59.
  2026-02-23 - Publicado Sentença em 23/02/2026.
  2026-02-21 - Disponibilizado no DJ Eletrônico em 20/02/2026
```

## Partes

```ipython3
print("Polo ativo:")
for p in df.iloc[0]["polo_ativo"]:
    print(f"  - {p['participante']}")

print()
print("Polo passivo:")
for p in df.iloc[0]["polo_passivo"]:
    print(f"  - {p['participante']}")
```

```myst-ansi
Polo ativo:
  - CONSELHO REGIONAL DE ODONTOLOGIA (RECLAMANTE)
  - DEBORA SERAFIM DA SILVA BARBOSA - OAB AL18880 - CPF: 124.519.994-38 (ADVOGADO)

Polo passivo:
  - NADIR BARBOSA DE ALMEIDA - CPF: 678.266.364-34 (RECLAMADO)
```

## Vários processos de uma vez

```ipython3
cnjs = [
    "00584573120254058000",
    "00412666120254058100",
]
df_batch = trf5.cpopg(cnjs)
df_batch[["id_cnj", "processo", "classe", "orgao_julgador"]]
```

```myst-ansi
TRF5 cpopg: 100%|██████████| 2/2 [00:04<00:00,  2.04s/it]
```

## Processos que o portal público não devolve

Quando um CNJ não aparece na consulta pública (não existe, está em segredo de justiça ou ficou no PJe 1.x da seção judiciária, como os baixados que não foram migrados em 2025; veja [onde procurar](https://www.trf5.jus.br/index.php/pje)), a linha traz só `id_cnj` e `motivo_falha` igual a `nao_encontrado`, com um `UserWarning`. As outras colunas voltam como `None`/`NaN`, e assim dá para distinguir “consultado, mas não encontrado” de “nunca consultado”.

```ipython3
import pandas as pd

df_missing = trf5.cpopg("00000000020994050000")
print("processo:", df_missing.iloc[0].get("processo"))
print("motivo_falha:", df_missing.iloc[0]["motivo_falha"])
```

```myst-ansi
processo: None
motivo_falha: nao_encontrado
```

```myst-ansi
TRF5 cpopg: 100%|██████████| 1/1 [00:00<00:00,  6.41it/s]

/tmp/ipykernel.py:3: UserWarning: TRF5Scraper.cpopg: 1 consulta(s) de processo falharam. Falhas: processo 00000000020994050000: nao_encontrado. nao_encontrado: a consulta do PJe 2.x não mostra o processo, que pode não existir, estar em segredo de justiça ou ter ficado no PJe 1.x, como os baixados que não foram migrados em 2025; procure-o na "Consulta Pública PJe 1.X" da seção judiciária, em https://www.trf5.jus.br/index.php/pje. As linhas correspondentes saem com o conteúdo None, ou só com a parte que chegou antes da falha.
  df_missing = trf5.cpopg("00000000020994050000")
```

## Download separado da leitura

`cpopg` é uma camada fina sobre `cpopg_download` (HTML bruto) e `cpopg_parse` (do HTML para o DataFrame). Separar os dois é útil para guardar os HTMLs brutos no disco antes de processá-los.

```ipython3
htmls = trf5.cpopg_download("0058457-31.2025.4.05.8000")
if htmls[0] is None:
    print("download failed (see the warning)")
else:
    print(f"got {len(htmls)} HTML(s), {len(htmls[0])} chars")

df_again = trf5.cpopg_parse(htmls, ["00584573120254058000"])
df_again[["id_cnj", "processo", "data_distribuicao"]]
```

```myst-ansi
got 1 HTML(s), 80658 chars
```

```myst-ansi
TRF5 cpopg: 100%|██████████| 1/1 [00:00<00:00,  1.23it/s]
```

## Download das peças (anexos)

Por padrão, `cpopg` devolve só metadados: dados do processo, partes, movimentações e uma lista `documentos` (id, data, descrição). Os arquivos das peças (o conteúdo exibido pelo visualizador em HTML) **não** são baixados.

Para baixar também as peças, passe `download_pecas=True` e um `diretorio`. Cada peça é salva como `<diretorio>/<cnj>/<id_processo_doc>.html` (um XHTML completo, com as imagens embutidas como URLs `data:`), e o DataFrame devolvido ganha a coluna `pecas`, com a lista dos caminhos salvos.

A opção fica no `cpopg` (e não num método separado, como `cpopg_download_pecas`) porque os tokens `ca` que identificam cada peça estão presos à conversa do Seam (o sistema do site) que gerou a página de detalhes: as peças precisam ser buscadas na mesma `requests.Session`. Um método separado teria de repetir internamente o GET da página de detalhes só para obter tokens novos; incluir o download opcional no `cpopg` evita esse pedido duplicado.

```ipython3
import tempfile

with tempfile.TemporaryDirectory() as tmp:
    df_pecas = trf5.cpopg(
        "0058457-31.2025.4.05.8000",
        download_pecas=True,
        diretorio=tmp,
    )
    saved = df_pecas.iloc[0]["pecas"]
    print(f"saved {len(saved)} peça(s)")
    for p in saved[:3]:
        print(" ", p)
```

```myst-ansi
saved 1 peça(s)
  /var/folders/rv/jfmtd5hx5kv11464k5s9yjg80000gn/T/tmpqlv_nfz0/00584573120254058000/145557160.html
```

```myst-ansi
TRF5 cpopg: 100%|██████████| 1/1 [00:02<00:00,  2.15s/it]
```
