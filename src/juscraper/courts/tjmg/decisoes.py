"""Busca das decisões do TJMG que não são acórdãos: monocráticas, Vice-Presidência, turmas recursais e sentenças.

Cada base tem o seu formulário, e a busca é um ``GET`` com os mesmos nomes de
parâmetro. A sessão e o captcha são os da busca de acórdãos (:mod:`.download`):
uma validação serve a todas as bases e vale para 15 páginas.

Condutas medidas em 24 e 25/12/2026:

- o intervalo de datas filtra a publicação; no PJe, o dia final fica de fora,
  e por isso a busca manda o dia seguinte;
- as turmas recursais repetem o mesmo documento em páginas seguintes, e o total
  que cada página informa muda. A coleta delas vai até a página vazia, e a
  leitura tira os repetidos (:func:`.decisoes_parse.sem_documento_repetido`).
"""
from __future__ import annotations

import functools
import re
from dataclasses import dataclass
from datetime import timedelta

import requests

from juscraper.common.avisos import avisar
from juscraper.common.contagem_previa import contando, ressalvar
from juscraper.common.datas import ler_data_usuario, to_br_date
from juscraper.common.opcoes import Opcao, Opcoes
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.core.failures import descrever_erro
from juscraper.core.html import HtmlElement, parse_html
from juscraper.core.http import RequestFn
from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.utils.pagination import (
    ColetaPorCursor,
    Contagem,
    Paginas,
    baixar_paginas_pedidas,
    contagem_pelos_resultados,
    levantar_coleta_parcial,
    maior_pagina,
    pagina_pedida,
)
from juscraper.utils.pagination.laco import OpcoesDoLaco
from juscraper.utils.pagination.retomada import Retomada

from .acervos import ACERVOS, SENTENCAS, Acervo
from .decisoes_parse import (
    decisoes_parse,
    inicio_da_lista,
    itens_da_lista,
    sem_documento_repetido,
    sentencas_parse,
    total_da_lista,
)
from .download import (
    BASE,
    CODIFICACAO,
    PERFIL_CJSG,
    PREFIXO_DO_RELATOR,
    SUFIXO_DO_JD,
    corpo_dwr2,
    fetch_page_revalidating,
    jsessionid,
    pares_da_caixa,
    resolver_nomes_e_captcha,
)
from .parse import levantar_se_sem_lista
from .schemas import InputCJPGTJMG, InputCJSGTJMG

_TIPO_DE_FILTRO = {"todas": "and", "qualquer": "or", "frase": "phrase"}
# ``s1.nome="1\u00AA V CIVEL"``; o ``nomeCompleto`` de parte dos órgãos vem ``null``, sem aspas.
_CAMPO_DA_VARA_RE = re.compile(r's(\d+)\.(codigoCompostoVara|nome|nomeCompleto)="([^"]*)"')
_ESCAPE_RE = re.compile(r"\\u([0-9A-Fa-f]{4})")


@dataclass(frozen=True)
class Consulta:
    """A busca de uma base, com os filtros já em texto; as datas são as da publicação, em ``DD/MM/AAAA``."""

    base: str
    pesquisa: str
    modo_busca: str
    tamanho_pagina: int
    inicio: str | None
    fim: str | None
    relator: str | None
    comarca: str | None
    orgao_julgador: str | None
    paginas: Paginas | None

    @classmethod
    def do_cjsg(cls, inp: InputCJSGTJMG) -> Consulta:
        """A busca de ``cjsg`` fora dos acórdãos; o schema só deixa passar um nome por filtro."""
        return cls(
            base=inp.base,
            pesquisa=inp.pesquisa,
            modo_busca=inp.modo_busca,
            tamanho_pagina=inp.tamanho_pagina,
            inicio=inp.data_publicacao_inicio,
            fim=inp.data_publicacao_fim,
            relator=inp.relator[0] if inp.relator else None,
            comarca=inp.comarca,
            orgao_julgador=inp.orgao_julgador[0] if inp.orgao_julgador else None,
            paginas=inp.paginas_normalizadas,
        )

    @classmethod
    def do_cjpg(cls, inp: InputCJPGTJMG) -> Consulta:
        """A busca de sentenças."""
        return cls(
            base=SENTENCAS,
            pesquisa=inp.pesquisa,
            modo_busca=inp.modo_busca,
            tamanho_pagina=inp.tamanho_pagina,
            inicio=inp.data_publicacao_inicio,
            fim=inp.data_publicacao_fim,
            relator=inp.relator,
            comarca=inp.comarca,
            orgao_julgador=inp.orgao_julgador,
            paginas=inp.paginas_normalizadas,
        )

    @property
    def acervo(self) -> Acervo:
        """O que muda na base da busca."""
        return ACERVOS[self.base]

    @property
    def rotulo(self) -> str:
        """Quem fala nas mensagens: ``TJMG cjpg`` ou ``TJMG cjsg (monocraticas)``."""
        return "TJMG cjpg" if self.base == SENTENCAS else f"TJMG cjsg ({self.base})"

    def params(self, pagina: int, filtros: dict[str, str]) -> dict[str, str]:
        """Os parâmetros da página ``pagina`` (1-based; o ``pg`` do portal começa em 0)."""
        fim = self.fim or ""
        if self.acervo.fim_exclusivo and (dia := ler_data_usuario(fim)):
            fim = to_br_date((dia + timedelta(days=1)).isoformat()) or ""
        return {
            "palavrasConsulta": self.pesquisa,
            "tipoFiltro": _TIPO_DE_FILTRO[self.modo_busca],
            "dataInicial": self.inicio or "",
            "dataFinal": fim,
            "resultPagina": str(self.tamanho_pagina),
            "pesquisar": "Pesquisar",
            "pg": str(pagina - 1),
            **filtros,
        }


def _opcoes(pares: list[tuple[str, str]], filtro: str, rotulo: str, onde: str) -> Opcoes[str]:
    """As opções de um filtro que aceita um código só, pelos pares ``(nome, código)``.

    O nome com mais de um código (83 juízes nas turmas recursais), sem contar o
    ``(JD Convocado)``, sai com o código ao lado, ``"FULANO (123)"``: o nome
    sozinho levanta com os que há, em vez de trazer só parte das decisões.
    """
    codigos: dict[str, set[str]] = {}
    for nome, codigo in pares:
        codigos.setdefault(SUFIXO_DO_JD.sub("", nome), set()).add(codigo)
    opcoes = []
    for nome, codigo in dict.fromkeys(pares):
        sem_sufixo = SUFIXO_DO_JD.sub("", nome)
        opcao = f"{nome} ({codigo})" if len(codigos[sem_sufixo]) > 1 else nome
        opcoes.append(Opcao(opcao, codigo, atalhos=tuple(a for a in dict.fromkeys((nome, sem_sufixo)) if a != opcao)))
    return Opcoes(opcoes, rotulo=rotulo, filtro=filtro, onde=onde)


def _varas(resposta: str) -> list[Opcao[str]]:
    """Os órgãos da resposta DWR, pelo nome curto e pelo completo; "Selecione...", o primeiro, não tem código."""
    varas: dict[str, dict[str, str]] = {}
    for indice, campo, valor in _CAMPO_DA_VARA_RE.findall(resposta):
        varas.setdefault(indice, {})[campo] = _ESCAPE_RE.sub(lambda m: chr(int(m.group(1), 16)), valor)
    return [
        Opcao(vara["nome"], vara["codigoCompostoVara"], apelidos=tuple(filter(None, [vara.get("nomeCompleto")])))
        for vara in varas.values()
        if vara.get("codigoCompostoVara") and vara.get("nome")
    ]


@dataclass(frozen=True)
class _Portal:
    """Os pedidos de uma busca: a sessão, os filtros resolvidos e as páginas."""

    consulta: Consulta
    request_fn: RequestFn
    session: requests.Session
    sleep_time: float

    def _codigo(self, form: HtmlElement, caixa: str, filtro: str, nome: str) -> str:
        """O código de ``nome`` na ``caixa`` do formulário; o nome do relator, com ou sem ``Des.(a)``."""
        pares = [(PREFIXO_DO_RELATOR.sub("", opcao), codigo) for opcao, codigo in pares_da_caixa(form, caixa)]
        if not pares:
            raise PaginaInesperadaError(
                f"{self.consulta.rotulo}: o formulário veio sem a lista de {filtro}.",
                tribunal="TJMG", etapa="formulário de busca", url=f"{BASE}/{self.consulta.acervo.formulario}",
            )
        opcoes = _opcoes(pares, filtro, self.consulta.rotulo, "no formulário")
        return opcoes.valor(PREFIXO_DO_RELATOR.sub("", nome))

    def _codigo_do_orgao(self, pedir: RequestFn, comarca: str, nome: str) -> str:
        acao = self.consulta.acervo.acao_dwr
        resposta = pedir(
            "POST",
            f"{BASE}/dwr/call/plaincall/{acao}.obtemVaras.dwr",
            data=corpo_dwr2(
                f"{acao}.obtemVaras",
                jsessionid(self.session),
                f"c0-e1=string:{comarca}",
                "c0-param0=Object_Object:{codigo:reference:c0-e1}",
            ),
            headers={"Content-Type": "text/plain"},
            perfil=PERFIL_CJSG,
        )
        if not (varas := _varas(resposta.text)):
            raise PaginaInesperadaError(
                f"{self.consulta.rotulo}: a lista de órgãos da comarca veio vazia ou noutro formato.",
                tribunal="TJMG", etapa="órgãos da comarca", url=resposta.url,
            )
        onde = f"na comarca {self.consulta.comarca!r}"
        opcoes = Opcoes(varas, rotulo=self.consulta.rotulo, filtro="orgao_julgador", onde=onde)
        return opcoes.valor(nome)

    def _filtros(self, pedir: RequestFn) -> dict[str, str]:
        """Os códigos do relator, da comarca e do órgão, lidos no formulário da base."""
        consulta, acervo = self.consulta, self.consulta.acervo
        if not (consulta.relator or consulta.comarca):
            return {}
        resposta = pedir("GET", f"{BASE}/{acervo.formulario}", perfil=PERFIL_CJSG)
        resposta.encoding = CODIFICACAO
        form = parse_html(resposta.text)
        filtros = {}
        if consulta.relator:
            filtros[acervo.relator] = self._codigo(form, acervo.relator, "relator", consulta.relator)
        if consulta.comarca:
            filtros["codigoComarca"] = self._codigo(form, "codigoComarca", "comarca", consulta.comarca)
        if consulta.orgao_julgador:
            filtros["codigoOrgaoJulgador"] = self._codigo_do_orgao(
                pedir, filtros["codigoComarca"], consulta.orgao_julgador
            )
        return filtros

    @functools.cached_property
    def filtros(self) -> dict[str, str]:
        """Resolve os nomes e só então valida o captcha: o nome errado não o gasta."""
        return resolver_nomes_e_captcha(
            self._filtros, request_fn=self.request_fn, session=self.session, sleep_time=self.sleep_time
        )

    def pagina(self, numero: int) -> str:
        """O HTML da página ``numero``, conferido que é a lista ou o aviso de nenhum registro."""
        params = self.consulta.params(numero, self.filtros)
        url = f"{BASE}/{self.consulta.acervo.rota}"
        html = fetch_page_revalidating(self.request_fn, self.session, params, url=url)
        if itens_da_lista(html) is None:
            levantar_se_sem_lista(html)
        return html


def _itens_da_pagina(html: str, numero: int, consulta: Consulta) -> int:
    """Quantas decisões a página ``numero`` das turmas recursais traz; ``0`` na que encerra a busca.

    Muitas páginas seguidas trazem os mesmos documentos, e por isso a repetição
    não diz que o portal ignorou o pedido: quem diz é a posição do primeiro
    resultado ("Listando documentos de 11 até 20").

    Raises:
        PaginaInesperadaError: Ela não é a lista, ou é a lista de outra página.
    """
    lidos = itens_da_lista(html)
    esperado = (numero - 1) * consulta.tamanho_pagina + 1
    if lidos is None:
        problema = "não traz decisões nem o aviso de nenhum registro"
    elif lidos[0] and (inicio := inicio_da_lista(html)) != esperado:
        problema = f"começa no resultado {inicio}, e não no {esperado}: o portal ignorou o pedido de página"
    else:
        return lidos[0]
    raise PaginaInesperadaError(
        f"{consulta.rotulo}: a página {numero} {problema}.", tribunal="TJMG", etapa="paginação", pagina=numero
    )


def _baixar_ate_a_vazia(portal: _Portal, *, retomada: Retomada | None) -> list[str]:
    """As páginas das turmas recursais, até a vazia ou a última pedida.

    O total não serve de limite, porque muda de uma página para outra: a
    coleta anda página a página, e a unidade guardada diz a seguinte. A página
    fora de ``paginas`` não é pedida.
    """
    paginas, rotulo = portal.consulta.paginas, portal.consulta.rotulo
    coleta: ColetaPorCursor[str] = ColetaPorCursor(
        retomada,
        lambda html: decisoes_parse([html] if html else []),
        ate=None if paginas is None else maior_pagina(paginas),
    )
    intervalo = IntervaloEntrePedidos()
    while coleta.por_pedir:
        numero = coleta.unidade
        if not pagina_pedida(paginas, numero):
            coleta.guardar(None, numero + 1)
            continue
        try:
            with intervalo.pedido(portal.sleep_time):
                html = portal.pagina(numero)
            n_itens = _itens_da_pagina(html, numero, portal.consulta)
        except Exception as exc:
            if retomada is not None and (parcial := retomada.coleta_parcial(exc)):
                parcial.ajustar_resultado(sem_documento_repetido)
                raise parcial from exc
            mensagem = (
                f"{rotulo}: a página {numero} falhou ({descrever_erro(exc)}), e a busca parou. As páginas baixadas "
                "antes estão, já lidas, no atributo .resultado do erro; com retomada=, repetir a chamada continua "
                "de onde ela parou."
            )
            levantar_coleta_parcial(decisoes_parse, coleta.guardadas, exc, functools.partial(str, mensagem))
            raise
        if not n_itens:
            # A vazia também fica guardada: numa busca sem resultado, é ela que diz a base e as colunas.
            coleta.guardar(html, None)
            coleta.concluir()
            break
        coleta.guardar(html, numero + 1)
    if paginas is None:
        avisar(
            f"{rotulo}: o portal repete documentos entre as páginas e muda o total durante a busca. O juscraper tira "
            "os repetidos, mas a coleta pode não trazer todas as decisões."
        )
    return coleta.guardadas


def decisoes_download(
    consulta: Consulta,
    *,
    sleep_time: float,
    request_fn: RequestFn,
    session: requests.Session,
    retomada: Retomada | None = None,
) -> list[str]:
    """Baixa as páginas de uma base; com ``retomada``, grava cada uma na pasta e o retorno é vazio."""
    portal = _Portal(consulta, request_fn, session, sleep_time)
    if consulta.acervo.repete and not contando():
        return _baixar_ate_a_vazia(portal, retomada=retomada)

    def contar(html: str) -> Contagem:
        return contagem_pelos_resultados(
            total_da_lista(html), resultados_por_pagina=consulta.tamanho_pagina, tribunal="TJMG"
        )

    if consulta.acervo.repete:
        ressalvar("aproximado", "O TJMG repete documentos das turmas recursais e muda o total entre as páginas.")
    return baixar_paginas_pedidas(
        consulta.paginas,
        portal.pagina,
        contar,
        OpcoesDoLaco(
            tribunal="TJMG",
            ler_parcial=sentencas_parse if consulta.base == SENTENCAS else decisoes_parse,
            sleep_time=sleep_time,
            itens_da_pagina=itens_da_lista,
            itens="decisões",
            retomada=retomada,
        ),
    )
