# Samples das sessões de julgamento do STM (eproc de 2º grau)

Respostas cruas do `listar_datatables` da consulta pública de sessões do
eproc de 2º grau, gravadas em 06/12/2026 por
`python -m tests.fixtures.capture.stm` (POST com o formulário de
`build_sessoes_data`; o eproc não fica atrás do WAF):

| Arquivo | Formulário |
| --- | --- |
| `todas_pagina_01.json` | sem data, `start=0&length=100`: as 100 primeiras das 304 sessões (01/08/2022 a 11/12/2023) |
| `todas_pagina_04.json` | sem data, `start=300&length=100`: as 4 últimas, já marcadas e ainda por acontecer (`HoraInicio` vazia) |
| `primeiro_trimestre_2024.json` | `txtDataInicial=01/01/2024&txtDataFinal=31/03/2024`: 11 sessões numa página |
| `sem_sessoes.json` | `01/01/2010` a `31/12/2010`, antes do eproc: `recordsTotal` 0 |
| `erro_data.xml` | `txtDataInicial=99/99/2024`: o erro do eproc, HTTP 200 com XML no lugar do JSON |
