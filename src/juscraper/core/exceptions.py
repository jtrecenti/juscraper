"""Exceções compartilhadas pela infraestrutura HTTP/parse de juscraper.

`RetryExhaustedError` é levantada por `core.http.HTTPScraper._request_with_retry`
quando todas as tentativas de retry esgotaram em status retryable (429/5xx).

`HTTPSemanticError` é a base abstrata para casos de "HTTP-200 com página de erro"
(captcha expirado, sessão inválida, formulário não submetido). Subclasses concretas
ficam nos parsers que detectam o erro, seguindo a **Regra de generalização** de
``CONTRIBUTING.md`` > **Regras de todo PR**. Página de erro não vira busca vazia: ver
``docs/_dev/falhas.md`` > **Falha por linha**.
"""
from __future__ import annotations

from contextlib import contextmanager
from functools import cached_property, partial
from typing import TYPE_CHECKING, ClassVar, cast

import requests

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    import pandas as pd


class _RecriaSemInit(Exception):
    """Base das exceções cujo ``__init__`` pede outros argumentos que não a mensagem.

    ``args`` só guarda a mensagem: sem o ``__reduce__`` abaixo, pickle e
    ``copy`` chamariam ``__init__(mensagem)`` e quebrariam, o que perderia o
    erro numa coleta rodada em ``ProcessPoolExecutor``. O erro é recriado sem
    passar pelo ``__init__``, e os atributos e a causa encadeada voltam pelo
    estado serializado; vale também para as subclasses com ``__init__`` próprio.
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
    """Levantada quando ``_request_with_retry`` esgota o número de tentativas."""

    def __init__(self, status_code: int | None, attempts: int) -> None:
        """Guarda o último status e o número de tentativas.

        Args:
            status_code: Status HTTP da última tentativa; ``None`` quando ela
                falhou sem resposta.
            attempts: Número de tentativas feitas.
        """
        self.status_code = status_code
        self.attempts = attempts
        super().__init__(
            f"HTTP request failed after {attempts} attempts (last status: {status_code})"
        )


class HTTPSemanticError(Exception):
    """Base para respostas HTTP-200 semanticamente erradas (página de erro disfarçada)."""


class PaginaInesperadaError(_RecriaSemInit, HTTPSemanticError, ValueError, RuntimeError):
    """A resposta não é a página que o fluxo espera, ou contradiz a contagem da busca.

    Levantada pelos helpers de :mod:`juscraper.utils.pagination` que conferem
    cada resposta antes de se ler algo dela: ``exigir_pagina`` (página de
    outro tipo, como formulário, sessão expirada ou etapa intermediária),
    ``ConferenciaDePaginas`` e ``baixar_paginas_pedidas`` (página dentro do total
    sem itens, ou que repete uma anterior) e ``resolve_total_pages``
    (contagem ausente ou menor que as linhas da página). Sem a conferência,
    essas respostas viram busca vazia ou coleta menor sem erro.

    Vira o motivo :data:`juscraper.core.failures.MOTIVO_RESPOSTA_INESPERADA`.
    Herda de ``ValueError`` e de ``RuntimeError``, os erros que esses
    caminhos levantavam antes dela, para que o ``except`` de quem já os
    capturava continue valendo.

    Attributes:
        tribunal: Sigla do tribunal ou nome do agregador.
        etapa: Onde a conferência falhou (``"contagem"``, ``"paginação"``,
            ``"cjsg"``, ``"passo 3: escolha do tipo"``).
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
        """Guarda o contexto da conferência que falhou.

        Args:
            mensagem: Texto do erro.
            tribunal: Sigla do tribunal ou nome do agregador.
            etapa: Onde a conferência falhou.
            pagina: Página da busca, quando a etapa é paginada.
            url: Endereço da resposta, quando conhecido.
        """
        self.tribunal = tribunal
        self.etapa = etapa
        self.pagina = pagina
        self.url = url
        super().__init__(mensagem)


class BuscaRecusadaError(PaginaInesperadaError):
    """O portal recusou a busca e disse por quê.

    É a página de recusa que o raspador reconhece: o formulário de volta com
    a mensagem de validação do portal (eSAJ ``#mensagemRetorno``, TJMG
    ``p.erro``, TJPE ``rich-messages``) no lugar dos resultados, numa resposta
    HTTP 200, ou o envelope JSON de erro com status de erro (Falcão e STF).
    A mensagem do
    erro traz o texto do portal, para quem usa a biblioteca saber o que
    corrigir na busca, em vez de um aviso genérico de página inesperada. Os
    critérios que o portal exige e que a biblioteca conhece são conferidos
    antes da requisição, no schema; este erro é a recusa que chega mesmo
    assim.

    Herda de :class:`PaginaInesperadaError`: segue o mesmo caminho na coleta
    (``ColetaParcialError`` com as páginas anteriores, motivo
    ``resposta_inesperada``) e continua capturada por quem já capturava a
    página inesperada.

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
        """Guarda a mensagem do portal e o contexto da busca recusada.

        Args:
            mensagem_do_portal: O texto da recusa, como o portal o mostra.
            tribunal: Sigla do tribunal ou nome do agregador.
            etapa: Onde a recusa chegou (``"cjpg"``, ``"contagem"``).
            pagina: Página da busca, quando a etapa é paginada.
            url: Endereço da resposta, quando conhecido.
        """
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
    (recusada antes do parse) ou quando a ``libxml2`` para de ler antes do fim
    (aninhamento, nó de texto ou atributo além dos limites dela). Sem ela, a
    página gigante consumiria memória sem limite, e a cortada pela ``libxml2``
    viria incompleta em silêncio.

    Herda de :class:`PaginaInesperadaError`: segue o mesmo caminho na coleta
    (motivo ``resposta_inesperada`` na linha, ``ColetaParcialError`` com as
    páginas anteriores no laço de páginas). A leitura do HTML não sabe de que
    portal ele veio, então ``tribunal`` sai vazio dela; ``exigir_pagina``
    (``utils/pagination/conferencia.py``) a levanta de novo com o tribunal, a
    etapa, a página e a URL.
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
        """Guarda a mensagem e o contexto, quando quem a levanta o conhece.

        Args:
            mensagem: Texto do erro, com o limite que a resposta passou.
            tribunal: Sigla do tribunal ou nome do agregador.
            etapa: Onde a leitura falhou.
            pagina: Página da busca, quando a etapa é paginada.
            url: Endereço da resposta, quando conhecido.
        """
        super().__init__(mensagem, tribunal=tribunal, etapa=etapa, pagina=pagina, url=url)


class CaptchaEsgotadoError(HTTPSemanticError, RuntimeError):
    """O portal recusou o captcha resolvido em todas as tentativas de uma consulta.

    Vira o motivo :data:`juscraper.core.failures.MOTIVO_CAPTCHA_ESGOTADO`.
    Herda de ``RuntimeError``, que era o erro levantado antes dela.
    """


class ExtraAusenteError(_RecriaSemInit, ImportError):
    """Falta o pacote de um extra opcional do juscraper (``pip install 'juscraper[<extra>]'``).

    O import tardio de um extra opcional passa por :func:`importando_extra`,
    que só levanta esta exceção quando falta o próprio pacote; ``raise
    ImportError(...)`` escrito à mão não passa no gate de
    ``tests/core/test_extra_ausente.py``. Não vira
    falha da linha: nenhuma consulta seguinte passaria, e a mensagem diz o que
    instalar. Os lotes a deixam propagar por ``except ExtraAusenteError``, e o
    WAF, por ``except ImportError``.
    Herda de ``ImportError``, o erro levantado antes dela, e ``name`` é o
    pacote que falta.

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
            uso: O que precisa do pacote, em minúscula (``"a leitura do
                captcha de imagem"``); abre a mensagem.
            tribunal: Sigla do tribunal, que vai no começo da mensagem.
            complemento: Frase acrescentada ao fim, como um passo a mais
                da instalação ou outro caminho sem o extra.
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

    Os demais ``ImportError`` são do pacote instalado e quebrado: uma
    dependência dele ausente (o ``greenlet`` do Playwright), versão sem o nome
    importado (``cannot import name``) ou extensão nativa que não carrega.
    """
    nome = exc.name or ""
    return isinstance(exc, ModuleNotFoundError) and (nome == pacote or nome.startswith(f"{pacote}."))


@contextmanager
def importando_extra(erro: ExtraAusenteError) -> Iterator[None]:
    """Envolve o import tardio de um extra opcional: falta do pacote vira ``erro``, e o resto sobe como veio.

    Só vira ``erro`` (com o original encadeado) o ``ImportError`` de
    :func:`falta_o_pacote`. Os demais sobem como vieram, porque a mensagem de
    ``erro`` mandaria instalar o que já está instalado.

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

    Levantada por :func:`juscraper.core.captcha.exigir_txtcaptcha`, com o
    ``ImportError`` original encadeado. Herda de :class:`ExtraAusenteError`,
    que é ``ImportError`` (o erro que o TRF6 levantava antes dela), e de
    ``RuntimeError`` (o do TJMG), para que o ``except`` de quem já os
    capturava continue valendo.

    Attributes:
        tribunal: Sigla do tribunal cujo captcha seria lido.
    """

    tribunal: str

    def __init__(self, tribunal: str) -> None:
        """Monta a mensagem com o tribunal e o extra a instalar.

        Args:
            tribunal: Sigla do tribunal cujo captcha seria lido.
        """
        super().__init__("txtcaptcha", "captcha", uso="a leitura do captcha de imagem", tribunal=tribunal)


class BotChallengeBlockedError(_RecriaSemInit):
    """Levantada quando um portal bloqueia o request via bot manager (ex.: Akamai, CloudFront).

    O sintoma típico é HTTP 403 com body curto ``Access Denied`` e uma referência
    Akamai (``Reference #...``); o cookie de challenge (``ak_bmsc``) nem chega
    a ser emitido. Isso normalmente significa que o IP do cliente foi
    rate-limited — não adianta retentar com a mesma sessão.

    Mensagem orienta o usuário a aguardar alguns minutos antes de tentar de
    novo, ou trocar de IP (VPN, hotspot). O bloqueio é session-wide: nenhum
    item do batch vai conseguir passar. Os métodos com ``motivo_falha`` por
    linha a registram como linha (ver
    :data:`juscraper.core.failures.MOTIVO_BLOQUEIO_ANTI_BOT`); os demais a
    propagam.

    ``bot_manager`` nomeia o bloqueador na mensagem. O default é ``"Akamai"``
    (TRFs); o agregador Falcao passa ``"CloudFront"``, cujo 403 é uma página
    HTML ``The request could not be satisfied`` servida pelo próprio CDN, e
    :class:`WafChallengeError` e o TJTO passam ``"AWS WAF"``.

    ``mensagem`` substitui o texto padrão, que descreve o 403: as subclasses
    cujo sintoma é outro (desafio JavaScript com HTTP 200, cookie que não
    resolve o desafio) passam a própria mensagem.
    """

    def __init__(
        self,
        tribunal: str,
        url: str,
        reference: str | None = None,
        *,
        bot_manager: str = "Akamai",
        mensagem: str | None = None,
    ) -> None:
        """Guarda o contexto do bloqueio e monta a mensagem.

        Args:
            tribunal: Sigla do tribunal ou nome do agregador.
            url: Endereço bloqueado.
            reference: Referência que o bot manager informa no corpo, quando há.
            bot_manager: Nome do bloqueador na mensagem. Default ``"Akamai"``.
            mensagem: Texto que substitui a mensagem padrão do HTTP 403.
        """
        self.tribunal = tribunal
        self.url = url
        self.reference = reference
        self.bot_manager = bot_manager
        if mensagem is None:
            mensagem = (
                f"{tribunal} bloqueou a requisição (HTTP 403) em {url}. "
                f"Provavelmente foi o bot manager ({bot_manager}) limitando "
                f"o seu IP — aguarde alguns minutos antes de tentar de novo "
                f"ou troque de IP (VPN, hotspot)."
            )
            if reference:
                mensagem += f" Reference: {reference}."
        super().__init__(mensagem)


class BloqueioAntiBotWarning(UserWarning):
    """Aviso agregado de um lote em que alguma linha saiu com ``bloqueio_anti_bot``.

    Os métodos com ``motivo_falha`` por linha registram o
    :class:`BotChallengeBlockedError` na linha e emitem um único aviso ao fim
    (:func:`juscraper.core.failures.avisar_falhas`). Quando alguma das falhas é
    um bloqueio anti-bot, o aviso sai nesta categoria, mesmo que a mensagem não
    cite essa linha entre os exemplos. Por herdar de ``UserWarning``, os filtros
    existentes continuam valendo; para tratar só o bloqueio, filtre por esta
    classe (``warnings.simplefilter("error", BloqueioAntiBotWarning)``).
    """


class WafChallengeError(BotChallengeBlockedError):
    """Levantada quando o AWS WAF desafia de novo logo depois de o cookie ser renovado.

    O desafio JavaScript do AWS WAF se resolve com o cookie ``aws-waf-token``
    (ver :mod:`juscraper.core.waf`). Se a requisição repetida com o cookie novo
    volta a receber o desafio, o WAF está recusando a sessão inteira, e nenhum
    item do batch passaria. Herda de :class:`BotChallengeBlockedError` para ser
    tratada pelos mesmos ``try/except`` por item.

    Também sai quando o cookie não pôde ser obtido (navegador ausente, cookie
    não emitido no prazo): sem ele, nenhuma requisição desafiada passaria, e
    tentar de novo a cada item relançaria o navegador.
    """

    def __init__(self, tribunal: str, url: str, motivo: str | None = None) -> None:
        """Monta a mensagem do desafio repetido ou do cookie não obtido.

        Args:
            tribunal: Sigla do tribunal.
            url: Endereço desafiado.
            motivo: Por que o cookie ``aws-waf-token`` não foi obtido; ``None``
                quando o WAF desafiou de novo logo depois da renovação.
        """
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

    O raspador não executa nem resolve o desafio: reconhece a página
    (:func:`juscraper.core.anti_bot.conferir_desafio_f5`) e levanta, sem nova
    tentativa. Herda de :class:`BotChallengeBlockedError` para ser tratada
    pelos mesmos ``try/except`` por item e pelo marker ``anti_bot``.
    """

    def __init__(self, tribunal: str, url: str, dica: str) -> None:
        """Monta a mensagem do desafio com o que fazer no tribunal.

        Args:
            tribunal: Sigla do tribunal.
            url: Endereço desafiado.
            dica: O que leva o portal do tribunal a desafiar e o que fazer.
        """
        mensagem = (
            f"O bot manager (F5) do {tribunal} serviu um desafio JavaScript em {url} no lugar da "
            f"resposta, e o juscraper não resolve o desafio. {dica}"
        )
        super().__init__(tribunal, url, bot_manager="F5", mensagem=mensagem)


class FalhaDeAutenticacaoError(Exception):
    """Base da falha de autenticação que vale para todo pedido seguinte: o token ou a sessão de login.

    Propaga em todo laço (``juscraper.core.failures.destino_da_falha``):
    nenhum item seguinte passaria sem novo token ou novo login. É a base do
    401 da credencial de quem usa (:class:`CredencialRecusadaError`) e do
    erro do SSO do PJe (``ErroSsoPdpj``), na PDPJ e no JusBR.

    ``passageira`` diz se repetir a mesma chamada pode passar sem novo
    token (``juscraper.core.failures.repetir_resolve``): só o serviço de
    autenticação fora do ar (``SsoPdpjIndisponivelError``).

    ``interrupcao`` diz o que interrompeu o lote na nota das falhas
    anteriores (``juscraper.core.failures.anotar_falhas_anteriores``), depois
    de "Antes": "do 401", "da falha do SSO".
    """

    passageira: ClassVar[bool] = False
    interrupcao: ClassVar[str] = "da falha de autenticação"


class CredencialRecusadaError(requests.HTTPError, FalhaDeAutenticacaoError):
    """HTTP 401 da credencial de quem usa a biblioteca: a chave do DataJud, o token da PDPJ e do JusBR.

    Só os raspadores que recebem a credencial de quem usa a levantam
    (``HTTPScraper.credencial_de_quem_usa``), no lugar do ``requests.HTTPError``
    do 401, com a mesma resposta; ``except requests.HTTPError`` continua
    pegando. Propaga em todo laço, como toda
    :class:`FalhaDeAutenticacaoError`: o token recusado vale para todo pedido
    seguinte. O 401 dos demais raspadores é a sessão que o portal abre (o
    captcha do TJMG): vira a linha do item (``http_401``) ou a coleta
    parcial, porque a chamada repetida abre outra.
    """

    interrupcao = "do 401"


class PrazoTotalEsgotadoError(requests.Timeout):
    """O pedido HTTP passou do prazo total de relógio, embora cada leitura chegasse dentro do ``timeout``.

    O ``timeout`` do ``requests`` limita cada leitura do socket: o servidor que
    manda a resposta a conta-gotas, abaixo dele, prende o pedido o quanto
    quiser. A sessão do raspador (``juscraper.core.http.SessaoComPrazo``) dá ao
    pedido inteiro, com o corpo e os redirecionamentos, a conexão mais quatro
    leituras do ``timeout`` (``prazo_total``) e levanta este erro ao fim dele.
    É ``requests.Timeout``: ``retry_on_timeout``, o motivo de falha
    ``timeout`` e ``except requests.Timeout`` o tratam como qualquer timeout.
    """


class PastaRecusadaError(ValueError):
    """A pasta de ``retomada=`` não serve para esta busca; repetir a chamada não resolve.

    Subclasse de ``ValueError``: outra busca, arquivos alheios, manifesto
    corrompido, outra execução na pasta ou o caminho da coleta que mudou.
    Nunca vira ``ColetaParcialError`` (``Retomada.coleta_parcial``),
    cuja mensagem manda repetir a mesma chamada.
    """


class ColetaParcialError(_RecriaSemInit, RuntimeError):
    """Levantada quando parte de uma coleta falha e o resultado ficaria incompleto.

    O auto-chunk do eSAJ divide a busca em janelas de data. Devolver só as
    janelas que passaram faria o resultado parcial se passar por completo (no
    TJAC, 1 acórdão em vez de 46, com um ``UserWarning`` que notebook não
    mostra). Por isso a falha sobe, e o trabalho já feito vem no próprio erro:

    * ``resultado``: DataFrame das janelas que passaram, deduplicado;
    * ``falhas``: lista de ``(inicio, fim, excecao)`` das janelas que falharam.

    O ``listar_processos`` do DataJud usa o mesmo erro quando a paginação de
    um alias para no meio: os demais aliases ainda são consultados,
    ``resultado`` traz tudo o que veio de todos eles, e cada item de
    ``falhas`` vem como ``(None, None, excecao)``; o alias e a página estão
    na mensagem.

    O ``cjsg`` e o ``cjpg`` do eSAJ também o levantam quando parte das páginas
    baixadas não pode ser lida: ``resultado`` traz o DataFrame das páginas lidas, e cada item de
    ``falhas`` vem como ``(None, None, excecao)``, com o arquivo na mensagem.

    O ``cjsg``/``cjpg`` paginado dos demais tribunais (o laço comum de
    :func:`~juscraper.utils.pagination.baixar_paginas_pedidas`), o
    ``listar_comunicacoes`` do ComunicaCNJ e a ``pesquisa`` do PDPJ o levantam
    quando uma página falha depois das tentativas, com outra pedida já
    baixada (no TJTO, também pelo bloqueio do AWS WAF; no TJRS, também pelo
    erro do Solr no lugar dos resultados): a busca para ali, ``resultado``
    traz as páginas anteriores, já lidas, e ``falhas``
    tem um item ``(None, None, excecao)``; as páginas que faltam estão na
    mensagem.

    A busca de ``auto_chunk`` dos portais sem índice de listas (TJBA, TJMT,
    TJPA, TJPB, TJRO, ComunicaCNJ e Falcão), pela
    :func:`~juscraper.utils.divisao_por_data.baixar_dividindo_por_data`, segue
    a mesma regra, com a busca dividida por data ou não: dividida, a mensagem
    diz o intervalo de datas que falta e ``falhas`` traz a janela que falhou;
    não dividida, a mensagem diz as páginas que faltam, como no laço comum.

    Em todos esses casos, ``resultado`` é um ``DataFrame``: o parse do que
    foi baixado, também quando o erro sobe de um ``*_download``, que no
    retorno completo devolve as páginas brutas. Quem levanta o erro lê antes
    as páginas (no laço comum, pelo ``ler_parcial``). O filtro que o
    ``cjsg`` aplica depois do parse, como o de ``data_julgamento`` do TJPB,
    só vale no parcial do ``cjsg``.

    Com ``retomada=``, ``resultado`` traz as tabelas da pasta, lidas no
    primeiro acesso, e não quando a coleta para: numa pasta de dezenas de
    milhares de páginas, o erro sobe sem esperar a leitura. A falha dessa
    leitura sobe no acesso, com uma nota; o pickle e o ``copy`` do erro leem
    a pasta antes.

    O ``__cause__`` é a exceção de uma entrada de ``falhas``: a da primeira
    falha. Quando o erro de uma etapa vira o de outra (o meio de tramitação
    do TJPE, o alias do DataJud, a pasta do Falcão), o novo leva as falhas do
    de dentro em ``falhas``, e o ``__cause__`` dele é o de dentro, cujo
    ``__cause__`` continua a falha original: o traceback mostra as duas
    etapas. :func:`causa_original` percorre a cadeia até a falha original.
    Na mensagem, o TJPE e o DataJud repetem o texto e as notas do de dentro,
    e o Falcão cita só a falha original, com as notas dela.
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
            resultado: DataFrame do que foi coletado antes da falha, ou a
                função sem argumentos que o lê, chamada no primeiro acesso a
                ``resultado``.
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
        """Troca ``resultado`` por ``ajuste(resultado)``; com a leitura ainda por fazer, o ajuste vem depois dela.

        É o ``erro.resultado = ajuste(erro.resultado)`` de quem relança o
        erro (a normalização da saída, um filtro do ``cjsg``), sem ler a pasta
        de ``retomada`` antes do acesso.
        """
        if "resultado" in self.__dict__:
            self.resultado = ajuste(self.resultado)
            return
        ler = self._ler_resultado
        self._ler_resultado = lambda: ajuste(ler())

    def _atributos_para_pickle(self) -> dict[str, object]:
        """Lê o ``resultado`` antes: a função que o lê não vai no pickle.

        Se a leitura falha, o erro vai assim mesmo, e o ``resultado`` da cópia
        levanta essa falha: a falha da página não se perde no pickle.
        """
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

    Quando o ``ColetaParcialError`` de uma etapa vira o de outra (o meio de
    tramitação do TJPE, o alias do DataJud, a pasta do Falcão), o
    ``__cause__`` do de fora é o de dentro, e o do de dentro, a falha
    original: ``causa_original(erro)`` chega a ela, quantas etapas houver.
    O ``ColetaParcialError`` sem ``__cause__`` segue para a exceção da
    primeira entrada de ``falhas``; sem nenhuma, volta ele mesmo. Outra
    exceção volta como veio. ``isinstance(causa_original(erro),
    requests.HTTPError)`` diz se a coleta parou numa falha HTTP, em qualquer
    das etapas.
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

    Levantada por ``HTTPScraper._request_with_retry`` quando chamado com
    ``expect_json=True`` e o backend devolve corpo vazio/não-JSON num status de
    sucesso de forma persistente (ex.: o backend Solr do TJES devolve
    esporadicamente HTTP 200 com corpo vazio — ver #275), e por
    :func:`juscraper.core.parse_utils.exigir_json`, que lê o corpo sem nova
    tentativa. Também cobre o JSON válido na forma que o endpoint não usa
    (lista no lugar de objeto, objeto sem a chave esperada): então
    ``forma_errada`` vale ``True`` e a mensagem diz que o corpo é JSON, mas
    fora da forma esperada, para quem lê procurar a mudança de contrato da API
    e não um corpo quebrado. Substitui o ``json.JSONDecodeError`` opaco por um
    erro com contexto da requisição. :meth:`da_resposta` monta o primeiro caso e
    :meth:`fora_da_forma`, o segundo.

    Herda de ``ValueError``, como o ``requests.JSONDecodeError`` que esses
    caminhos levantavam antes dela, para que o ``except ValueError`` de quem já
    o capturava continue valendo.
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
            forma_errada: ``True`` quando o corpo é JSON, mas fora da forma
                que o endpoint usa; muda o começo da mensagem.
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

        Fora do núcleo, o corpo se lê com ``exigir_json``, que já levanta este
        erro; o raspador usa :meth:`fora_da_forma`.

        Args:
            response: A resposta cujo corpo não é JSON.
            url: Endereço que vai na mensagem. ``None`` usa ``response.url``;
                quem montou a URL da requisição pode passá-la, para a mensagem
                trazer o endereço pedido mesmo depois de um redirecionamento.
            attempts: Quantas vezes o corpo foi lido. ``1`` quando não há nova
                tentativa.
        """
        return cls._da_resposta(response, url, attempts, forma_errada=False)

    @classmethod
    def fora_da_forma(cls, response: requests.Response, *, url: str | None = None) -> InvalidJSONResponseError:
        """O erro do corpo JSON que não tem a forma do endpoint, com o mesmo contexto de :meth:`da_resposta`.

        Para a forma interna conferida depois de ``exigir_json`` (objeto sem a
        chave esperada, item que não é objeto); o tipo do topo, ``exigir_json``
        confere com ``forma``. A mensagem diz que o corpo é JSON, e
        ``forma_errada`` vale ``True``.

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
