"""Exceções compartilhadas pela infraestrutura HTTP/parse de juscraper.

Página de erro não vira busca vazia: vira exceção, ou linha com ``motivo_falha`` nos lotes.
"""
from __future__ import annotations

from contextlib import contextmanager
from functools import cached_property, partial
from importlib import import_module
from typing import TYPE_CHECKING, ClassVar, cast

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

    import pandas as pd
    import requests


class _RecriaSemInit(Exception):
    """Base das exceções cujo ``__init__`` pede outros argumentos que não a mensagem.

    Pickle e ``copy`` recriam o erro sem o ``__init__`` (que quebraria com só a
    mensagem), com os atributos e a causa encadeada.
    """

    def __reduce__(self) -> tuple[object, ...]:
        """Recria o erro com ``args``, atributos e causa, sem o ``__init__``."""
        return (_recriar_sem_init, (type(self), *self.args), (self._atributos_para_pickle(), self.__cause__))

    def _atributos_para_pickle(self) -> dict[str, object]:
        return self.__dict__

    def __setstate__(self, state: object) -> None:
        """Restaura também pickles anteriores, cujo estado era só o dicionário."""
        if state is None:
            return
        if isinstance(state, dict):
            self.__dict__.update(state)
            return
        atributos, causa = cast("tuple[dict[str, object], BaseException | None]", state)
        self.__dict__.update(atributos)
        self.__cause__ = causa


TRECHO_DO_CORPO = 200
"""Quantos caracteres do começo do corpo vão na mensagem de erro de uma resposta inválida."""


_HEAPTYPE = 1 << 9
"""``Py_TPFLAGS_HEAPTYPE``: a classe foi definida em Python, e não em C."""


def _recriar_sem_init(cls: type[BaseException], *args: object) -> BaseException:
    # O ``__init__`` fica de fora. O ``__new__`` é o da base em C que dá o formato do objeto, pela cadeia de
    # ``__base__``, e não o primeiro do MRO: no erro que também é ``requests.HTTPError``, o MRO acha
    # ``ValueError.__new__``, que o Python recusa porque o formato é o do ``OSError``. E o ``OSError`` de
    # ``__init__`` próprio deixa ``args`` vazio para o ``__init__`` preencher; por isso ``args`` é reposto.
    base = cls
    while base.__flags__ & _HEAPTYPE:
        base = cast("type[BaseException]", base.__base__)
    erro = base.__new__(cls, *args)
    erro.args = args
    return erro


class RetryExhaustedError(_RecriaSemInit):
    """Levantada quando ``_request_with_retry`` esgota as tentativas em status retryable (429/5xx)."""

    def __init__(self, status_code: int | None, attempts: int) -> None:
        """Guarda o último status e o número de tentativas.

        Args:
            status_code: Status HTTP da última tentativa; ``None`` sem resposta.
            attempts: Número de tentativas feitas.
        """
        self.status_code = status_code
        self.attempts = attempts
        super().__init__(
            f"HTTP request failed after {attempts} attempts (last status: {status_code})"
        )


class HTTPSemanticError(Exception):
    """Base para respostas HTTP-200 semanticamente erradas (página de erro disfarçada).

    Subclasses concretas ficam nos parsers que detectam o erro (captcha expirado,
    sessão inválida, formulário não submetido).
    """


class PaginaInesperadaError(_RecriaSemInit, HTTPSemanticError, ValueError, RuntimeError):
    """A resposta não é a página que o fluxo espera, ou contradiz a contagem da busca.

    Levantada pelos helpers de :mod:`juscraper.utils.pagination` que conferem
    cada resposta: página de outro tipo (formulário, sessão expirada), página
    sem itens dentro do total ou repetida, contagem ausente ou menor que as
    linhas. Vira o motivo :data:`juscraper.core.failures.MOTIVO_RESPOSTA_INESPERADA`.
    Também é ``ValueError`` e ``RuntimeError``.

    Attributes:
        tribunal: Sigla do tribunal ou nome do agregador.
        etapa: Onde a conferência falhou (``"contagem"``, ``"paginação"``, ``"cjsg"``).
        pagina: Página da busca, quando a etapa é paginada.
        url: Endereço da resposta, quando conhecido.
    """

    def __init__(
        self,
        mensagem: str,
        *,
        tribunal: str,
        etapa: str,
        pagina: int | None = None,
        url: str | None = None,
    ) -> None:
        """Guarda a mensagem e o contexto descrito em Attributes."""
        self.tribunal = tribunal
        self.etapa = etapa
        self.pagina = pagina
        self.url = url
        super().__init__(mensagem)


class BuscaRecusadaError(PaginaInesperadaError):
    """O portal recusou a busca e disse por quê.

    O formulário volta com a mensagem de validação do portal no lugar dos
    resultados, ou chega o envelope JSON de erro. A mensagem traz o texto do
    portal, para saber o que corrigir na busca. Na coleta, segue o caminho de
    :class:`PaginaInesperadaError`.

    Attributes:
        mensagem_do_portal: O texto da recusa, como o portal o mostra.
    """

    def __init__(
        self,
        mensagem_do_portal: str,
        *,
        tribunal: str,
        etapa: str,
        pagina: int | None = None,
        url: str | None = None,
    ) -> None:
        """Guarda a mensagem do portal e o contexto (ver :class:`PaginaInesperadaError`)."""
        self.mensagem_do_portal = mensagem_do_portal
        super().__init__(
            f'{tribunal} {etapa}: o portal recusou a busca: "{mensagem_do_portal}"',
            tribunal=tribunal,
            etapa=etapa,
            pagina=pagina,
            url=url,
        )


class HtmlForaDosLimitesError(PaginaInesperadaError):
    """O HTML passa dos limites que :mod:`juscraper.core.html` lê.

    Sai quando a resposta passa de :data:`juscraper.core.html.LIMITE_DO_HTML`
    ou quando a ``libxml2`` para de ler antes do fim. Na coleta, segue o
    caminho de :class:`PaginaInesperadaError`; ``tribunal`` sai vazio da
    leitura e é preenchido por ``exigir_pagina``.
    """

    def __init__(
        self,
        mensagem: str,
        *,
        tribunal: str = "",
        etapa: str = "leitura do HTML",
        pagina: int | None = None,
        url: str | None = None,
    ) -> None:
        """Guarda a mensagem e o contexto, quando quem a levanta o conhece."""
        super().__init__(mensagem, tribunal=tribunal, etapa=etapa, pagina=pagina, url=url)


class CaptchaEsgotadoError(HTTPSemanticError, RuntimeError):
    """O portal recusou o captcha resolvido em todas as tentativas de uma consulta.

    Vira o motivo :data:`juscraper.core.failures.MOTIVO_CAPTCHA_ESGOTADO`.
    """


class ExtraAusenteError(_RecriaSemInit, ImportError):
    """Falta o pacote de um extra opcional do juscraper (``pip install 'juscraper[<extra>]'``).

    Levantada via :func:`importando_extra`. Não vira falha da linha: propaga,
    porque nenhuma consulta seguinte passaria. É ``ImportError``, com ``name``
    igual ao pacote que falta.

    Attributes:
        pacote: Módulo que não pôde ser importado (``"playwright"``).
        extra: Extra do juscraper que o traz (``"navegador"``).
        tribunal: Sigla do tribunal que precisou do pacote, ou ``None``
            quando o uso não é de um tribunal só (o login pelo gov.br).
    """

    def __init__(
        self,
        pacote: str,
        extra: str,
        *,
        uso: str,
        tribunal: str | None = None,
        complemento: str = "",
    ) -> None:
        """Monta a mensagem comum com o uso, o pacote e o extra a instalar.

        Args:
            pacote: Módulo que não pôde ser importado.
            extra: Extra do juscraper que o traz.
            uso: O que precisa do pacote, em minúscula; abre a mensagem.
            tribunal: Sigla do tribunal, que vai no começo da mensagem.
            complemento: Frase acrescentada ao fim da mensagem.
        """
        self.pacote = pacote
        self.extra = extra
        self.tribunal = tribunal
        sujeito = f"{tribunal}: {uso}" if tribunal else uso[:1].upper() + uso[1:]
        mensagem = (
            f"{sujeito} precisa do pacote opcional `{pacote}`. "
            f"Instale o extra que o traz: `pip install 'juscraper[{extra}]'`."
        )
        super().__init__(f"{mensagem} {complemento}" if complemento else mensagem, name=pacote)

    def __setstate__(self, state: object) -> None:
        """Restaura também ``name`` e ``msg`` do ``ImportError``, que não ficam no ``__dict__``."""
        super().__setstate__(state)
        self.name = self.pacote
        self.msg = str(self.args[0]) if self.args else ""


def falta_o_pacote(exc: ImportError, pacote: str) -> bool:
    """Diz se ``exc`` é a falta de ``pacote`` (``ModuleNotFoundError`` dele ou de um submódulo).

    Os demais ``ImportError`` são do pacote instalado e quebrado.
    """
    nome = exc.name or ""
    return isinstance(exc, ModuleNotFoundError) and (nome == pacote or nome.startswith(f"{pacote}."))


@contextmanager
def importando_extra(erro: ExtraAusenteError) -> Generator[None, None, None]:
    """Envolve o import tardio de um extra opcional: falta do pacote vira ``erro``, e o resto sobe como veio.

    Args:
        erro: O erro a levantar quando o pacote falta.

    Raises:
        ExtraAusenteError: ``erro``, quando o pacote falta.
        ImportError: O original, quando o pacote está instalado e não carrega.
    """
    try:
        yield
    except ImportError as exc:
        if not falta_o_pacote(exc, erro.pacote):
            raise
        raise erro from exc


class TxtcaptchaAusenteError(ExtraAusenteError, RuntimeError):
    """O raspador precisa ler um captcha de imagem, e o ``txtcaptcha`` (extra ``[captcha]``) não está instalado.

    Levantada por :func:`juscraper.core.captcha.exigir_txtcaptcha`. Também é
    ``RuntimeError``.

    Attributes:
        tribunal: Sigla do tribunal cujo captcha seria lido.
    """

    tribunal: str

    def __init__(self, tribunal: str) -> None:
        """Monta a mensagem com o tribunal e o extra a instalar."""
        super().__init__("txtcaptcha", "captcha", uso="a leitura do captcha de imagem", tribunal=tribunal)


class NavegadorIndisponivelError(_RecriaSemInit, RuntimeError):
    """O Chromium do Playwright, que obtém o cookie do AWS WAF, não abriu nesta máquina.

    Em geral, falta instalá-lo (``playwright install chromium``): o extra
    ``juscraper[navegador]`` traz só o pacote. O portal não bloqueou nada; como o
    :class:`ExtraAusenteError`, propaga, porque nenhuma consulta seguinte passaria.

    Attributes:
        tribunal: Sigla do tribunal que precisou do navegador.
    """

    def __init__(self, tribunal: str, motivo: str, complemento: str = "") -> None:
        """Monta a mensagem com o ``motivo`` do Playwright e o que rodar; ``complemento`` vai no fim."""
        self.tribunal = tribunal
        super().__init__(
            f"{tribunal}: o Chromium do Playwright, que obtém o cookie do AWS WAF, não abriu ({motivo}). "
            "Rode `playwright install chromium` ou, no Linux em que faltam bibliotecas do sistema, "
            f"`playwright install --with-deps chromium`. {complemento}".rstrip()
        )


class BotChallengeBlockedError(_RecriaSemInit):
    """Levantada quando um portal bloqueia o request via bot manager (ex.: Akamai, CloudFront).

    Quem levanta diz qual bot manager bloqueou (``bot_manager``, obrigatório).
    A mensagem padrão, sem status HTTP, serve ao bloqueio do IP (o 403 com
    corpo curto ``Access Denied`` da Akamai, o 403 do CloudFront), em que
    retentar com a mesma sessão não adianta: orienta a aguardar alguns minutos
    ou trocar de IP. O desafio que pede outra saída (um navegador que executa
    JavaScript, por exemplo) passa ``mensagem`` própria. Os métodos com ``motivo_falha``
    por linha a registram como
    :data:`juscraper.core.failures.MOTIVO_BLOQUEIO_ANTI_BOT`; os demais a propagam.

    Attributes:
        tribunal: Sigla do tribunal ou nome do agregador.
        url: Endereço bloqueado.
        reference: Referência que o bot manager informa no corpo ou nos cabeçalhos, quando há.
        bot_manager: Nome do bloqueador (``"Akamai"``, ``"Cloudflare"``, ``"CloudFront"``, ``"AWS WAF"``,
            ``"F5"``, ``"WAF"``).
    """

    def __init__(
        self,
        tribunal: str,
        url: str,
        reference: str | None = None,
        *,
        bot_manager: str,
        mensagem: str | None = None,
    ) -> None:
        """Guarda o contexto do bloqueio e monta a mensagem.

        Args:
            tribunal: Sigla do tribunal ou nome do agregador.
            url: Endereço bloqueado.
            reference: Referência que o bot manager informa no corpo ou nos cabeçalhos, quando há.
            bot_manager: Nome do bloqueador (``"Akamai"``, ``"CloudFront"``...), também na mensagem.
            mensagem: Texto que substitui a mensagem padrão do bloqueio do IP.
        """
        self.tribunal = tribunal
        self.url = url
        self.reference = reference
        self.bot_manager = bot_manager
        if mensagem is None:
            mensagem = (
                f"O bot manager ({bot_manager}) do {tribunal} bloqueou a requisição em {url}, "
                f"provavelmente limitando o seu IP — aguarde alguns minutos antes de tentar de novo "
                f"ou troque de IP (VPN, hotspot)."
            )
            if reference:
                mensagem += f" Reference: {reference}."
        super().__init__(mensagem)


class BloqueioAntiBotWarning(UserWarning):
    """Aviso agregado de um lote em que alguma linha saiu com ``bloqueio_anti_bot``.

    O aviso único do fim do lote (:func:`juscraper.core.failures.avisar_falhas`)
    sai nesta categoria quando alguma falha é um bloqueio anti-bot. Para tratar
    só o bloqueio: ``warnings.simplefilter("error", BloqueioAntiBotWarning)``.
    """


class ProcessoEmOutroTribunalWarning(UserWarning):
    """Aviso de que o número pedido a um tribunal pode ter o andamento atual em outro.

    ``jus.cpopg`` e ``jus.vinculos`` o emitem com os números que o primeiro tribunal não mostrou e o segundo recebeu.
    """


class WafChallengeError(BotChallengeBlockedError):
    """Levantada quando o AWS WAF desafia de novo logo depois de o cookie ser renovado.

    Também sai quando o cookie ``aws-waf-token`` (:mod:`juscraper.core.waf`)
    não pôde ser obtido. Nos dois casos, nenhum item seguinte passaria.
    """

    def __init__(self, tribunal: str, url: str, motivo: str | None = None) -> None:
        """Monta a mensagem do desafio repetido ou, com ``motivo``, do cookie não obtido."""
        if motivo is None:
            mensagem = (
                f"O WAF do {tribunal} desafiou de novo logo apos a renovacao do cookie "
                f"aws-waf-token em {url}. Aguarde alguns minutos antes de tentar outra vez."
            )
        else:
            mensagem = f"O WAF do {tribunal} desafiou em {url}, e o cookie aws-waf-token nao foi obtido: {motivo}"
        super().__init__(tribunal, url, bot_manager="AWS WAF", mensagem=mensagem)


class DesafioF5Error(BotChallengeBlockedError):
    """O bot manager F5 (TSPD) serviu, com HTTP 200, um desafio JavaScript no lugar da resposta.

    O raspador não resolve o desafio: reconhece a página
    (:func:`juscraper.core.anti_bot.conferir_desafio_f5`) e levanta, sem nova tentativa.
    """

    def __init__(self, tribunal: str, url: str, dica: str) -> None:
        """Monta a mensagem do desafio; ``dica`` diz o que fazer no tribunal."""
        mensagem = (
            f"O bot manager (F5) do {tribunal} serviu um desafio JavaScript em {url} no lugar da "
            f"resposta, e o juscraper não resolve o desafio. {dica}"
        )
        super().__init__(tribunal, url, bot_manager="F5", mensagem=mensagem)


class FalhaDeAutenticacaoError(Exception):
    """Base da falha de autenticação que vale para todo pedido seguinte: o token ou a sessão de login.

    Propaga em todo laço: nenhum item seguinte passaria sem novo token ou novo login.

    ``passageira`` diz se repetir a mesma chamada pode passar sem novo token.
    ``interrupcao`` nomeia o erro na nota das falhas anteriores ("do 401").
    """

    passageira: ClassVar[bool] = False
    interrupcao: ClassVar[str] = "da falha de autenticação"


if TYPE_CHECKING:

    class CredencialRecusadaError(requests.HTTPError, FalhaDeAutenticacaoError):
        """HTTP 401 da credencial de quem usa a biblioteca."""

        interrupcao: ClassVar[str]

    class PrazoTotalEsgotadoError(requests.Timeout):
        """O pedido HTTP passou do prazo total."""
else:
    _EXCECOES_HTTP = frozenset({"CredencialRecusadaError", "PrazoTotalEsgotadoError"})

    def __getattr__(nome: str) -> object:
        """Carrega as exceções que herdam de ``requests`` só quando referenciadas."""
        if nome not in _EXCECOES_HTTP:
            raise AttributeError(f"module {__name__!r} has no attribute {nome!r}")
        valor = getattr(import_module("juscraper.core._excecoes_http"), nome)
        globals()[nome] = valor
        return valor

    def __dir__() -> list[str]:
        return sorted({*globals(), *_EXCECOES_HTTP})


class PastaRecusadaError(ValueError):
    """A pasta de ``retomada=`` não serve para esta busca; repetir a chamada não resolve.

    Outra busca, arquivos alheios, manifesto corrompido ou outra execução na
    pasta. Nunca vira :class:`ColetaParcialError`.
    """


class ColetaParcialError(_RecriaSemInit, RuntimeError):
    """Levantada quando parte de uma coleta falha e o resultado ficaria incompleto.

    Devolver só o que passou faria o parcial se passar por completo; por isso
    a falha sobe, e o trabalho já feito vem no próprio erro. Sai do auto-chunk
    por data, da paginação que para no meio (``cjsg``/``cjpg``, DataJud,
    ComunicaCNJ, PDPJ) e das páginas baixadas que não podem ser lidas. A
    mensagem diz o que falta (páginas, intervalo de datas, alias ou arquivo).

    O ``__cause__`` é a primeira falha ou, quando o erro de uma etapa vira o de
    outra, o ``ColetaParcialError`` de dentro; :func:`causa_original` chega à
    falha original.

    Attributes:
        resultado: ``DataFrame`` do que foi coletado e lido antes da falha,
            também quando o erro sobe de um ``*_download``. Com ``retomada=``,
            as tabelas da pasta são lidas no primeiro acesso. No
            ``jus.cpopg`` e no ``jus.cposg``, é o dicionário de tabelas do
            retorno deles.
        falhas: Lista de ``(inicio, fim, excecao)`` das partes que falharam;
            ``inicio`` e ``fim`` são ``None`` fora da divisão por data.
    """

    def __init__(
        self,
        mensagem: str,
        *,
        resultado: pd.DataFrame | Callable[[], pd.DataFrame],
        falhas: list[tuple[str | None, str | None, Exception]],
    ) -> None:
        """Guarda o resultado parcial e as falhas.

        Args:
            mensagem: Texto do erro, com o que faltou coletar.
            resultado: DataFrame do que foi coletado, ou a função sem
                argumentos que o lê no primeiro acesso a ``resultado``.
            falhas: Lista de ``(inicio, fim, excecao)`` das partes que falharam.
        """
        super().__init__(mensagem)
        if callable(resultado):
            self._ler_resultado = resultado
        else:
            self.resultado = resultado
        self.falhas = falhas

    @cached_property
    def resultado(self) -> pd.DataFrame:
        """O DataFrame do que foi coletado antes da falha, lido no primeiro acesso quando o erro guarda a leitura."""
        lido = self._ler_resultado()
        # Guardado antes de soltar a leitura, que prende a coleta: outro acesso já acha o valor.
        self.__dict__["resultado"] = lido
        self.__dict__.pop("_ler_resultado", None)
        return lido

    def ajustar_resultado(self, ajuste: Callable[[pd.DataFrame], pd.DataFrame]) -> None:
        """Troca ``resultado`` por ``ajuste(resultado)``; com a leitura ainda por fazer, o ajuste vem depois dela."""
        if "resultado" in self.__dict__:
            self.resultado = ajuste(self.resultado)
            return
        ler = self._ler_resultado
        self._ler_resultado = lambda: ajuste(ler())

    def _atributos_para_pickle(self) -> dict[str, object]:
        """Lê o ``resultado`` antes; se a leitura falha, o ``resultado`` da cópia levanta essa falha."""
        atributos = vars(self).copy()
        if "_ler_resultado" in atributos:
            del atributos["_ler_resultado"]
            try:
                atributos["resultado"] = self.resultado
            except Exception as falha:  # noqa: BLE001 - qualquer falha da leitura vai na cópia, que a relança no acesso
                atributos["_ler_resultado"] = partial(_relancar, falha.with_traceback(None))
        return atributos


def causa_original(exc: BaseException) -> BaseException:
    """A falha original de ``exc``: a primeira exceção da cadeia de ``__cause__`` que não é ``ColetaParcialError``.

    Sem ``__cause__``, segue para a primeira entrada de ``falhas``; outra
    exceção volta como veio. Ex.: ``isinstance(causa_original(erro),
    requests.HTTPError)`` diz se a coleta parou numa falha HTTP.
    """
    vistos: set[int] = set()
    while isinstance(exc, ColetaParcialError) and id(exc) not in vistos:
        vistos.add(id(exc))
        seguinte = exc.__cause__ or (exc.falhas[0][2] if exc.falhas else None)
        if seguinte is None:
            break
        exc = seguinte
    return exc


def _relancar(erro: BaseException) -> pd.DataFrame:
    """O ``resultado`` da cópia de um ``ColetaParcialError`` cuja leitura falhou: a mesma falha, sem acumular frames."""
    raise erro.with_traceback(None)


class InvalidJSONResponseError(_RecriaSemInit, HTTPSemanticError, ValueError):
    """Resposta com status < 400 cujo corpo não é o JSON esperado.

    Levantada por ``_request_with_retry`` no perfil com ``expect_json=True`` e por
    :func:`juscraper.core.corpo_json.exigir_json`. Também cobre o JSON válido
    fora da forma do endpoint (``forma_errada`` vale ``True``), sinal de
    mudança de contrato da API. :meth:`da_resposta` monta o primeiro caso e
    :meth:`fora_da_forma`, o segundo. Também é ``ValueError``.
    """

    # Default de classe: o pickle de antes do atributo não o traz no estado.
    forma_errada: bool = False

    def __init__(  # noqa: PLR0913 - construtor publicado: os cinco posicionais ficam, forma_errada só por nome
        self,
        url: str,
        status_code: int,
        attempts: int,
        content_type: str | None = None,
        snippet: str | None = None,
        *,
        forma_errada: bool = False,
    ) -> None:
        """Guarda o contexto da requisição e monta a mensagem.

        Args:
            url: Endereço da requisição.
            status_code: Status HTTP da resposta.
            attempts: Número de tentativas feitas.
            content_type: Cabeçalho ``Content-Type`` da resposta.
            snippet: Início do corpo da resposta, para a mensagem.
            forma_errada: ``True`` quando o corpo é JSON, mas fora da forma do endpoint.
        """
        self.url = url
        self.status_code = status_code
        self.attempts = attempts
        self.content_type = content_type
        self.snippet = snippet
        self.forma_errada = forma_errada
        problema = "Resposta JSON fora da forma esperada" if forma_errada else "Resposta sem JSON válido"
        msg = (
            f"{problema} em {url} após {attempts} tentativa(s) "
            f"(status {status_code}, content-type {content_type!r})."
        )
        if snippet and snippet.strip():
            msg += f" Início do corpo: {snippet!r}"
        super().__init__(msg)

    @classmethod
    def da_resposta(
        cls, response: requests.Response, *, url: str | None = None, attempts: int = 1
    ) -> InvalidJSONResponseError:
        """O erro do corpo que não é JSON, com status, ``Content-Type`` e o começo do corpo (:data:`TRECHO_DO_CORPO`).

        Args:
            response: A resposta cujo corpo não é JSON.
            url: Endereço que vai na mensagem. ``None`` usa ``response.url``.
            attempts: Quantas vezes o corpo foi lido.
        """
        return cls._da_resposta(response, url, attempts, forma_errada=False)

    @classmethod
    def fora_da_forma(cls, response: requests.Response, *, url: str | None = None) -> InvalidJSONResponseError:
        """O erro do corpo JSON que não tem a forma do endpoint, com o mesmo contexto de :meth:`da_resposta`.

        Para a forma interna conferida depois de ``exigir_json`` (objeto sem a chave esperada).

        Args:
            response: A resposta com o JSON fora da forma.
            url: Endereço que vai na mensagem. ``None`` usa ``response.url``.
        """
        return cls._da_resposta(response, url, 1, forma_errada=True)

    @classmethod
    def _da_resposta(
        cls, response: requests.Response, url: str | None, attempts: int, *, forma_errada: bool
    ) -> InvalidJSONResponseError:
        return cls(
            url if url is not None else response.url,
            response.status_code,
            attempts,
            response.headers.get("Content-Type"),
            response.text[:TRECHO_DO_CORPO],
            forma_errada=forma_errada,
        )
