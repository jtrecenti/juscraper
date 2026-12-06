# Samples dos modais do STM

Respostas cruas de `modal_jurisprudencia.php`, gravadas em 06/12/2026 por
`python -m tests.fixtures.capture.stm`, de um IP residencial no Brasil. Cada
pedido leva `search_filter_option=jurisprudencia`, `uuid=<id_documento>` e
`doc_type=<tipo>`, como o botão do painel do acórdão no `cjsg`.

| Arquivo | Acórdão (`id_documento`) | Modal |
| --- | --- | --- |
| `referencia_legislativa.html` | `fde435a51e657229ddd7f670b2a704e3` (o de `cjsg/single_page.html`) | referência legislativa |
| `notas.html` | o mesmo | notas |
| `thesaurus.html` | o mesmo | indexação (tesauro) |
| `notas_vazio.html` | `00a29c68e4e2bb49470a658c15b12c02` (7000782-21.2025.7.00.0000) | notas: o painel tem o botão, e o modal vem só com 12 tabulações |
| `notas_ausente.html` | `0005e6ecf99453537a4916ce814ccadd` (2001.01.033649-4) | notas: o painel não tem o botão, e o portal responde sem corpo (0 byte), como ao `id_documento` que não existe |
| `referencia_legislativa_c1.html` | `0194b2f138c49034dbff62434598e666` (7000193-34.2022.7.00.0000) | referência legislativa com as aspas do windows-1252 como controles C1 (`\x93l\x94`) |

Todas as respostas vêm com HTTP 200 e `Content-Type: text/html; charset=UTF-8`.
O fragmento não tem `<html>` nem `<body>`: é o texto do modal, com as linhas
separadas por `<br/>`.
