# TRF6: Tribunal Regional Federal da 6ª Região

Consulta processual pública (`cpopg`) da Justiça Federal de Minas Gerais (Seção Judiciária de MG), pelo sistema eproc, em [eproc1g.trf6.jus.br/eproc/](https://eproc1g.trf6.jus.br/eproc/externo_controlador.php?acao=processo_consulta_publica).

O formulário é protegido por um captcha (um teste para barrar robôs) de imagem com texto, que o servidor **de fato** confere. O raspador resolve o captcha com o pacote [`txtcaptcha`](https://github.com/jtrecenti/txtcaptcha) (um modelo CRNN pré-treinado do HuggingFace, baixado na primeira chamada). Cada captcha está preso ao cookie da sessão; por isso, uma resposta errada faz o raspador buscar de novo o formulário, com um captcha novo. O número de tentativas é controlado pelo parâmetro `max_captcha_attempts` do construtor (padrão 3).

| Funcionalidade   | Disponível   |
|------------------|--------------|
| cpopg            | Sim          |
| cposg            | Não          |
| cjsg             | Não          |
| cjpg             | Não          |

## Consulta de um processo

```ipython3
import juscraper as jus

# `max_captcha_attempts` retries from a fresh form on each captcha rejection.
trf6 = jus.scraper("trf6", max_captcha_attempts=5)
```

```ipython3
df = trf6.cpopg("1005229-55.2023.4.06.3801")
print(df.shape)
df[["id_cnj", "processo", "classe", "data_autuacao"]]
```

```myst-ansi
(1, 13)
```

```myst-ansi
TRF6 cpopg:   0%|          | 0/1 [00:00<?, ?it/s]Warning: You are sending unauthenticated requests to the HF Hub. Please set a HF_TOKEN to enable higher rate limits and faster downloads.
TRF6 cpopg: 100%|██████████| 1/1 [00:05<00:00,  5.21s/it]
```

## Colunas disponíveis

```ipython3
df.columns.tolist()
```

As seis primeiras colunas são os valores escalares padrão do painel “Capa do Processo”. As últimas (`assuntos`, `polo_ativo`, `polo_passivo`, `mpf`, `perito`, `movimentacoes`) são listas e trazem os dados aninhados do resto da página de detalhes.

## Movimentações

```ipython3
movs = df.iloc[0]["movimentacoes"]
print(f"{len(movs)} events recorded")
for m in movs[:5]:
    print(f"  {m['evento']:>3} | {m['data_hora']} | {m['descricao'][:60]}")
```

```myst-ansi
10 events recorded
   99 | 14/04/2026 01:29:31 | Decorrido prazo - Refer. ao Evento: 96
   98 | 05/04/2026 23:59:59 | Confirmada a intimação eletrônica - Refer. ao Evento: 96 - C
   97 | 02/04/2026 23:59:59 | Confirmada a intimação eletrônica - Refer. ao Evento: 92 - C
   96 | 26/03/2026 09:58:02 | Expedida/certificada a intimação eletrônica - Contrarrazões 
   95 | 26/03/2026 09:58:02 | EMBARGOS DE DECLARAÇÃO - Refer. ao Evento: 91
```

## Partes

```ipython3
print("Polo ativo:")
for p in df.iloc[0]["polo_ativo"]:
    print(f"  - {p['descricao'][:120]}")

print()
print("Polo passivo:")
for p in df.iloc[0]["polo_passivo"]:
    print(f"  - {p['descricao'][:120]}")
```

```myst-ansi
Polo ativo:
  - - SANDRA MARCIA TOSTES (017.**********) | ALESSANDRA APARECIDA ESTEVAO SOARES MG142599

Polo passivo:
  - - INSTITUTO NACIONAL DO SEGURO SOCIAL (29.9**************) | SUBPROCURADORIA REGIONAL FEDERAL DA 6 REGIÃO SUBPRF6
```

## Vários processos de uma vez

Cada consulta é um fluxo completo de pedidos (formulário, captcha, busca), então os lotes são sequenciais: conte com cerca de 3 a 5 segundos por CNJ, conforme o tempo para resolver o captcha. Use `sleep_time` (padrão 1.0 s) para espaçar as chamadas.

```ipython3
cnjs = [
    "10052295520234063801",
    "10052379620234063812",
]
df_batch = trf6.cpopg(cnjs)
df_batch[["id_cnj", "processo", "classe"]]
```

```myst-ansi
TRF6 cpopg: 100%|██████████| 2/2 [00:02<00:00,  1.30s/it]
```

## Processos que o portal público não devolve

Quando um CNJ não aparece na consulta pública (sigilo, processo arquivado ou simplesmente não encontrado), o eproc mostra de novo o formulário, sem mensagem de erro. O raspador percebe isso e devolve uma linha só com `id_cnj` preenchido, e assim dá para distinguir “consultado, mas não encontrado” de “nunca consultado”.

```ipython3
import pandas as pd

df_missing = trf6.cpopg("00000000020994060000")
print("processo:", df_missing.iloc[0].get("processo"))
print("classe:", df_missing.iloc[0].get("classe"))
```

```myst-ansi
processo: None
classe: None
```

```myst-ansi
TRF6 cpopg: 100%|██████████| 1/1 [00:00<00:00,  3.66it/s]
```

## Download separado da leitura

`cpopg` é uma camada fina sobre `cpopg_download` (HTML bruto) e `cpopg_parse` (do HTML para o DataFrame). Separar os dois é útil para guardar os HTMLs brutos no disco antes de processá-los. No TRF6 isso importa, porque cada download gasta a resolução de um captcha.

```ipython3
htmls = trf6.cpopg_download("1005229-55.2023.4.06.3801")
if htmls[0] is None:
    print("download failed (see the warning)")
else:
    print(f"got {len(htmls)} HTML(s), {len(htmls[0])} chars")

df_again = trf6.cpopg_parse(htmls, ["10052295520234063801"])
df_again[["id_cnj", "processo", "data_autuacao"]]
```

```myst-ansi
got 1 HTML(s), 37871 chars
```

```myst-ansi
TRF6 cpopg: 100%|██████████| 1/1 [00:00<00:00,  1.09it/s]
```
