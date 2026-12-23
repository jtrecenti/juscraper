"""O Cloudflare Turnstile da busca de jurisprudência do TJGO, com o token gerado num Chrome comum.

Desde 12/11/2026 o Projudi confere, na busca, o token do Turnstile do
formulário, que o widget grava em ``g-recaptcha-response``. Num navegador
controlado por automação, o widget pede o clique de uma pessoa; num Chrome
aberto como processo comum (:mod:`juscraper.core.token_no_navegador`), entrega
o token sem clique. Sondagem de 23/12/2026, de rede residencial (Projudi 3.214.0):

- o token vale na busca feita por ``requests``, numa sessão nova, sem cookie
  nem visita ao formulário antes; só ``g-recaptcha-response`` é conferido;
- o token é de uso único (de novo, na mesma sessão ou em outra, é recusado) e
  ainda valeu 60 s depois de gerado;
- a busca com o token autoriza a sessão (``JSESSIONID``) para as páginas
  seguintes do mesmo termo, sem token; a sessão nova, ou a que buscou outro
  termo, é recusada; a página ``n`` com token também abre a busca, e a
  recusa desautoriza a sessão até o próximo token;
- a recusa volta com HTTP 200 e o formulário sem resultados, como a busca
  vazia, mas com o aviso "O sistema de proteção identificou um comportamento
  incomum" (``mensagemErro``), que a busca vazia de verdade não traz;
- cada token novo pede um ``turnstile.reset()`` e sai em 2,2 s a 4,7 s; às
  vezes o widget não responde ao reset, e um segundo reset dá o token em 3 s;
- em rajada, 55 de 55 termos passaram, um token a cada 3 s a 4 s, e 10 termos
  com 5 páginas cada (1 s entre as páginas) deram 50 de 50 páginas. A busca
  com token falso, ausente ou repetido foi recusada, e a seguinte, com um
  token novo, passou;
- 14 aberturas do Chrome em 7 minutos, cada uma baixando a página e os
  arquivos dela, deixaram o IP sem resposta do Projudi (a conexão expira) por
  uns 15 minutos.

Por isso a primeira página de cada busca leva um token novo, pedido a
:data:`INTERVALO_ENTRE_TOKENS` ou mais do anterior, as seguintes vão sem
token, e a recusa é tentada de novo com outro token.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import ClassVar

from ...core.intervalo import IntervaloEntrePedidos
from ...core.token_no_navegador import CaptchaNaPagina

PAGINA_DA_BUSCA = "https://projudi.tjgo.jus.br/ConsultaJurisprudencia"

# Segundos entre dois tokens: o ritmo da rajada que não teve recusa; ver a sondagem no topo do módulo.
INTERVALO_ENTRE_TOKENS = 3.0

# Tokens tentados numa página antes de desistir. A recusa passou no token seguinte.
TOKENS_POR_PAGINA = 3

# O aviso com que o Projudi recusa o token ausente, inválido ou já usado.
MENSAGEM_DA_RECUSA = "O sistema de proteção identificou um comportamento incomum"

_WIDGET = "#widget-container"

# O widget desenha o primeiro token sozinho quando a página abre; os seguintes saem de um ``turnstile.reset()``.
# Sem token 20 s depois do reset, o widget que não respondeu ganha outro (ver a sondagem no topo do módulo).
_PRONTO = f"() => window.turnstile && document.querySelector('{_WIDGET} input')"
_EXECUTAR = f"""async (ms) => {{
    const usado = window.__juscraperUsado;
    const fresco = () => {{
        const token = turnstile.getResponse('{_WIDGET}');
        return token && token !== usado && !turnstile.isExpired('{_WIDGET}') ? token : null;
    }};
    const fim = Date.now() + ms;
    let reset = usado === undefined ? Date.now() + 20000 : Date.now();
    while (Date.now() < fim) {{
        const token = fresco();
        if (token) {{
            window.__juscraperUsado = token;
            return token;
        }}
        if (Date.now() >= reset) {{
            turnstile.reset('{_WIDGET}');
            reset = Date.now() + 20000;
        }}
        await new Promise((ok) => setTimeout(ok, 100));
    }}
    throw new Error("prazo esgotado");
}}"""

TURNSTILE_DO_TJGO = CaptchaNaPagina(
    fonte="TJGO",
    captcha="Turnstile",
    uso="a busca de jurisprudência do TJGO",
    parametro='jus.scraper("tjgo", navegador=...)',
    url=PAGINA_DA_BUSCA,
    pronto=_PRONTO,
    executar=_EXECUTAR,
    # A página levou de 3 s a 12 s para montar o widget em 23/12/2026.
    espera_pela_pagina=90.0,
)


def recusou(html: str) -> bool:
    """Diz se a busca voltou com o aviso da recusa do token, e não com a busca, vazia ou não."""
    return MENSAGEM_DA_RECUSA in html


class TokensDoTurnstile:
    """Os tokens do Turnstile da busca, um a :data:`INTERVALO_ENTRE_TOKENS` ou mais do anterior.

    O intervalo fica na classe: o Turnstile e o Projudi veem o navegador e o
    endereço IP, e as instâncias do processo somam buscas.

    Args:
        gerar_token: Devolve um token novo do Turnstile a cada chamada.
    """

    _intervalo_entre_tokens: ClassVar[IntervaloEntrePedidos] = IntervaloEntrePedidos()

    def __init__(self, gerar_token: Callable[[], str]) -> None:
        """Guarda o gerador."""
        self._gerar_token = gerar_token

    def __call__(self) -> str:
        """Um token novo.

        Raises:
            TokenDoCaptchaError: O Chrome não deu o token (desafio, janela
                fechada, navegador ausente ou que não abriu).
            ExtraAusenteError: Sem o Playwright (extra ``juscraper[navegador]``).
        """
        with self._intervalo_entre_tokens.pedido(INTERVALO_ENTRE_TOKENS):
            return self._gerar_token()
