"""O Cloudflare Turnstile da busca de jurisprudência do TJGO, com o token gerado num Chrome comum.

Desde 12/11/2026 o Projudi confere, na busca, o token do Turnstile do
formulário, que o widget grava em ``g-recaptcha-response``. Num navegador
controlado por automação, o widget pede o clique de uma pessoa; num Chrome
aberto como processo comum (:mod:`juscraper.core.token_no_navegador`), entrega
o token sem clique, e o token vale na busca feita por ``requests``.

O token é de uso único e autoriza a sessão para as páginas seguintes do mesmo
termo; a recusa volta com o aviso :data:`MENSAGEM_DA_RECUSA` e desautoriza a
sessão. Por isso a primeira página de cada busca leva um token novo, pedido a
:data:`INTERVALO_ENTRE_TOKENS` ou mais do anterior, as seguintes vão sem
token, e a recusa é tentada de novo com outro token. O inteiro teor segue
outra regra, em :mod:`juscraper.courts.tjgo.acordao`. As medições
estão em ``docs/captcha/tjgo_captcha.md``, nas seções "Sondagem" e "Inteiro teor".
"""
from __future__ import annotations

from ...core.token_no_navegador import CaptchaNaPagina

SEARCH_URL = "https://projudi.tjgo.jus.br/ConsultaJurisprudencia"

# Segundos entre dois tokens: o ritmo em que 55 de 55 termos seguidos passaram (23/12/2026).
INTERVALO_ENTRE_TOKENS = 3.0

# O aviso com que o Projudi recusa o token ausente, inválido ou já usado.
MENSAGEM_DA_RECUSA = "O sistema de proteção identificou um comportamento incomum"
# O aviso da recusa no download do inteiro teor (24/12/2026).
MENSAGEM_DA_RECUSA_DO_ARQUIVO = "Não foi possível confirmar a verificação de segurança"

_WIDGET = "#widget-container"

# O widget desenha o primeiro token sozinho quando a página abre; os seguintes saem de um ``turnstile.reset()``.
# Sem token 20 s depois do reset, o widget que não respondeu ganha outro: às vezes ele não responde ao reset.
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
    uso="a jurisprudência do TJGO",
    parametro='jus.scraper("tjgo", navegador=...)',
    url=SEARCH_URL,
    pronto=_PRONTO,
    executar=_EXECUTAR,
    # A página levou de 3 s a 12 s para montar o widget em 23/12/2026.
    espera_pela_pagina=90.0,
    intervalo_entre_tokens=INTERVALO_ENTRE_TOKENS,
)


def recusou(html: str) -> bool:
    """Diz se a página traz o aviso da recusa do token, na busca ou no download do inteiro teor."""
    return MENSAGEM_DA_RECUSA in html or MENSAGEM_DA_RECUSA_DO_ARQUIVO in html
