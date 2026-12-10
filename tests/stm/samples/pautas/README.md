# Samples das pautas das sessões de julgamento do STM (eproc de 2º grau)

Respostas cruas do `listar_itens_datatables` da consulta pública de sessões
do eproc de 2º grau, gravadas em 06/12/2026 por
`python -m tests.fixtures.capture.stm` (POST com o formulário de
`build_pauta_data`):

| Arquivo | Formulário |
| --- | --- |
| `pauta_38_processos.json` | `idSessao=721758561837668016358601900343`, `start=0&length=100`: os 38 processos da maior pauta da coleta de 05/12/2026 |
| `sessao_desconhecida.json` | `idSessao` com 30 noves: `recordsTotal` 0, a mesma resposta da sessão sem pauta |
