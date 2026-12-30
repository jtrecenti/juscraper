"""Interface pública do juscraper: ``jus.scraper`` e as buscas e consultas em vários tribunais.

São ``jus.cjsg``, ``jus.cjpg``, ``jus.cpopg``, ``jus.cposg`` e ``jus.vinculos``.

A implementação de cada raspador fica em:

- ``juscraper.courts.<sigla_tribunal>.client.<SIGLA>Scraper``
- ``juscraper.aggregators.<sigla_agregador>.client.<Nome>Scraper``
"""
from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING, Any, Literal, overload

if TYPE_CHECKING:
    from collections.abc import Iterable
    from datetime import date
    from pathlib import Path

    import numpy as np
    import pandas as pd

    from juscraper.aggregators.cnj.client import CNJScraper
    from juscraper.aggregators.comunica_cnj.client import ComunicaCNJScraper
    from juscraper.aggregators.datajud.client import DatajudScraper
    from juscraper.aggregators.falcao.client import FalcaoScraper
    from juscraper.aggregators.jusbr.client import JusbrScraper
    from juscraper.aggregators.pdpj.client import PdpjScraper
    from juscraper.courts.stf.client import STFScraper
    from juscraper.courts.stm.client import STMScraper
    from juscraper.courts.tjac.client import TJACScraper
    from juscraper.courts.tjal.client import TJALScraper
    from juscraper.courts.tjam.client import TJAMScraper
    from juscraper.courts.tjba.client import TJBAScraper
    from juscraper.courts.tjce.client import TJCEScraper
    from juscraper.courts.tjdft.client import TJDFTScraper
    from juscraper.courts.tjes.client import TJESScraper
    from juscraper.courts.tjgo.client import TJGOScraper
    from juscraper.courts.tjmg.client import TJMGScraper
    from juscraper.courts.tjms.client import TJMSScraper
    from juscraper.courts.tjmt.client import TJMTScraper
    from juscraper.courts.tjpa.client import TJPAScraper
    from juscraper.courts.tjpb.client import TJPBScraper
    from juscraper.courts.tjpe.client import TJPEScraper
    from juscraper.courts.tjpi.client import TJPIScraper
    from juscraper.courts.tjpr.client import TJPRScraper
    from juscraper.courts.tjrj.client import TJRJScraper
    from juscraper.courts.tjrn.client import TJRNScraper
    from juscraper.courts.tjro.client import TJROScraper
    from juscraper.courts.tjrr.client import TJRRScraper
    from juscraper.courts.tjrs.client import TJRSScraper
    from juscraper.courts.tjsc.client import TJSCScraper
    from juscraper.courts.tjsp.client import TJSPScraper
    from juscraper.courts.tjto.client import TJTOScraper
    from juscraper.courts.trf1.client import TRF1Scraper
    from juscraper.courts.trf3.client import TRF3Scraper
    from juscraper.courts.trf5.client import TRF5Scraper
    from juscraper.courts.trf6.client import TRF6Scraper
    from juscraper.courts.tse.client import TSEScraper

_SCRAPERS: dict[str, str] = {
    "tjac":  "juscraper.courts.tjac.client:TJACScraper",
    "tjal":  "juscraper.courts.tjal.client:TJALScraper",
    "tjam":  "juscraper.courts.tjam.client:TJAMScraper",
    "tjce":  "juscraper.courts.tjce.client:TJCEScraper",
    "tjms":  "juscraper.courts.tjms.client:TJMSScraper",
    "tjsp":  "juscraper.courts.tjsp.client:TJSPScraper",
    "tjdft": "juscraper.courts.tjdft.client:TJDFTScraper",
    "tjrs":  "juscraper.courts.tjrs.client:TJRSScraper",
    "tjba":  "juscraper.courts.tjba.client:TJBAScraper",
    "tjpr":  "juscraper.courts.tjpr.client:TJPRScraper",
    "tjpa":  "juscraper.courts.tjpa.client:TJPAScraper",
    "tjpe":  "juscraper.courts.tjpe.client:TJPEScraper",
    "tjmt":  "juscraper.courts.tjmt.client:TJMTScraper",
    "tjes":  "juscraper.courts.tjes.client:TJESScraper",
    "tjto":  "juscraper.courts.tjto.client:TJTOScraper",
    "tjpb":  "juscraper.courts.tjpb.client:TJPBScraper",
    "tjpi":  "juscraper.courts.tjpi.client:TJPIScraper",
    "tjrn":  "juscraper.courts.tjrn.client:TJRNScraper",
    "tjro":  "juscraper.courts.tjro.client:TJROScraper",
    "tjrr":  "juscraper.courts.tjrr.client:TJRRScraper",
    "tjsc":  "juscraper.courts.tjsc.client:TJSCScraper",
    "tjrj":  "juscraper.courts.tjrj.client:TJRJScraper",
    "tjgo":  "juscraper.courts.tjgo.client:TJGOScraper",
    "tjmg":  "juscraper.courts.tjmg.client:TJMGScraper",
    "trf1":  "juscraper.courts.trf1.client:TRF1Scraper",
    "trf3":  "juscraper.courts.trf3.client:TRF3Scraper",
    "trf5":  "juscraper.courts.trf5.client:TRF5Scraper",
    "trf6":  "juscraper.courts.trf6.client:TRF6Scraper",
    "stf":   "juscraper.courts.stf.client:STFScraper",
    "tse":   "juscraper.courts.tse.client:TSEScraper",
    "stm":   "juscraper.courts.stm.client:STMScraper",
    "datajud": "juscraper.aggregators.datajud.client:DatajudScraper",
    "jusbr": "juscraper.aggregators.jusbr.client:JusbrScraper",
    "pdpj": "juscraper.aggregators.pdpj.client:PdpjScraper",
    "cnj": "juscraper.aggregators.cnj.client:CNJScraper",
    "comunica_cnj": "juscraper.aggregators.comunica_cnj.client:ComunicaCNJScraper",
    "falcao": "juscraper.aggregators.falcao.client:FalcaoScraper",
}

_SEM_RASPADOR: dict[str, str] = {
    "tjap": (
        "O juscraper não tem mais raspador do TJAP: a busca de jurisprudência do Tucujuris "
        "(consultar-jurisprudencia) exige um token do Cloudflare Turnstile, validado no "
        "servidor, e o desafio pede o clique de uma pessoa, também num navegador controlado por "
        "automação; sem o token, o portal responde 'A verificação de segurança falhou' "
        "(revalidado em 10/12/2026). "
        "Diagnóstico em https://github.com/jtrecenti/juscraper/blob/main/docs/captcha/tjap_captcha.md "
        "e na issue #279."
    ),
    "tjma": (
        "O juscraper não tem raspador do TJMA: a busca de jurisprudência do Jurisconsult "
        "(apijuris.tjma.jus.br) exige um captcha de texto e um token do Google reCAPTCHA v2, os dois "
        "validados no servidor, e o reCAPTCHA mostra o desafio de imagens também num navegador "
        "controlado por automação; sem o token, a API responde 'captcha_not_provided' "
        "(revalidado em 10/12/2026). "
        "Diagnóstico em https://github.com/jtrecenti/juscraper/blob/main/docs/captcha/tjma_captcha.md "
        "e na issue #375."
    ),
    "tjse": (
        "O juscraper não tem raspador do TJSE: a busca de jurisprudência do portal "
        "(consultarJurisprudencia.tjse) exige um token do Cloudflare Turnstile, validado no "
        "servidor, e o desafio pede o clique de uma pessoa, também num navegador controlado por "
        "automação; sem o token, o portal responde 'Captcha inválido' (revalidado em 10/12/2026). "
        "Diagnóstico em https://github.com/jtrecenti/juscraper/blob/main/docs/captcha/tjse_captcha.md "
        "e na issue #376."
    ),
    "trf2": (
        "O juscraper não tem raspador do TRF2: a consulta processual pública do eproc (2º grau e "
        "1º grau da JFRJ e da JFES) exige um token do Cloudflare Turnstile, validado no servidor, "
        "e o desafio pede o clique de uma pessoa, também num navegador controlado por automação; "
        "sem o token, o portal responde 'Código da imagem (captcha) incorreto' (revalidado em "
        "10/12/2026). "
        "Diagnóstico em https://github.com/jtrecenti/juscraper/blob/main/docs/captcha/trf2_captcha.md "
        "e na issue #373."
    ),
    "trf4": (
        "O juscraper não tem raspador do TRF4: a consulta pública do eproc está desativada, e a "
        "consulta processual unificada (consulta.trf4.jus.br, 2º grau e 1º grau do RS, de SC e do "
        "PR) exige um token do Cloudflare Turnstile, validado no servidor, e o desafio pede o "
        "clique de uma pessoa, também num navegador controlado por automação; com token inválido, "
        "o portal responde 'Captcha inválido' (revalidado em 10/12/2026). "
        "Diagnóstico em https://github.com/jtrecenti/juscraper/blob/main/docs/captcha/trf4_captcha.md "
        "e na issue #374."
    ),
}
"""Siglas de tribunais que o juscraper não cobre por bloqueio do portal, com o motivo.

``scraper()`` levanta ``ValueError`` com esse motivo, em vez da mensagem genérica de sigla
desconhecida.
"""


# Uma overload por sigla de `_SCRAPERS`, para o verificador de tipos de quem usa a
# biblioteca inferir a classe em `jus.scraper("tjrn")`. O teste
# `tests/test_juscraper.py` confere que as overloads cobrem exatamente o mapa.
@overload
def scraper(sigla: Literal["tjac"], *args: Any, **kwargs: Any) -> TJACScraper: ...


@overload
def scraper(sigla: Literal["tjal"], *args: Any, **kwargs: Any) -> TJALScraper: ...


@overload
def scraper(sigla: Literal["tjam"], *args: Any, **kwargs: Any) -> TJAMScraper: ...


@overload
def scraper(sigla: Literal["tjce"], *args: Any, **kwargs: Any) -> TJCEScraper: ...


@overload
def scraper(sigla: Literal["tjms"], *args: Any, **kwargs: Any) -> TJMSScraper: ...


@overload
def scraper(sigla: Literal["tjsp"], *args: Any, **kwargs: Any) -> TJSPScraper: ...


@overload
def scraper(sigla: Literal["tjdft"], *args: Any, **kwargs: Any) -> TJDFTScraper: ...


@overload
def scraper(sigla: Literal["tjrs"], *args: Any, **kwargs: Any) -> TJRSScraper: ...


@overload
def scraper(sigla: Literal["tjba"], *args: Any, **kwargs: Any) -> TJBAScraper: ...


@overload
def scraper(sigla: Literal["tjpr"], *args: Any, **kwargs: Any) -> TJPRScraper: ...


@overload
def scraper(sigla: Literal["tjpa"], *args: Any, **kwargs: Any) -> TJPAScraper: ...


@overload
def scraper(sigla: Literal["tjpe"], *args: Any, **kwargs: Any) -> TJPEScraper: ...


@overload
def scraper(sigla: Literal["tjmt"], *args: Any, **kwargs: Any) -> TJMTScraper: ...


@overload
def scraper(sigla: Literal["tjes"], *args: Any, **kwargs: Any) -> TJESScraper: ...


@overload
def scraper(sigla: Literal["tjto"], *args: Any, **kwargs: Any) -> TJTOScraper: ...


@overload
def scraper(sigla: Literal["tjpb"], *args: Any, **kwargs: Any) -> TJPBScraper: ...


@overload
def scraper(sigla: Literal["tjpi"], *args: Any, **kwargs: Any) -> TJPIScraper: ...


@overload
def scraper(sigla: Literal["tjrn"], *args: Any, **kwargs: Any) -> TJRNScraper: ...


@overload
def scraper(sigla: Literal["tjro"], *args: Any, **kwargs: Any) -> TJROScraper: ...


@overload
def scraper(sigla: Literal["tjrr"], *args: Any, **kwargs: Any) -> TJRRScraper: ...


@overload
def scraper(sigla: Literal["tjsc"], *args: Any, **kwargs: Any) -> TJSCScraper: ...


@overload
def scraper(sigla: Literal["tjrj"], *args: Any, **kwargs: Any) -> TJRJScraper: ...


@overload
def scraper(sigla: Literal["tjgo"], *args: Any, **kwargs: Any) -> TJGOScraper: ...


@overload
def scraper(sigla: Literal["tjmg"], *args: Any, **kwargs: Any) -> TJMGScraper: ...


@overload
def scraper(sigla: Literal["trf1"], *args: Any, **kwargs: Any) -> TRF1Scraper: ...


@overload
def scraper(sigla: Literal["trf3"], *args: Any, **kwargs: Any) -> TRF3Scraper: ...


@overload
def scraper(sigla: Literal["trf5"], *args: Any, **kwargs: Any) -> TRF5Scraper: ...


@overload
def scraper(sigla: Literal["trf6"], *args: Any, **kwargs: Any) -> TRF6Scraper: ...


@overload
def scraper(sigla: Literal["stf"], *args: Any, **kwargs: Any) -> STFScraper: ...


@overload
def scraper(sigla: Literal["tse"], *args: Any, **kwargs: Any) -> TSEScraper: ...


@overload
def scraper(sigla: Literal["stm"], *args: Any, **kwargs: Any) -> STMScraper: ...


@overload
def scraper(sigla: Literal["datajud"], *args: Any, **kwargs: Any) -> DatajudScraper: ...


@overload
def scraper(sigla: Literal["jusbr"], *args: Any, **kwargs: Any) -> JusbrScraper: ...


@overload
def scraper(sigla: Literal["pdpj"], *args: Any, **kwargs: Any) -> PdpjScraper: ...


@overload
def scraper(sigla: Literal["cnj"], *args: Any, **kwargs: Any) -> CNJScraper: ...


@overload
def scraper(sigla: Literal["comunica_cnj"], *args: Any, **kwargs: Any) -> ComunicaCNJScraper: ...


@overload
def scraper(sigla: Literal["falcao"], *args: Any, **kwargs: Any) -> FalcaoScraper: ...


# Fallback para qualquer `str` (sigla em variável, maiúsculas), deliberadamente `Any`:
# `BaseScraper` não declara `cjsg`/`cpopg`, e tipá-lo como retorno faria o mypy recusar
# `jus.scraper(sigla).cjsg(...)` com sigla em variável.
@overload
def scraper(sigla: str, *args: Any, **kwargs: Any) -> Any: ...  # noqa: ANN401 - fallback Any, ver acima


def scraper(sigla: str, *args: Any, **kwargs: Any) -> Any:
    """Devolve o raspador do tribunal ou agregador indicado pela sigla.

    Args:
        sigla: Sigla do tribunal ou agregador, como ``"tjsp"`` ou ``"datajud"``;
            maiúsculas e minúsculas são equivalentes.
        *args: Repassados ao construtor do raspador.
        **kwargs: Repassados ao construtor do raspador, como ``politica``;
            os aceitos variam de raspador para raspador.

    Returns:
        Uma instância do raspador da sigla, como
            :class:`~juscraper.courts.tjsp.client.TJSPScraper` para ``"tjsp"``.

    Raises:
        ValueError: Quando a sigla não corresponde a nenhum raspador. Para
            tribunal sem raspador por captcha do portal (TJAP, TJMA, TJSE, TRF2, TRF4), a
            mensagem diz o motivo.
        TypeError: Quando o construtor do raspador não aceita um dos
            argumentos repassados.

    Examples: Exemplo
        >>> import juscraper as jus
        >>> tjsp = jus.scraper("tjsp")
        >>> jusbr = jus.scraper("jusbr")
    """
    return _classe(sigla)(*args, **kwargs)


def _classe(sigla: str) -> type:
    """A classe do raspador da sigla, sem instanciá-la; ``ValueError`` como em :func:`scraper`."""
    sigla = sigla.lower()
    if sigla in _SEM_RASPADOR:
        raise ValueError(_SEM_RASPADOR[sigla])
    if sigla not in _SCRAPERS:
        raise ValueError(
            f"Scraper '{sigla}' not supported. Available: {', '.join(_SCRAPERS)}"
        )
    path, cls_name = _SCRAPERS[sigla].split(":")
    classe: type = getattr(import_module(path), cls_name)
    return classe


def cjsg(  # noqa: PLR0913 - função pública: os filtros comuns nomeados são a assinatura da API
    tribunais: str | Iterable[str],
    pesquisa: str,
    *,
    paginas: int | np.integer | list | range | None = None,
    data_julgamento_inicio: str | date | None = None,
    data_julgamento_fim: str | date | None = None,
    data_publicacao_inicio: str | date | None = None,
    data_publicacao_fim: str | date | None = None,
    retomada: str | Path | None = None,
    count_only: bool = False,
) -> pd.DataFrame:
    """Busca jurisprudência em vários tribunais e junta os resultados numa tabela.

    Chama o ``cjsg`` de cada tribunal, um por vez, na ordem pedida, com os
    mesmos parâmetros, e junta as tabelas. A coluna ``tribunal`` diz de onde
    veio cada linha.

    As contagens por tribunal não são comparáveis no padrão. Cada portal mantém o
    próprio escopo: uns trazem só acórdãos, outros também monocráticas; uns
    procuram o termo na ementa, outros no texto inteiro; com duas palavras, uns
    exigem as duas, e outros, qualquer uma. Um
    :class:`~juscraper.common.exceptions.EscoposDiferentesWarning` por chamada diz o
    que muda entre os tribunais pedidos, e a página
    [Buscar em vários tribunais](../varios-tribunais.md) traz a tabela completa.

    Só os parâmetros que querem dizer o mesmo em todo tribunal são aceitos.
    ``classe``, ``relator`` e ``orgao_julgador`` ficam de fora: o mesmo nome
    recebe o código de uma lista no eSAJ, o nome em outros portais e uma lista
    de nomes no TJMG. Para eles, chame o ``cjsg`` de cada tribunal e junte as
    tabelas com ``pd.concat``.

    O TJGO e o TSE abrem o Chrome da máquina; ``jus.cjsg`` o fecha ao fim da
    vez de cada um. Com ``"todos"``, os dois entram, no fim da busca.

    Antes do primeiro pedido, a chamada é conferida em todos os tribunais pelo
    schema de cada um: o filtro que algum tribunal não tem, o termo que o
    portal exige, o formato e a ordem das datas. As regras que o raspador só
    confere na hora de baixar (no eSAJ, o período de publicação de até 1 ano
    e ``paginas`` com período de julgamento de mais de 1 ano; a página além do
    teto do portal) saem na vez do tribunal, antes do pedido dele, como falha
    desse tribunal.

    Args:
        tribunais: Siglas de :func:`scraper` dos raspadores com ``cjsg``, como
            ``"tjsp"`` ou ``["tjsp", "tjrj"]``, ou ``"todos"``, todos os
            raspadores com ``cjsg``, na ordem de :func:`scraper`, com os que
            abrem o Chrome no fim. O STF e o Falcão buscam jurisprudência
            por ``listar_decisoes`` e ficam de fora. Com ``"todos"``, o
            tribunal sem um dos filtros informados, ou cujo schema recusa a
            chamada, sai da busca, e um ``UserWarning`` diz quais e por quê;
            o ``ValueError`` só sai quando nenhum tribunal aceita a chamada.
        pesquisa: Termo de busca, enviado a cada portal como ele o recebe. Com
            mais de uma palavra, uns portais exigem todas e outros, qualquer uma;
            a frase entre aspas vale na maioria deles.
        paginas: Páginas 1-based de cada tribunal; ``None`` baixa todas. A
            página tem tamanho diferente em cada portal.
        data_julgamento_inicio: Início do período de julgamento. O TJBA, o
            TJES, o TJGO, o TJMT, o TJPI e o TJRJ não têm o filtro (o TJES só o
            tem nas bases antigas, pelo ``cjsg`` dele).
        data_julgamento_fim: Fim do período de julgamento.
        data_publicacao_inicio: Início do período de publicação; o TJSP e
            outros não têm o filtro.
        data_publicacao_fim: Fim do período de publicação.
        retomada: Pasta da coleta retomável. Cada tribunal grava na subpasta
            com a sigla dele (``<retomada>/tjsp``); repetida a mesma chamada
            com a mesma pasta, cada tribunal baixa só o que falta.
        count_only: Só conta os resultados de cada tribunal, sem baixar as
            páginas. ``paginas`` e ``retomada`` são ignorados, com aviso.

    Returns:
        Uma linha por decisão, de todos os tribunais. Abrem a tabela, nesta
            ordem, ``tribunal`` (a sigla em maiúsculas, como ``"TJSP"``),
            ``processo``, ``data_julgamento``, ``data_publicacao``, ``classe``,
            ``assunto``, ``orgao_julgador``, ``instancia``, ``tipo_decisao``,
            ``relator`` e ``ementa``, presentes mesmo quando
            nenhum tribunal as traz; seguem as demais colunas de cada tribunal,
            vazias nas linhas dos outros. ``instancia`` diz de quem é a decisão,
            ``"segundo_grau"`` ou ``"turma_recursal"``, em todos menos o STM e o
            TSE, que não têm turma recursal; sai vazia quando não é de nenhuma
            das duas ou o portal não diz, como em toda linha do TJPB.
            ``tipo_decisao`` é ``"acordao"``, ``"monocratica"``,
            ``"sentenca"`` ou outro valor da lista comum a todos os
            tribunais (``"sumula"``, ``"resolucao"``, ``"ementa"``...; ver "Buscar
            em vários tribunais" na documentação), pelo que o portal declara,
            sem dedução pela classe nem pelo texto. Sai vazia em toda linha do
            TJGO e do STM, que não dizem o tipo, e onde o rótulo do portal não
            basta, como na "monocrática" do TJBA que veio do SAJ.
            Com ``count_only=True``, uma linha por tribunal, com ``tribunal``,
            ``total``, ``limite`` e ``ressalva``. ``limite`` diz o que o total
            vale diante das linhas que a coleta completa traria: ``"exato"``,
            ``"minimo"``, ``"maximo"`` ou ``"aproximado"``; ``ressalva``, por
            quê, e sai vazia no exato.

    Raises:
        ValueError: Antes de qualquer pedido: sigla desconhecida, raspador sem
            ``cjsg``, filtro que algum tribunal pedido não tem (a mensagem diz
            quais) ou chamada que o schema de algum tribunal recusa.
        TypeError: ``tribunais`` vazio ou com item que não é texto.
        ColetaParcialError: Algum tribunal falhou. Os demais são coletados
            mesmo assim; ``.resultado`` traz a tabela dos que deram certo e o
            parcial do que falhou no meio, e ``.falhas`` traz o erro de cada
            tribunal, com a sigla numa nota.

    Examples: Exemplo
        >>> import juscraper as jus
        >>> df = jus.cjsg(["tjsp", "tjrj", "tjpr"], "dano moral", paginas=1)
        >>> df = jus.cjsg("todos", "dano moral", paginas=1)
        >>> totais = jus.cjsg(["tjsp", "tjrj", "tjpr"], "dano moral", count_only=True)
    """
    return _em_varios(
        "cjsg",
        tribunais,
        pesquisa,
        retomada,
        paginas=paginas,
        data_julgamento_inicio=data_julgamento_inicio,
        data_julgamento_fim=data_julgamento_fim,
        data_publicacao_inicio=data_publicacao_inicio,
        data_publicacao_fim=data_publicacao_fim,
        count_only=count_only,
    )


def cjpg(  # noqa: PLR0913 - função pública: os filtros comuns nomeados são a assinatura da API
    tribunais: str | Iterable[str],
    pesquisa: str,
    *,
    paginas: int | np.integer | list | range | None = None,
    data_inicio: str | date | None = None,
    data_fim: str | date | None = None,
    retomada: str | Path | None = None,
    count_only: bool = False,
) -> pd.DataFrame:
    """Busca sentenças de primeiro grau em vários tribunais e junta os resultados numa tabela.

    Faz com o ``cjpg`` o que :func:`cjsg` faz com o ``cjsg``: chama o de cada
    tribunal, um por vez, na ordem pedida, com os mesmos parâmetros, e junta
    as tabelas, com a coluna ``tribunal``. Cada portal mantém o próprio escopo
    e a própria sintaxe de ``pesquisa``: veja a página
    [Buscar em vários tribunais](../varios-tribunais.md).

    Só os parâmetros que todo ``cjpg`` aceita estão aqui. Para os filtros
    próprios de cada tribunal (``classe``, ``vara``, ``comarca``, a fonte
    ``"eproc"`` do TJSP), chame o ``cjpg`` dele e junte as tabelas com
    ``pd.concat``. A chamada é conferida em todos os tribunais antes do
    primeiro pedido, como em :func:`cjsg`.

    Args:
        tribunais: Siglas de :func:`scraper` dos raspadores com ``cjpg``
            (TJSP, TJMS, TJES, TJMG e TJTO), como ``["tjsp", "tjes"]``, ou
            ``"todos"``, com a mesma regra de :func:`cjsg`.
        pesquisa: Termo de busca, enviado a cada portal como ele o recebe.
            O eSAJ (TJSP e TJMS) recusa a busca sem termo e sem data.
        paginas: Páginas 1-based de cada tribunal; ``None`` baixa todas. A
            página tem tamanho diferente em cada portal.
        data_inicio: Início do período. O nome não diz de que data porque
            cada portal filtra a que tem: a do julgamento no TJTO, a da
            juntada no TJES, a da publicação no TJMG e a da disponibilização
            no eSAJ (TJSP e TJMS). Os avisos de cada tribunal citam o nome do
            filtro no ``cjpg`` dele, como ``data_disponibilizacao_inicio``.
        data_fim: Fim do período.
        retomada: Pasta da coleta retomável. Cada tribunal grava na subpasta
            com a sigla dele (``<retomada>/tjsp``).
        count_only: Só conta os resultados de cada tribunal, como em
            :func:`cjsg`. Aqui os totais também não são comparáveis: cada
            portal filtra o período por uma data diferente.

    Returns:
        Uma linha por decisão, de todos os tribunais. Abrem a tabela, nesta
            ordem, ``tribunal``, ``processo``, ``data_julgamento``, ``classe``,
            ``assunto``, ``orgao_julgador`` (a vara), ``relator`` (o
            magistrado), ``comarca`` e ``inteiro_teor`` (a sentença inteira),
            presentes mesmo quando nenhum tribunal as traz; seguem as demais
            colunas de cada tribunal, vazias nas linhas dos outros. O eSAJ não
            dá a data da sentença, só ``data_disponibilizacao``, e o TJES, só
            ``dt_juntada``, e o TJMG, só ``data_publicacao``: neles,
            ``data_julgamento`` fica vazia. No TJMG, ``inteiro_teor`` também: o
            texto sai com o ``baixar_sentencas`` dele. Com
            ``count_only=True``, a tabela de contagens de :func:`cjsg`.

    Raises:
        ValueError: Antes de qualquer pedido: sigla desconhecida, raspador sem
            ``cjpg`` ou chamada que o schema de algum tribunal recusa.
        TypeError: ``tribunais`` vazio ou com item que não é texto.
        ColetaParcialError: Algum tribunal falhou, como em :func:`cjsg`.

    Examples: Exemplo
        >>> import juscraper as jus
        >>> df = jus.cjpg(["tjsp", "tjes", "tjto"], "dano moral",
        ...               data_inicio="01/01/2025", data_fim="31/01/2025")
        >>> df = jus.cjpg("todos", "dano moral", paginas=1)
    """
    return _em_varios(
        "cjpg",
        tribunais,
        pesquisa,
        retomada,
        paginas=paginas,
        data_inicio=data_inicio,
        data_fim=data_fim,
        count_only=count_only,
    )


def _em_varios(
    metodo: Literal["cjsg", "cjpg"],
    tribunais: str | Iterable[str],
    pesquisa: str,
    retomada: str | Path | None,
    *,
    count_only: bool,
    **filtros: object,
) -> pd.DataFrame:
    """O ``metodo`` em vários tribunais, com os filtros informados (os ``None`` ficam de fora)."""
    # Importado só aqui: o ``import juscraper`` não leva o pandas.
    varios = import_module("juscraper.utils.varios_tribunais")
    tabela: pd.DataFrame = varios.buscar_em_varios(
        metodo,
        varios.Registro(tuple(_SCRAPERS), _classe),
        tribunais,
        pesquisa,
        retomada,
        count_only=count_only,
        **{nome: valor for nome, valor in filtros.items() if valor is not None},
    )
    return tabela


def _consultar(
    metodo: Literal["cpopg", "cposg"],
    processos: str | Iterable[str],
    *,
    retomada: str | Path | None,
    download_pecas: bool,
    diretorio: str | Path | None,
) -> dict[str, pd.DataFrame]:
    """O corpo de :func:`cpopg` e :func:`cposg`."""
    if download_pecas != (diretorio is not None):
        raise ValueError(
            f"jus.{metodo}(): download_pecas=True exige diretorio, e diretorio só vale com download_pecas=True."
        )
    # Importado só aqui: o ``import juscraper`` não leva o pandas.
    consultar_em_varios = import_module("juscraper.utils.processos_em_varios").consultar_em_varios
    pecas = {"download_pecas": True, "diretorio": diretorio} if download_pecas else {}
    tabelas: dict[str, pd.DataFrame] = consultar_em_varios(scraper, metodo, processos, retomada, **pecas)
    return tabelas


def cpopg(
    processos: str | Iterable[str],
    *,
    retomada: str | Path | None = None,
    download_pecas: bool = False,
    diretorio: str | Path | None = None,
) -> dict[str, pd.DataFrame]:
    """Consulta processos de primeiro grau de vários tribunais, cada um no tribunal do número.

    O tribunal sai do próprio número CNJ (segmento e tribunal, ``J.TR``):
    cada número vai ao ``cpopg`` do raspador desse tribunal, um tribunal por
    vez, na ordem em que aparece, e as saídas, que têm formas diferentes em
    cada portal, viram as mesmas tabelas. Veja a página
    [Consultar processos de vários tribunais](../processos-varios-tribunais.md).

    Têm ``cpopg`` o TJAC, o TJAL, o TJAM, o TJCE, o TJMS e o TJSP (eSAJ), o
    TJPE e o TRF5 (consulta pública do PJe), o TRF1 e o TRF3 (API do PJe) e o
    TRF6 (eproc). O número de outro tribunal, e o inválido, não é pedido:
    sai em ``processos`` com ``motivo_falha`` ``sem_consulta`` ou
    ``entrada_invalida``, e um ``UserWarning`` os lista. No TJSP, a consulta é
    a do eSAJ: o processo que corre no eproc sai ``nao_encontrado``. O da
    Justiça Federal de Minas anterior ao TRF6 (``4.01.38xx``) é consultado no
    TRF6, para onde quase todos foram em 2022, e, se ele não o tem, no TRF1.

    Args:
        processos: Número CNJ ou coleção deles (lista, tupla, a coluna de um
            DataFrame), de tribunais quaisquer, com ou sem máscara.
        retomada: Pasta da coleta retomável. Cada tribunal grava na subpasta
            com a sigla dele (``<retomada>/tjsp``); repetida a mesma chamada
            com a mesma pasta, cada tribunal consulta só o que falta.
        download_pecas: Baixa também as peças de cada processo, onde o
            raspador do tribunal oferece. Exige ``diretorio``.
        diretorio: Onde gravar as peças, numa subpasta com a sigla de cada
            tribunal (``<diretorio>/trf1``). Só com ``download_pecas=True``.

    Returns:
        Dicionário de tabelas, ligadas por ``tribunal``, ``id_cnj`` (o número
            pedido, com máscara), ``processo`` (o número que o tribunal
            devolveu) e ``pagina`` (1, 2... entre as páginas que o número
            trouxe: o eSAJ traz uma por processo e incidente do mesmo
            número). ``processos`` tem os números pedidos, e só eles, uma
            linha por página, com ``tribunal``, ``id_cnj``, ``processo``,
            ``pagina``, ``motivo_falha`` (``None`` no processo lido), ``classe``,
            ``assunto``, ``orgao_julgador`` e ``data_distribuicao`` na frente,
            seguidas das demais colunas de cada tribunal. ``partes`` tem uma
            linha por parte, com ``polo``, ``tipo``, ``nome``, ``documento`` e
            ``advogados`` (lista de ``{"nome", "oab"}``); ``movimentacoes``,
            uma por movimentação, com ``data``, ``data_hora``, ``movimento``
            (o andamento) e ``observacao`` (o complemento). As listas que só
            parte dos tribunais tem viram tabelas com o nome delas
            (``documentos``, ``audiencias``, ``incidentes``, as ``pecas``...).

    Raises:
        ValueError: Antes de qualquer pedido: ``download_pecas`` sem
            ``diretorio`` (ou o contrário), ou ``download_pecas`` com número
            de tribunal cujo ``cpopg`` não baixa peças (o TRF6, aonde vão
            também os números ``4.01.38xx``).
        TypeError: ``processos`` não é texto nem coleção de textos.
        ColetaParcialError: Algum tribunal falhou. Os demais são consultados
            mesmo assim; ``.resultado`` traz o dicionário de tabelas, com os
            números do tribunal que falhou em ``processos``, com o motivo, e
            ``.falhas`` traz o erro de cada tribunal, com a sigla numa nota.

    Examples: Exemplo
        >>> import juscraper as jus
        >>> res = jus.cpopg(["1000149-71.2024.8.26.0346", "0800123-45.2023.4.05.8300"])
        >>> res["processos"][["tribunal", "processo", "classe", "motivo_falha"]]
    """
    return _consultar("cpopg", processos, retomada=retomada, download_pecas=download_pecas, diretorio=diretorio)


def cposg(
    processos: str | Iterable[str],
    *,
    retomada: str | Path | None = None,
    download_pecas: bool = False,
    diretorio: str | Path | None = None,
) -> dict[str, pd.DataFrame]:
    """Consulta processos de segundo grau de vários tribunais, cada um no tribunal do número.

    Como :func:`cpopg`, com o ``cposg`` de cada raspador: o do eSAJ
    (TJSP, TJAC, TJAL, TJAM, TJCE e TJMS), o do TJMG e o do TRF1 e do TRF3
    (API do PJe). No TJMG, o número pedido traz todos os recursos dele, uma
    página de ``processos`` por recurso, com o número do recurso em
    ``processo``; no eSAJ, os que a busca do número lista. Os números da Justiça Federal de Minas
    (``4.01.38xx``) vão ao TRF1, que avisa que eles passaram ao TRF6, cujo 2º
    grau o juscraper não consulta.

    Args:
        processos: Número CNJ ou coleção deles (lista, tupla, a coluna de um
            DataFrame), de tribunais quaisquer, com ou sem máscara.
        retomada: Pasta da coleta retomável. Cada tribunal grava na subpasta
            com a sigla dele (``<retomada>/tjsp``); repetida a mesma chamada
            com a mesma pasta, cada tribunal consulta só o que falta.
        download_pecas: Baixa também as peças de cada processo, onde o
            raspador do tribunal oferece. Exige ``diretorio``.
        diretorio: Onde gravar as peças, numa subpasta com a sigla de cada
            tribunal (``<diretorio>/trf1``). Só com ``download_pecas=True``.

    Returns:
        As tabelas de :func:`cpopg`. Do ``cposg`` do eSAJ vêm também
            ``decisoes``, ``composicao``, ``primeira_inst`` e ``historico``.

    Raises:
        ValueError: Antes de qualquer pedido: ``download_pecas`` sem
            ``diretorio`` (ou o contrário), ou ``download_pecas`` com número
            de tribunal cujo ``cposg`` não baixa peças (os do eSAJ e o TJMG).
        TypeError: ``processos`` não é texto nem coleção de textos.
        ColetaParcialError: Algum tribunal falhou; como em :func:`cpopg`.

    Examples: Exemplo
        >>> import juscraper as jus
        >>> res = jus.cposg(["0022175-24.2003.8.26.0344", "5000344-57.2025.8.13.0461"])
        >>> res["partes"]
    """
    return _consultar("cposg", processos, retomada=retomada, download_pecas=download_pecas, diretorio=diretorio)


def vinculos(processos: str | Iterable[str], *, retomada: str | Path | None = None) -> pd.DataFrame:
    """Lista os recursos, cumprimentos de sentença e outros processos ligados a cada número, de vários tribunais.

    Cada número vai ao ``vinculos`` do raspador do tribunal dele, que sai do
    próprio número, como em :func:`cpopg` (também na escolha entre o TRF6 e o
    TRF1 dos números de Minas), um tribunal por vez, e as tabelas,
    que têm as mesmas colunas em todos, viram uma só. O que cada portal
    mostra, e o que fica de fora, está na página
    [Processos ligados](../vinculos.md).

    Têm ``vinculos`` o TJAC, o TJAL, o TJAM, o TJCE, o TJMS e o TJSP (eSAJ), o
    TJMG, o TJPE, o TRF1, o TRF3 e o TRF5 (PJe) e o TRF6 (eproc). O número de
    outro tribunal, e o inválido, não é pedido: sai com ``motivo_falha``
    ``sem_consulta`` ou ``entrada_invalida``, e um ``UserWarning`` os lista.

    A busca segue um nível só: para ver os embargos de um agravo, chame de
    novo com o número do agravo. O cumprimento de sentença nos mesmos autos
    não aparece, porque o número do processo não muda.

    Args:
        processos: Número CNJ ou coleção deles (lista, tupla, a coluna de um
            DataFrame), de tribunais quaisquer, com ou sem máscara.
        retomada: Pasta da coleta retomável. Cada tribunal grava na subpasta
            com a sigla dele (``<retomada>/tjsp``); repetida a mesma chamada
            com a mesma pasta, cada tribunal consulta só o que falta. Não use
            a pasta de :func:`cpopg` nem de :func:`cposg`.

    Returns:
        Uma linha por vínculo ou, sem nenhum, uma por fonte consultada, na
            ordem dos pedidos: todo número pedido aparece. As colunas são
            ``id_cnj`` (o número pedido, com máscara), ``tribunal``, ``fonte``
            (``cpopg`` ou ``cposg``), ``situacao`` (``vinculado``,
            ``sem_vinculo``, que só diz que aquela fonte declara não haver, ou
            ``nao_informado``), ``sentido`` (o que o outro processo é:
            ``derivado``, ``principal`` ou ``relacionado``), ``tipo``
            (``cumprimento``, ``recurso`` ou ``outro``),
            ``processo_vinculado``, ``id_vinculado``, ``classe``, ``relacao``,
            ``data`` e ``motivo_falha``. ``fonte`` fica vazia no número que
            não chegou a ser consultado, e ``tribunal``, no inválido.

    Raises:
        TypeError: ``processos`` não é texto nem coleção de textos.
        ColetaParcialError: Algum tribunal falhou. Os demais são consultados
            mesmo assim; ``.resultado`` traz a tabela, com os números do
            tribunal que falhou como ``nao_informado``, com o motivo, e
            ``.falhas`` traz o erro de cada tribunal, com a sigla numa nota.

    Examples: Exemplo
        >>> import juscraper as jus
        >>> df = jus.vinculos(["1000149-71.2024.8.26.0346", "1008828-35.2021.4.01.3502"])
        >>> df[["id_cnj", "tribunal", "fonte", "situacao", "sentido", "tipo", "processo_vinculado"]]
    """
    # Importado só aqui: o ``import juscraper`` não leva o pandas.
    vinculos_em_varios = import_module("juscraper.utils.processos_em_varios").vinculos_em_varios
    tabela: pd.DataFrame = vinculos_em_varios(scraper, processos, retomada)
    return tabela


if TYPE_CHECKING:
    from importlib import metadata

    version = metadata.version
    __version__: str
else:
    def __getattr__(nome: str) -> object:
        """Adia a leitura dos metadados da distribuição até a consulta da versão."""
        if nome not in {"__version__", "version"}:
            raise AttributeError(f"module {__name__!r} has no attribute {nome!r}")
        versao = import_module("importlib.metadata").version
        valor = versao("juscraper") if nome == "__version__" else versao
        globals()[nome] = valor
        return valor


def __dir__() -> list[str]:
    """Inclui os atributos de versão antes do primeiro acesso."""
    return sorted({*globals(), "__version__", "version"})


__all__ = ["cjpg", "cjsg", "cpopg", "cposg", "scraper", "vinculos"]
