# TRF6: Tribunal Regional Federal da 6ª Região

Consulta processual pública (`cpopg`) da Justiça Federal de Minas Gerais (Seção Judiciária de MG), pelo sistema eproc, em [eproc1g.trf6.jus.br/eproc/](https://eproc1g.trf6.jus.br/eproc/externo_controlador.php?acao=processo_consulta_publica).

O formulário é protegido por um captcha (um teste para barrar robôs) de imagem com texto, que o servidor **de fato** confere. O raspador resolve o captcha com o pacote [`txtcaptcha`](https://github.com/jtrecenti/txtcaptcha) (um modelo CRNN pré-treinado do HuggingFace, baixado na primeira chamada). Cada captcha está preso ao cookie da sessão; por isso, uma resposta errada faz o raspador buscar de novo o formulário, com um captcha novo. O número de tentativas é controlado pelo parâmetro `max_captcha_attempts` do construtor (padrão 3).

| Funcionalidade   | Disponível   |
|------------------|--------------|
| cpopg            | Sim          |
| vinculos         | Sim          |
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
(1, 15)
```

```myst-ansi
TRF6 cpopg:   0%|          | 0/1 [00:00<?, ?it/s]Warning: You are sending unauthenticated requests to the HF Hub. Please set a HF_TOKEN to enable higher rate limits and faster downloads.
TRF6 cpopg: 100%|██████████| 1/1 [00:08<00:00,  8.29s/it]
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
141 events recorded
  141 | 2026-12-15 11:18:11 | Processo Suspenso ou Sobrestado por decisão judicial - Aguar
  140 | 2026-12-15 06:37:50 | Requisição de pagamento de pequeno valor enviada ao Tribunal
  139 | 2026-12-15 06:37:49 | Requisição de pagamento de pequeno valor enviada ao Tribunal
  138 | 2026-12-14 07:05:51 | Juntada de certidão - requisição de pagamento preparada para
  137 | 2026-11-25 01:52:12 | Decorrido prazo - Refer. ao Evento: 127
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
  - - INSTITUTO NACIONAL DO SEGURO SOCIAL (29.9**************) | NPREV - ATUAÇÃO PREVIDENCIÁRIA PRIORITÁRIA PREV-PRIO-PRF6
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
TRF6 cpopg: 100%|██████████| 2/2 [00:05<00:00,  2.66s/it]
```

## Processos que o portal público não devolve

Quando um CNJ não aparece na consulta pública (sigilo, processo arquivado ou simplesmente não encontrado), o eproc mostra de novo o formulário, sem mensagem de erro. O raspador percebe isso e devolve uma linha só com `id_cnj` e `motivo_falha` igual a `nao_encontrado`, com um `UserWarning`, e assim dá para distinguir “consultado, mas não encontrado” de “nunca consultado”.

```ipython3
import pandas as pd

df_missing = trf6.cpopg("00000000020994060000")
print("processo:", df_missing.iloc[0].get("processo"))
print("motivo_falha:", df_missing.iloc[0]["motivo_falha"])
```

```myst-ansi
processo: None
motivo_falha: nao_encontrado
```

```myst-ansi
TRF6 cpopg: 100%|██████████| 1/1 [00:00<00:00,  2.84it/s]

/tmp/ipykernel.py:3: UserWarning: TRF6Scraper.cpopg: 1 consulta(s) de processo falharam. Falhas: processo 00000000020994060000: nao_encontrado. nao_encontrado: o processo não está na consulta pública ou está sob sigilo. As linhas correspondentes saem com o conteúdo None, ou só com a parte que chegou antes da falha.
  df_missing = trf6.cpopg("00000000020994060000")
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
got 1 HTML(s), 75325 chars
```

```myst-ansi
TRF6 cpopg: 100%|██████████| 1/1 [00:02<00:00,  2.54s/it]
```
