"""Scraper for the Court of Justice of Minas Gerais (TJMG)."""
from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any, ClassVar, Literal, NoReturn

import numpy as np
import pandas as pd
import requests
from pydantic import ValidationError

from juscraper.core.http import HTTPScraper, RequestPolicy
from juscraper.utils.cnj import clean_cnj
from juscraper.utils.pagination import PastaDeRetomada, baixar_com_retomada, tabela_da_retomada
from juscraper.utils.pagination.retomada import Retomada
from juscraper.utils.params import apply_input_pipeline_search, raise_on_extra_kwargs

from .cposg_download import PERFIL_CPOSG, avisar_falhas_do_lote, baixar_numeros, falhas_da_tabela
from .cposg_download import cposg_download as _cposg_download
from .cposg_parse import cposg_parse as _cposg_parse
from .download import PERFIL_CJSG
from .download import cjsg_download as _cjsg_download
from .parse import cjsg_parse as _cjsg_parse
from .schemas import InputCJSGTJMG, InputCPOSGTJMG


class TJMGScraper(HTTPScraper):
    """Raspador do Tribunal de Justiça de Minas Gerais.

    A busca de jurisprudência do TJMG pede um captcha de imagem com 5 dígitos,
    que o raspador resolve com o
    `txtcaptcha <https://github.com/jtrecenti/txtcaptcha>`_. O portal marca o
    captcha como validado uma vez por sessão, então a paginação reaproveita a
    mesma sessão HTTP depois da primeira resolução. A consulta de 2a instância
    (``cposg``) pede o mesmo captcha em parte do dia. Quando a validação expira
    (HTTP 401), o raspador resolve o captcha de novo e repete o pedido.

    Os dois portais derrubam conexões e travam respostas de forma
    intermitente (#440). Os perfis HTTP ``"cjsg"`` e ``"cposg"`` repetem a
    requisição em timeout, conexão derrubada (``ConnectionResetError``,
    ``ChunkedEncodingError``) e status 403, 429, 500, 502, 503 e 504, e são
    ajustáveis com
    ``politica=`` no construtor.
    """

    BASE_URL = "https://www5.tjmg.jus.br/jurisprudencia"
    USER_AGENT = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/135.0.0.0 Safari/537.36"
    )

    #: Prazo de conexao curto para o portal fora do ar falhar logo; leitura
    #: longa porque a busca do cjsg chega a demorar mais de um minuto.
    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        PERFIL_CJSG: RequestPolicy(
            timeout=(10, 120),
            retry_on_timeout=True,
            retry_on_connection_error=True,
        ),
        PERFIL_CPOSG: RequestPolicy(
            timeout=(10, 30),
            retry_on_timeout=True,
            retry_on_connection_error=True,
        ),
    }

    def __init__(
        self,
        sleep_time: float = 1.0,
        *,
        politica: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> None:
        """Cria o raspador.

        Args:
            sleep_time: Pausa, em segundos, entre paginas do ``cjsg`` e entre
                requisicoes do ``cposg`` (resultado e partes de cada recurso).
            politica: Ajustes por campo dos perfis HTTP ``"cjsg"`` e
                ``"cposg"`` (ver :class:`~juscraper.core.http.RequestPolicy`),
                por exemplo ``{"cjsg": {"timeout": 180, "max_retries": 5}}``.
        """
        super().__init__("TJMG", sleep_time=sleep_time, politica=politica)

    def _configure_session(self, session: requests.Session) -> None:
        """TJMG's portal applies User-Agent gating — keep the Chrome UA."""
        session.headers.update({"User-Agent": self.USER_AGENT})

    def cjsg_download(  # noqa: PLR0913 - filtros da API pública
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        pesquisar_por: Literal["ementa", "acordao"] = "ementa",
        order_by: Literal[0, 1, 2, "0", "1", "2"] = 2,
        tamanho_pagina: Literal[10, 20, 50] = 10,
        data_julgamento_inicio: str | date | None = None,
        data_julgamento_fim: str | date | None = None,
        data_publicacao_inicio: str | date | None = None,
        data_publicacao_fim: str | date | None = None,
        *,
        auto_chunk: bool = True,
        **kwargs: Any,
    ) -> list | str:
        """Executa a busca de acórdãos no TJMG e devolve o HTML bruto de cada página.

        Aceita os mesmos parâmetros de :meth:`cjsg`; veja lá a
        lista completa. Falhas: ver Raises de :meth:`cjsg` (``.resultado`` sai como
        DataFrame).

        Returns:
            HTML bruto de cada página baixada; com ``retomada``, a pasta, que
                :meth:`cjsg_parse` lê.
        """
        inp = apply_input_pipeline_search(
            InputCJSGTJMG,
            "TJMGScraper.cjsg_download()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=kwargs,
            conferir_pesquisa=True,
            data_julgamento_inicio=data_julgamento_inicio,
            data_julgamento_fim=data_julgamento_fim,
            data_publicacao_inicio=data_publicacao_inicio,
            data_publicacao_fim=data_publicacao_fim,
            pesquisar_por=pesquisar_por,
            order_by=order_by,
            tamanho_pagina=tamanho_pagina,
            auto_chunk=auto_chunk,
        )

        return baixar_com_retomada(
            inp,
            tribunal="TJMG",
            metodo="cjsg",
            baixar=lambda retomada: _cjsg_download(
                inp,
                sleep_time=self.sleep_time,
                request_fn=self._request_with_retry,
                session=self.session,
                retomada=retomada,
            ),
        )

    def cjsg_parse(self, raw_pages: list | PastaDeRetomada) -> pd.DataFrame:
        """Lê as páginas HTML baixadas por :meth:`cjsg_download`.

        A página "muitos resultados" levanta ``ValueError``, como no
        :meth:`cjsg` com ``paginas`` explícito; a página com erro de busca ou com a busca categorizada
        levanta :class:`~juscraper.courts.tjmg.parse.TJMGBuscaSemListaError`.

        Args:
            raw_pages: Páginas devolvidas por :meth:`cjsg_download`, ou a
                pasta de ``retomada``, cujas tabelas são juntadas.

        Returns:
            Uma linha por acórdão, o mesmo DataFrame de :meth:`cjsg`.
        """
        return tabela_da_retomada(raw_pages, _cjsg_parse, tribunal="TJMG", metodo="cjsg")

    def cjsg(  # noqa: PLR0913 - filtros da API pública
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        pesquisar_por: Literal["ementa", "acordao"] = "ementa",
        order_by: Literal[0, 1, 2, "0", "1", "2"] = 2,
        tamanho_pagina: Literal[10, 20, 50] = 10,
        *,
        auto_chunk: bool = True,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca jurisprudência no TJMG (acórdãos com captcha numérico).

        Args:
            pesquisa: Termo de busca livre.
            paginas: Páginas 1-based; ``None`` baixa
                todas. Default ``None``. O portal não lista a busca comum com
                mais de 5.000 resultados: responde "muitos resultados (N)", só
                com a contagem. Com ``None``, essa busca é dividida por data de
                julgamento (ver ``auto_chunk``); com ``paginas`` explícito, ela
                levanta ``ValueError``. Quando há acórdãos de repetitivos no
                resultado, o portal responde com a busca categorizada, uma
                lista por categoria (repetitivos e demais acórdãos), sem esse
                limite; o ``cjsg`` segue cada lista, e ``paginas`` vale para
                cada uma delas.
            pesquisar_por: Campo onde buscar.
                ``"acordao"`` busca no inteiro teor. Default ``"ementa"``.
            order_by: Ordenação: ``2`` data julgamento,
                ``1`` data publicação, ``0`` precisão. Default ``2``.
            tamanho_pagina: Resultados por página (10, 20 ou 50).
            auto_chunk: Default ``True``. Com ``paginas=None``, a busca que
                o portal recusa ("muitos resultados") é dividida em janelas de
                data de julgamento que cabem nos 5.000 resultados, da mais
                recente para a mais antiga, e todas são baixadas: a ordem de
                ``order_by`` vale dentro de cada janela, e a janela com
                acórdãos de repetitivos segue a busca categorizada. A
                primeira divisão emite ``UserWarning`` com o total e o número
                aproximado de requisições (cada uma leva de alguns segundos a
                mais de um minuto). A busca sem data é dividida de 01/01/1990
                até hoje. O dia que sozinho passa de 5.000 resultados não é
                baixado, com ``UserWarning``. Com ``False``, a busca recusada
                levanta ``ValueError``. Sem efeito com ``paginas`` explícito
                ou na busca que o portal lista.
            **kwargs: Filtros aceitos pelo schema :class:`InputCJSGTJMG`.
                Listados abaixo (todos opcionais; ``None`` = sem filtro):

                * ``data_julgamento_inicio`` / ``data_julgamento_fim``
                  (str | date | None): ``DD/MM/AAAA``, ``DD-MM-AAAA``,
                  ``AAAA-MM-DD``, ``AAAA/MM/DD``, ``date`` ou ``datetime``.
                  Backend: ``dataJulgamentoInicial`` /
                  ``dataJulgamentoFinal``.
                * ``data_publicacao_inicio`` / ``data_publicacao_fim``
                  (str | date | None): nos mesmos formatos. Backend:
                  ``dataPublicacaoInicial`` /
                  ``dataPublicacaoFinal``.
                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada página lida vai para ela, e repetir a
                  chamada com os mesmos parâmetros e a mesma pasta baixa só as
                  páginas que faltam: na busca categorizada, a lista completa
                  não é pedida de novo, e na dividida por data, nem a janela
                  completa. Cada retomada abre a sessão do captcha e pede a
                  página 1 da busca. Detalhes em
                  ``docs/api-conventions.qmd``, "Resumable collection".

        Raises:
            TypeError: Quando um kwarg desconhecido é passado.
            ValidationError: Quando um filtro tem formato inválido, ou
                ``pesquisa`` está vazia: o formulário exige as palavras, e as
                datas não bastam.
            BuscaRecusadaError: Quando o formulário volta com a recusa do
                portal ("Informe o(a) ..."); a mensagem do portal vai no erro.
            ValueError: A busca comum teve resultados demais ("muitos
                resultados") com ``paginas`` explícito ou
                ``auto_chunk=False``; passe ``paginas=None`` ou restrinja as
                datas ou os termos.
            ColetaParcialError: Uma página falhou depois das tentativas do
                perfil ``"cjsg"``, com outra já baixada antes dela. A busca
                para nessa página; ``.resultado`` traz as anteriores, e a
                mensagem lista as que faltam (e, na busca categorizada, a
                lista da página e as seguintes). Na busca dividida por data, a
                falha depois da divisão também levanta, e a mensagem diz o
                intervalo de datas que falta. Sem página baixada antes, sobe
                a exceção original (``requests.ConnectionError``, por exemplo).
            TJMGBuscaSemListaError: O portal respondeu a página 1 com o erro
                do banco (``ORA-20000 ... DRG-10599``), visto sem filtro de
                data e em faixas longas.
            CaptchaEsgotadoError: O portal recusou o captcha em todas as
                tentativas.
            TxtcaptchaAusenteError: O pacote opcional ``txtcaptcha`` não está
                instalado.
            PaginaInesperadaError: O formulário que abre a sessão do captcha
                não veio; a página 1 não é a lista de acórdãos nem o aviso de
                nenhum resultado, ou traz acórdãos sem o total; ou uma página
                seguinte não é a lista, vem sem acórdãos dentro do total ou
                repete outra. Com outra página já baixada, vem dentro do
                ``ColetaParcialError``, como a falha HTTP.

        Returns:
            DataFrame com os acórdãos.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjmg = jus.scraper("tjmg")
            >>> df = tjmg.cjsg("dano moral", paginas=1,
            ...                data_julgamento_inicio="2024-01-01")

        See Also:
            :class:`InputCJSGTJMG` — schema pydantic e a fonte da verdade dos
            filtros aceitos.
        """
        return self.cjsg_parse(self.cjsg_download(
            pesquisa=pesquisa,
            paginas=paginas,
            pesquisar_por=pesquisar_por,
            order_by=order_by,
            tamanho_pagina=tamanho_pagina,
            auto_chunk=auto_chunk,
            **kwargs,
        ))

    def cpopg(self, id_cnj: str | list[str]) -> NoReturn:
        """Consulta processual de primeiro grau: não implementada para o TJMG.

        Raises:
            NotImplementedError: Sempre; o endpoint ainda não existe neste raspador.
        """
        raise NotImplementedError("TJMG does not implement cpopg.")

    def _download_cposg(self, id_cnj: str | list[str], kwargs: dict[str, Any], metodo: str) -> list[dict] | str:
        """Corpo comum de :meth:`cposg_download` e :meth:`cposg`; com ``retomada``, devolve a pasta.

        O aviso de falhas abre com ``TJMGScraper.<metodo>`` e sai por
        :func:`juscraper.core.avisos.avisar`, que o atribui ao codigo de quem
        chamou o metodo publico, qualquer que seja o caminho ate ele. Com
        ``retomada``, sai das linhas da pasta, depois que ela fecha.
        """
        try:
            inp = InputCPOSGTJMG(id_cnj=id_cnj, **kwargs)
        except ValidationError as exc:
            raise_on_extra_kwargs(exc, "TJMGScraper.cposg")
            raise
        raw = inp.id_cnj if isinstance(inp.id_cnj, list) else [inp.id_cnj]
        numeros = [clean_cnj(c) for c in raw]
        if inp.retomada is None:
            return _cposg_download(
                numeros,
                request_fn=self._request_with_retry,
                sleep_time=self.sleep_time,
                metodo=f"TJMGScraper.{metodo}",
            )
        sem_consulta = 0

        def baixar(retomada: Retomada | None) -> None:
            nonlocal sem_consulta
            _itens, sem_consulta = baixar_numeros(
                numeros,
                self._request_with_retry,
                sleep_time=self.sleep_time,
                retomada=retomada,
                tabela_do_item=lambda item: _cposg_parse([item]),
            )

        pasta = str(baixar_com_retomada(inp, tribunal="TJMG", metodo="cposg", unidade="item", baixar=baixar))
        avisar_falhas_do_lote(falhas_da_tabela(self.cposg_parse(pasta)), sem_consulta, f"TJMGScraper.{metodo}")
        return pasta

    def cposg_download(self, id_cnj: str | list[str], **kwargs: Any) -> list[dict] | str:
        """Baixa o HTML de resultado e de partes/advogados de cada processo.

        Veja :meth:`cposg` para os formatos de número aceitos e o
        ``UserWarning`` emitido quando alguma consulta falha; aqui a falha
        aparece como ``None`` no HTML correspondente, com o motivo ao lado
        (``motivo_falha`` e ``motivo_falha_partes`` de cada item).

        Args:
            id_cnj: CNJ ou número TJMG, ou lista deles, como em :meth:`cposg`.
            **kwargs: Só ``retomada``, como em :meth:`cposg`; nome
                desconhecido levanta ``TypeError``.

        Returns:
            Lista alinhada com ``id_cnj``, com um dicionário por processo,
                que :meth:`cposg_parse` lê: ``id_cnj``; ``resultado``, o HTML
                da página de resultado ou ``None``; ``partes``, ``{número
                TJMG: HTML ou None}`` de cada recurso com link de partes;
                ``motivo_falha``, o motivo da página de resultado, também
                ``nao_encontrado`` e ``resposta_inesperada`` com HTML
                (``None`` quando ela traz recursos); e
                ``motivo_falha_partes``, ``{número TJMG: motivo ou None}``,
                com as chaves de ``partes``. Com ``retomada``, a pasta, com as
                linhas de :meth:`cposg` de cada número, que :meth:`cposg_parse` lê.
        """
        return self._download_cposg(id_cnj, kwargs, "cposg_download")

    def cposg_parse(self, raw: list[dict] | PastaDeRetomada) -> pd.DataFrame:
        """Converte a saída de :meth:`cposg_download` em DataFrame.

        Args:
            raw: Lista devolvida por :meth:`cposg_download`, ou a pasta de
                ``retomada``.

        Returns:
            Uma linha por recurso, com as colunas descritas em :meth:`cposg`.
                O parse não avisa: o aviso das falhas sai no download. Com a
                página de resultado, o motivo sai dela; sem a página, do
                ``motivo_falha`` do item (``None`` no item gravado antes dessa
                chave existir).
        """
        return tabela_da_retomada(raw, _cposg_parse, tribunal="TJMG", metodo="cposg")

    def cposg(self, id_cnj: str | list[str], **kwargs: Any) -> pd.DataFrame:
        """Consulta processos de 2o grau do TJMG, com partes e advogados.

        Usa a consulta processual pública de 2a instância
        (``www4.tjmg.jus.br/juridico/sf``). Em parte do dia, o portal pede o
        captcha numérico do TJMG e responde HTTP 401 até a sessão validá-lo; o
        raspador o resolve com o ``txtcaptcha`` (extra ``[captcha]``), como no
        :meth:`cjsg`, e repete a página. Um CNJ pode ter vários recursos
        (apelação, embargos, agravo...); cada recurso vira uma linha.

        Args:
            id_cnj: CNJ (20 dígitos) ou número TJMG
                (17 dígitos, ex.: ``"1.0000.26.408376-7/001"`` — a coluna
                ``processo_interno`` do :meth:`cjsg`). Máscara opcional.
                Com CNJ, vem todos os recursos vinculados; com número TJMG,
                só aquele recurso.
            **kwargs: Só o argumento abaixo; nome desconhecido levanta
                ``TypeError``.

                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada número vai para ela assim que consultado,
                  e repetir a chamada com os mesmos números e a mesma pasta
                  consulta só os que faltam ou que falharam por motivo
                  passageiro (``nao_encontrado`` fica); a tabela devolvida é
                  a da pasta. Detalhes em ``docs/api-conventions.qmd``,
                  "Resumable collection".

        Raises:
            TypeError: Quando um kwarg desconhecido é passado.
            ValidationError: Quando um número não tem 17 nem 20 dígitos.
            TxtcaptchaAusenteError: Quando o portal pede o captcha e o pacote
                opcional ``txtcaptcha`` não está instalado.

        Returns:
            Uma linha por recurso, com ``id_cnj``, ``processo``,
                ``processo_interno``, ``segredo_justica``, ``situacao``,
                ``secretaria``, ``classe``, ``assunto``, ``orgao_julgador``,
                ``data_cadastramento``, ``data_distribuicao``, ``partes`` e
                ``motivo_falha``. ``partes`` é uma lista de dicts ``{"tipo",
                "nome", "baixa", "advogados"}``, com ``advogados`` = lista de
                ``{"oab", "nome"}`` (``oab`` como publicada, ou ``None``
                quando ausente). O número sem recurso gera uma linha só com
                ``id_cnj`` e ``motivo_falha``, no vocabulário de
                :data:`juscraper.core.failures.MOTIVOS_FALHA`:
                ``nao_encontrado`` quando o portal responde "Nenhum processo
                encontrado"; ``resposta_inesperada`` para uma página de
                resultado fora do formato conhecido; ``http_<status>``,
                ``retry_esgotado_<status>``, ``timeout`` ou ``conexao`` quando
                a requisição falha; ``captcha_esgotado`` quando o portal recusa
                o captcha em todas as tentativas ou quando o lote parou pelo
                captcha. No recurso, ``motivo_falha`` é ``None``, salvo quando
                a página de partes falhou: então ``partes`` fica ``None`` e
                ``motivo_falha`` traz o motivo dela. ``partes=None`` com
                ``motivo_falha=None`` é recurso em segredo de justiça
                (``segredo_justica=True``).

        Avisos:
            ``UserWarning``: Quando alguma consulta falha: timeout, erro de
            conexão ou status retryable (403, 429, 5xx) que persistem
            após as retentativas, captcha recusado em todas as tentativas,
            ou outro erro HTTP, que não é repetido.
            Também quando o portal diz não ter o número
            (``nao_encontrado``) ou responde uma página de resultado fora do
            formato conhecido. A mensagem dá a contagem e os três primeiros
            números, com o motivo; a lista completa está em
            ``motivo_falha``. Falha na página de resultado gera a linha só
            com ``id_cnj`` e o motivo; falha na de partes deixa
            ``partes=None`` no recurso, com o motivo. Com o captcha falhando
            em 3 páginas seguidas (recusado em todas as tentativas, ou HTTP
            401 mesmo depois de aceito), o lote para: as páginas seguintes
            saem ``captcha_esgotado``, sem requisição, e o aviso diz que o
            lote parou e quantas páginas ficaram sem consulta. A falha de
            transporte da imagem do captcha ou da validação conta como
            falha de transporte, e não para o lote.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjmg = jus.scraper("tjmg")
            >>> df = tjmg.cposg("5000344-57.2025.8.13.0461")
            >>> advs = df.explode("partes").dropna(subset=["partes"])

        See Also:
            :class:`InputCPOSGTJMG` / :class:`OutputCPOSGTJMG`.
        """
        return self.cposg_parse(self._download_cposg(id_cnj, kwargs, "cposg"))
