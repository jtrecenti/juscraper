"""Client publico do agregador Falcao (Jurisprudencia Nacional da JT).

Wrapper sobre a busca publica do sistema "Jurisprudencia Nacional" da Justica
do Trabalho (``https://jurisprudencia.jt.jus.br``, backend interno ``falcao``,
mantido pelo CSJT). O endpoint ``/no-auth/pesquisa`` cobre TST e os 24 TRTs
sobre cinco colecoes de documentos (:data:`.schemas.COLECOES`).

O metodo :meth:`FalcaoScraper.listar_decisoes` aceita um termo de busca obrigatorio
(``pesquisa``), a colecao alvo e filtros opcionais, pagina o resultado e
devolve um ``pandas.DataFrame``. O par :meth:`listar_decisoes_download` /
:meth:`listar_decisoes_parse` separa a coleta (JSON bruto em disco) do parsing.
"""
from __future__ import annotations

import json
import logging
import math
import shutil
import tempfile
from collections.abc import Callable, Iterable, Mapping
from functools import partial
from pathlib import Path
from typing import Any, ClassVar, cast

import numpy as np
import pandas as pd
import requests
from pydantic import ValidationError
from tqdm.auto import tqdm

from ...core.avisos import avisar
from ...core.base import mensagem_de_kwargs_inesperados
from ...core.exceptions import ColetaParcialError, PaginaInesperadaError
from ...core.http import HTTPScraper, RequestPolicy
from ...core.intervalo import IntervaloEntrePedidos
from ...core.parse_utils import corpo_json, tabela

# Pelo módulo, e não pelo nome: os testes trocam ``divisao_por_data.hoje``, a data de hoje da divisão.
from ...utils import busca_com_teto, divisao_por_data
from ...utils.deprecacao import resolver_checkpoint_deprecado
from ...utils.divisao_por_data import (
    BuscaComTeto,
    RespostaInesperadaDaDivisaoError,
    baixar_dividindo_por_data,
    leitores_json,
)
from ...utils.pagination import (
    ConferenciaDePaginas,
    PaginaEsperada,
    Paginas,
    exigir_pagina,
    exigir_pagina_cheia,
    paginas_no_intervalo,
    paginas_unicas,
    recusar_alem_do_teto,
)
from ...utils.params import converter_intervalo_usuario, ler_data_usuario, normalize_paginas, raise_on_extra_kwargs
from . import _checkpoint
from .download import (
    DATA_INICIO_PISO,
    DATA_INICIO_PISO_DATE,
    DEFAULT_HEADERS,
    FALHA_PASSAGEIRA,
    NOTA_DO_BLOQUEIO,
    SEARCH_URL,
    FalhaPassageiraDoBackendError,
    build_pesquisa_params,
    gerar_session_id,
    identidade_da_busca,
    verificar_resposta,
)
from .parse import COLUNAS_GARANTIDAS, RESPOSTA, data_juntada, parse_documentos
from .schemas import COLECOES, InputListarDecisoesFalcao

logger = logging.getLogger(__name__)


# Onde a contagem do backend (``quantidadeTotal``, do Elasticsearch) para: no teto, ela não distingue
# "exatamente 10000" de "10000 ou mais"; abaixo dele, é o total real.
_TETO_DA_CONTAGEM = 10000

# Documentos que o backend entrega de uma busca ao usuário não autenticado. Desde 05/12/2026, a página que
# começa depois do 200º recebe HTTP 403 JSON (``tests/falcao/samples/pesquisa/erro_403_alem_de_200_documentos.json``):
# com 10 por página, a 21ª; com 5, a 41ª. Ver CONTRIBUTING > Divisão por data e checkpoint do Falcão.
_ALCANCE = 200

# A coleção sem data de juntada: não se divide por data, e nela também ``menos_recente`` variou entre
# chamadas (medido em 05/12/2026; ver CONTRIBUTING > Divisão por data e checkpoint do Falcão).
_SEM_DATA_DE_JUNTADA = "precedentes"

# Ordem enviada quando ``ordenacao`` não é informada na coleta integral ou com checkpoint.
_ORDEM_DE_COLETA = "menos_recente"

# Pedidos de uma página contra o 400 passageiro (``FALHA_PASSAGEIRA``). Em 05/12/2026 ele veio em 15 de
# 32 pedidos: com 20 tentativas, a chance de uma página falhar em todas é da ordem de 1 em 3 milhões, e a
# coleta de 1000 páginas passa. O orçamento é próprio, e não o ``max_retries`` do perfil ``listagem``:
# subir este para 20 faria cada 5xx esperar o backoff exponencial 19 vezes.
_TENTATIVAS_NA_FALHA_PASSAGEIRA = 20

# Espera mínima, em segundos, antes da repetição ``n`` (1-based): ``min(n, teto)``, ou ``sleep_time`` se maior.
# Não depende de ``sleep_time``, que pode ser zero: 20 pedidos seguidos gastariam a cota de um backend que
# bloqueia o IP por horas. Só com o 400 passageiro, uma página espera no pior caso 1 + 2 + 3 + 4 + 5 * 15 = 85 s
# antes de levantar; cada pedido ainda passa pelo perfil ``listagem``, que repete à parte o 5xx e o 429 curto.
_ESPERA_MAXIMA_NA_FALHA_PASSAGEIRA = 5

_PESQUISA = PaginaEsperada(
    "Falcao",
    "pesquisa",
    RESPOSTA.tem_lista,
    descricao="uma página da busca (JSON com 'documentos')",
    motivo="o backend devolveu outro objeto, como um envelope de erro, ou um corpo que não é JSON",
)


class FalcaoScraper(HTTPScraper):
    """Raspador da Jurisprudência Nacional da Justiça do Trabalho (CSJT)."""

    INPUT_LISTAR_DECISOES = InputListarDecisoesFalcao
    COLECOES = COLECOES

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "listagem": RequestPolicy(timeout=30.0, expect_json=True),
    }

    def __init__(
        self,
        verbose: int = 1,
        download_path: str | None = None,
        sleep_time: float = 1.0,
        *,
        politica: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> None:
        """Cria o raspador, com um ``sessionId`` próprio para todas as páginas.

        Args:
            verbose: Nível de log; ``0`` silencia as mensagens informativas.
            download_path: Pasta dos arquivos baixados; com ``None``, uma pasta
                temporária é criada no primeiro uso.
            sleep_time: Pausa, em segundos, entre as requisições da busca. Default 1.
            politica: Ajustes por campo dos perfis HTTP do raspador (ver
                :class:`~juscraper.core.http.RequestPolicy`), por exemplo
                ``{"listagem": {"timeout": 60, "max_retries": 5}}``.
        """
        super().__init__(
            "Falcao",
            verbose=verbose,
            download_path=download_path,
            sleep_time=sleep_time,
            politica=politica,
        )
        # Um sessionId por instancia, reusado em todas as paginas — espelha o
        # cookie de 30 dias do frontend oficial.
        self.session_id = gerar_session_id()
        # Toda requisição da busca passa por ele (``_buscar_pagina``): a página lida do disco não espera.
        self._intervalo = IntervaloEntrePedidos()
        logger.info("FalcaoScraper initialized (sessionId=%s).", self.session_id)

    def _configure_session(self, session: requests.Session) -> None:
        # O WAF do site checa Origin/Referer; o backend exige Accept JSON.
        session.headers.update(DEFAULT_HEADERS)

    # ------------------------------------------------------------------ #
    # Busca de jurisprudência: listar_decisoes
    # ------------------------------------------------------------------ #
    def listar_decisoes(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Consulta a Jurisprudência Nacional da Justiça do Trabalho.

        Baixa as páginas para um diretório próprio no temporário do sistema
        (``tempfile.gettempdir()``), sem usar ``download_path``, e o remove
        após devolver o resultado parseado.
        Se a coleta ou o parsing falhar, preserva as páginas recebidas nesse
        diretório e informa o caminho em uma nota da exceção. Recupere
        esse resultado parcial com :meth:`listar_decisoes_parse`. Para guardar
        também coletas completas, use :meth:`listar_decisoes_download`.

        Com ``retomada``, as páginas vão para essa pasta, que não é
        removida, e repetir a chamada com a mesma pasta continua uma coleta
        interrompida (pela cota diária do backend, por exemplo) requisitando
        só as páginas que faltam. O DataFrame traz todas as páginas
        presentes na pasta.

        A ordem de relevância do backend (``mais_relevante``) varia entre
        chamadas da mesma busca (medido em 16/11/2026: três versões da mesma
        página em três minutos), e páginas requisitadas em momentos
        diferentes podem repetir ou omitir documentos. Por isso, sem
        ``ordenacao``, a coleta de todas as páginas (``paginas=None``) e a
        coleta com ``retomada`` usam ``menos_recente``, em que
        documento novo entra no fim e não desloca as páginas já lidas, e cuja
        página veio igual em chamadas seguidas (medido em 29/11/2026,
        inclusive com documentos juntados no mesmo dia). A exceção é a
        coleção ``precedentes``, que não tem data de juntada e segue na
        relevância: nela, a página de ``menos_recente`` também variou entre
        chamadas (medido em 05/12/2026). Com ``paginas`` explícitas e sem ``retomada``,
        vale a relevância. Nela, a coleta de mais de uma página emite
        ``UserWarning``, e a coleta com ``retomada`` e
        ``ordenacao="mais_relevante"`` (ou em ``precedentes``) também.
        ``mais_recente`` não foi medida; nela, cada documento novo desloca
        as páginas seguintes.

        Limites da retomada:

        * Entre sessões o índice pode mudar. Se o total da busca mudar, as
          páginas já gravadas são mantidas e um ``UserWarning`` avisa que
          elas podem repetir ou omitir documentos em relação às novas.
          Mudança que conserva o total (inclusive a contagem parada em 10000)
          não é detectada: conferi-lá exigiria requisitar de novo as
          páginas gravadas.
        * A pasta completa não é reaberta para documentos novos: vale
          o total registrado, e a retomada não gasta requisição. Para os
          documentos juntados depois, faça outra coleta, em outra
          pasta, com ``data_juntada_inicio``.
        * Não há trava de pasta: duas execuções simultâneas na mesma
          pasta requisitam as mesmas páginas e gastam a cota em dobro.
        * Na busca dividida por data (``auto_chunk``), a primeira sessão fixa
          no ``manifest.json`` o fim das janelas (``data_juntada_fim`` ou a
          data de hoje), e a retomada em outro dia refaz as mesmas janelas:
          o que foi juntado depois desse fim fica de fora. O ``UserWarning``
          da divisão sai só nessa primeira sessão. As páginas de
          cada janela ficam em ``janelas/`` até a divisão terminar, quando
          vão para a raiz da pasta sem os documentos repetidos entre
          janelas; antes disso, ``listar_decisoes_parse`` na pasta lê
          as janelas com esses repetidos. A pasta dividida só retoma
          com ``paginas=None`` e ``auto_chunk=True`` (``ValueError`` antes
          de requisitar), e o que já tem páginas de uma coleta sem divisão
          (``auto_chunk=False``, ou de antes do limite de 200 documentos)
          segue sem dividir, até esse limite, com ``UserWarning``. A pasta
          dividida antes do limite continua retomável: a janela que passa
          de 200 documentos é partida de novo.

        Args:
            pesquisa: Termo de busca livre (parâmetro ``texto``).
                Obrigatório.
            paginas: Páginas 1-based; ``None``
                baixa todas. O backend só entrega ao usuário não
                autenticado os 200 primeiros documentos de uma busca (desde
                05/12/2026; as 20 primeiras páginas de 10, ou as 40 de 5), e
                para a contagem (``quantidadeTotal``) em 10000. Quando a
                busca passa de 200, ``None`` a divide por data de juntada
                (ver ``auto_chunk``). Sem a divisão, ``None`` baixa os 200
                primeiros e emite ``UserWarning``. Default ``None``. Página
                selecionada além do 200º documento levanta ``ValueError``
                antes de qualquer requisição.
            **kwargs: Filtros aceitos pelo schema :class:`InputListarDecisoesFalcao`.
                Listados abaixo (todos opcionais salvo indicação):

                * ``colecao`` (str): Coleção alvo. Uma de
                  ``acordaos``, ``sentencas``, ``decisoesmonocraticas``,
                  ``precedentes``, ``recursorevista``. Default ``"acordaos"``.
                  ``precedentes`` devolve enunciados (sumulas, OJs), não
                  decisões.
                * ``tamanho_pagina`` (int): Documentos por página. Só ``5`` ou
                  ``10`` (limite do backend para usuário não autenticado).
                  Default ``10``.
                * ``tribunais`` (str | list[str] | None): Sigla(s) de tribunal
                  (``"TST"``, ``"TRT3"``, ...). Backend: ``tribunais``.
                * ``relator`` (str | list[str] | None): Nome(s) de relator. Backend:
                  ``nomeRelator``.
                * ``orgao_julgador`` (str | list[str] | None): Backend: ``orgaoJulgador``.
                * ``classe`` (str | list[str] | None): Sigla(s) da classe processual
                  (``"ROT"``, ``"ATOrd"``), a mesma da coluna de saída
                  ``classe_sigla``. O nome por extenso devolve zero
                  resultados sem erro. Backend: ``classeProcesso``.
                * ``fase_processual`` (str | list[str] | None): Backend: ``faseProcessual``.
                * ``prioridade`` (str | list[str] | None): Backend: ``prioridade``.
                * ``tem_ementa`` (bool | None): Restringe a documentos com/sem ementa.
                * ``somente_ementa`` (bool | None): Busca ``texto`` só nas ementas.
                * ``ordenacao`` (str | None): ``mais_relevante``, ``mais_recente``
                  ou ``menos_recente``. Sem ela, vale ``menos_recente`` na
                  coleta de todas as páginas (``paginas=None``) e com
                  ``retomada``, salvo em ``precedentes``, e a
                  relevância do backend nos demais casos.
                * ``data_juntada_inicio`` / ``data_juntada_fim`` (str | date | None):
                  Intervalo de data de juntada. Aceita ``DD/MM/AAAA``,
                  ``AAAA-MM-DD`` ou ``date``; convertido para ISO antes do
                  backend (``dataInicio`` / ``dataFim``). Cada limite pode
                  ser usado sozinho; só com o limite superior, a busca
                  envia ``dataInicio=1900-01-01``, porque o backend
                  rejeita ``dataFim`` sozinho; limite superior anterior a
                  essa data levanta ``ValidationError``.
                * ``retomada`` (str | Path | None): Pasta de páginas e
                  manifesto da coleta retomável. A pasta com a coleta da
                  mesma busca (mesmo termo, coleção, filtros e
                  ``tamanho_pagina``) é retomada sem requisitar as páginas
                  já gravadas; ``paginas`` pode mudar entre sessões, e a
                  ordem dos valores de um filtro em lista não importa. A
                  pasta vazia ou ausente começa uma coleta nova (um caminho
                  errado não falha, começa do zero); a de outra
                  busca, ou com outros arquivos, levanta ``ValueError`` e
                  nunca é sobrescrita. ``checkpoint_dir`` é o nome antigo,
                  deprecado, e ``resume`` é deprecado e ignorado (os dois
                  com ``DeprecationWarning``).
                * ``auto_chunk`` (bool): Default ``True``. Com ``paginas=None``
                  e mais de 200 documentos na contagem, a busca é dividida ao
                  meio por data de juntada até cada janela ter no máximo 200,
                  e todas são baixadas, da mais recente para a mais antiga;
                  a busca sem data começa em 01/01/1900, o mesmo início que
                  ela envia só com ``data_juntada_fim``. Sem ``ordenacao``,
                  as janelas, como a busca, pedem ``menos_recente``. A
                  primeira divisão emite ``UserWarning`` com o número de
                  requisições (o mínimo, quando a contagem parou em 10000) e
                  o bloqueio de IP de horas do backend: a coleta dividida de
                  um termo amplo faz milhares de requisições, e só a
                  ``retomada`` continua depois do bloqueio sem pedir de novo o
                  que chegou. O dia que sozinho passa de 200 vem até 200,
                  com ``UserWarning``, e o documento que
                  reaparece em outra janela sai uma vez só. A coleta para
                  com erro se uma janela trouxer documento juntado fora
                  dela. A falha depois de outra página baixada, também no
                  dia único acima de 200, levanta ``ColetaParcialError``
                  com o que veio em ``.resultado`` e o que falta na
                  mensagem; com ``retomada``, repetir a chamada continua a
                  divisão sem requisitar as páginas já recebidas (ver os
                  limites da retomada, acima). Sem efeito com ``paginas`` explícito
                  e na coleção ``precedentes``, que não tem data de
                  juntada.

        Returns:
            Uma linha por documento. Colunas canônicas
                garantidas: ``processo``, ``colecao``, ``tribunal``, ``relator``,
                ``classe``, ``classe_sigla`` e, quando a coleção os expõe,
                ``ementa`` (texto sem HTML), ``data_julgamento`` e
                ``data_juntada``. Os demais campos brutos da coleção são
                preservados, exceto os ``highlight*`` (ver
                :class:`OutputListarDecisoesFalcao`).

        Raises:
            TypeError: Quando um kwarg desconhecido é passado (inclusive
                ``diretorio``, que só :meth:`listar_decisoes_download` aceita).
            ValidationError: Quando ``pesquisa`` falta, um filtro tem valor
                inválido (``colecao``/``tamanho_pagina``/``ordenacao`` fora do
                domínio), ``data_juntada_fim`` sozinho é anterior a
                1900-01-01.
            ValueError: Quando uma data é inválida, o intervalo está
                invertido ou uma página pedida passa do 200º documento. Também
                quando a pasta de ``retomada`` guarda outra busca,
                está corrompida ou tem arquivos que não são de uma coleta,
                ou quando ``retomada`` e ``checkpoint_dir`` vêm juntos.
            PaginaInesperadaError: Quando uma resposta não traz a lista
                ``documentos``, a primeira não traz ``quantidadeTotal``, ou
                uma página dentro do total vem sem documentos ou repete os
                de outra página da coleta. A página reprovada não fica
                gravada: a retomada a requisita de novo.
                Herda de ``ValueError``.
            BuscaRecusadaError: Quando o backend recusa a busca e diz por
                quê (403 ou 400 com ``userMessage``; é assim que ele recusa a
                página além do 200º documento, que a coleta não pede, se o
                limite baixar). A mensagem traz a do backend. No 400, sai a subclasse
                :class:`~juscraper.aggregators.falcao.BuscaRecusadaPeloBackendError`,
                que também é ``requests.HTTPError``, com a resposta em
                ``.response``. Subclasse de ``PaginaInesperadaError``.
            InvalidJSONResponseError: Quando uma resposta 200 continua sem
                corpo JSON (página do CloudFront, manutenção) depois das
                tentativas do perfil ``listagem``. Com ``politica`` que
                desliga ``expect_json``, o mesmo corpo levanta
                ``PaginaInesperadaError``, com a página e a URL.
            BotChallengeBlockedError: Quando o WAF (CloudFront) bloqueia a
                requisição.
            ColetaParcialError: Quando uma requisição falha depois de outra
                página baixada, com a busca dividida por data ou não;
                ``.resultado`` traz o que foi baixado, e a causa pode ser
                :class:`~juscraper.utils.divisao_por_data.RespostaInesperadaDaDivisaoError`
                (documento de fora da janela).
            RespostaInesperadaDaDivisaoError: Documento de fora da janela
                na primeira janela da divisão, antes de qualquer outra
                baixada: levanta sem o ``ColetaParcialError``.
            requests.HTTPError: Quando o backend bloqueia o IP por excesso
                de requisições (429 com espera de horas) ou recusa a busca
                com HTTP 400 (``BuscaRecusadaPeloBackendError``, acima). O 400
                passageiro ``Request execution cancelled``, que o backend
                devolve ao acaso a qualquer busca, é repetido até 20 vezes
                por página, com espera crescente de 1 a 5 s (ou
                ``sleep_time``, se maior) entre os pedidos; persistindo,
                levanta ``FalhaPassageiraDoBackendError``, subclasse de
                ``requests.HTTPError``.
            BaseException: Falhas de coleta, parsing ou interrupção manual
                são propagadas com nota sobre as páginas preservadas, se houver.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> falcao = jus.scraper("falcao")
            >>> df = falcao.listar_decisoes("dano moral", paginas=range(1, 3),
            ...                  tribunais=["TST", "TRT3"],
            ...                  ordenacao="menos_recente",
            ...                  data_juntada_fim="2024-12-31")

        See Also:
            :class:`InputListarDecisoesFalcao` -- schema pydantic e a fonte da verdade
            dos filtros aceitos.
        """
        metodo = "FalcaoScraper.listar_decisoes()"
        if "diretorio" in kwargs:
            raise TypeError(
                mensagem_de_kwargs_inesperados(metodo, ["'diretorio'"])
                + ". Para gravar o JSON bruto num diretorio, use listar_decisoes_download()."
            )
        resolver_checkpoint_deprecado(kwargs)
        if kwargs.get("retomada") is not None:
            return self.listar_decisoes_parse(self._baixar(pesquisa, paginas, None, kwargs, metodo))
        # Não usa download_path: listar_decisoes_parse lê a pasta recursivamente, e
        # uma sobra preservada ali entraria no parse dos downloads guardados.
        temporario = Path(tempfile.mkdtemp(prefix="falcao_"))
        try:
            diretorio = self._baixar(pesquisa, paginas, temporario, kwargs, metodo)
            resultado = self.listar_decisoes_parse(diretorio)
        except BaseException as erro:
            # Inclui interrupção manual: a cota já foi gasta nas páginas recebidas.
            if any(temporario.rglob("*.json")):
                erro.add_note(
                    f"Páginas recebidas preservadas em {temporario}. "
                    "Use listar_decisoes_parse nesse diretório para recuperar o resultado parcial."
                )
            else:
                shutil.rmtree(temporario)
            raise
        shutil.rmtree(temporario)
        return resultado

    def listar_decisoes_download(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        diretorio: str | Path | None = None,
        **kwargs: Any,
    ) -> str:
        """Baixa as páginas cruas (JSON) da busca para um diretório.

        Aceita os mesmos parâmetros de :meth:`listar_decisoes`; veja lá a
        lista completa. Cada chamada cria um subdiretório próprio
        ``falcao_{colecao}_<sufixo aleatorio>``, então buscas diferentes
        no mesmo ``diretorio`` nunca se misturam. Cada página vira um arquivo
        ``{colecao}_{pagina:04d}.json``; na busca dividida por data
        (``auto_chunk``), as páginas de todas as janelas são numeradas em
        sequência, com mais dígitos se passarem de 9999.

        Com ``retomada``, os arquivos vão direto para essa pasta, junto de
        um ``manifest.json``, e repetir a chamada com a mesma pasta continua
        a coleta interrompida sem requisitar as páginas já gravadas. Na busca
        dividida, as páginas ficam em ``janelas/`` até a divisão terminar
        e então vão para a raiz, numeradas em sequência.

        Args:
            pesquisa: Termo de busca. Obrigatório.
            paginas: Páginas 1-based; ``None`` =
                todas. Default ``None``.
            diretorio: Sobrescreve ``download_path`` para esta
                chamada. Default ``None`` (usa o ``download_path`` do scraper,
                que sem configuração é um diretório temporário criado no
                primeiro uso). Cria a pasta e seus pais quando não existem.
                Não combina com ``retomada``.
            **kwargs: Filtros e opções aceitos por :meth:`listar_decisoes`
                (inclusive ``retomada``); veja lá.

        Returns:
            Caminho do subdiretório com os arquivos JSON baixados; com
                ``retomada``, a própria pasta.

        Raises:
            ValueError: Quando ``diretorio`` e ``retomada`` vêm juntos.

        Avisos:
            ``UserWarning``: na ordem de relevância (``mais_relevante``),
            que varia entre chamadas, ao coletar mais de uma página ou com
            ``retomada``; veja :meth:`listar_decisoes`.

        See Also:
            :meth:`listar_decisoes` -- lista completa de filtros aceitos.
        """
        resolver_checkpoint_deprecado(kwargs)
        base: str | Path | None = diretorio
        if kwargs.get("retomada") is not None:
            if diretorio is not None:
                raise ValueError("Use retomada ou diretorio, não os dois: a retomada já define onde gravar.")
        elif diretorio is None:
            base = self.download_path
        return self._baixar(pesquisa, paginas, base, kwargs, "FalcaoScraper.listar_decisoes_download()")

    def listar_decisoes_parse(self, diretorio: str | Path) -> pd.DataFrame:
        """Le os arquivos JSON baixados por :meth:`listar_decisoes_download`.

        Percorre ``diretorio`` recursivamente, então aceita tanto o caminho
        devolvido por :meth:`listar_decisoes_download` quanto a pasta-mae que junta
        várias buscas. A coleção de cada arquivo e inferida do prefixo do
        nome (``{colecao}_{pagina}.json``). O ``manifest.json`` de um
        checkpoint é ignorado.

        Args:
            diretorio: Pasta com os arquivos JSON.

        Returns:
            Resultados concatenados (veja :meth:`listar_decisoes` para as
                colunas canônicas).
        """
        pasta = Path(diretorio)
        arquivos = sorted(a for a in pasta.rglob("*.json") if a.name != _checkpoint.MANIFESTO)
        return _tabela(
            (json.loads(arquivo.read_text(encoding="utf-8")), arquivo.stem.rsplit("_", 1)[0]) for arquivo in arquivos
        )

    # ------------------------------------------------------------------ #
    # helpers
    # ------------------------------------------------------------------ #
    def _baixar(
        self,
        pesquisa: str | None,
        paginas: int | np.integer | list | range | None,
        base: str | Path | None,
        kwargs: dict,
        metodo: str,
    ) -> str:
        """Valida a entrada, pagina a busca e grava cada pagina em ``base`` ou no checkpoint."""
        inp = self._validar_input(pesquisa, normalize_paginas(paginas), kwargs, metodo)
        # Como no TJBA e nos demais portais com teto: a página além dele é erro, antes de qualquer requisição.
        teto = self._total_paginas(_ALCANCE, inp.tamanho_pagina)
        recusar_alem_do_teto(inp.paginas_normalizadas, teto, tribunal="Falcao")
        dividir = inp.paginas_normalizadas is None and inp.auto_chunk and inp.colecao != _SEM_DATA_DE_JUNTADA
        if inp.retomada is None:
            if base is None:
                # Os métodos públicos só omitem ``base`` com retomada; Path(None) levantaria o mesmo TypeError.
                raise TypeError("_baixar sem retomada exige base.")
            Path(base).mkdir(parents=True, exist_ok=True)
            destino = Path(tempfile.mkdtemp(prefix=f"falcao_{inp.colecao}_", dir=base))
            if self._coletar(inp, destino, dividir=dividir):
                self._coletar_dividindo(inp, destino)
            return str(destino)

        destino = Path(inp.retomada)
        identidade = identidade_da_busca(self._params(inp, 1))
        checkpoint = _checkpoint.Checkpoint(destino, identidade)
        if checkpoint.divisao is not None and not dividir:
            # As páginas da raiz são as da busca dividida, sem os repetidos: não seguem a numeração da busca.
            raise ValueError(
                f"A pasta de retomada {destino} guarda uma busca dividida por data de juntada; "
                "retome com paginas=None e auto_chunk=True."
            )
        self._avisar_ordem_instavel(inp)
        try:
            self._coletar_no_checkpoint(inp, checkpoint, dividir=dividir)
        except BaseException as erro:
            # Inclui interrupção manual: a cota já foi gasta nas páginas recebidas.
            erro.add_note(
                f"Páginas da coleta gravadas em {destino}. "
                "Repita a chamada com a mesma retomada= para requisitar só as páginas que faltam."
            )
            raise
        return str(destino)

    def _coletar_no_checkpoint(
        self, inp: InputListarDecisoesFalcao, checkpoint: _checkpoint.Checkpoint, *, dividir: bool,
    ) -> None:
        """Coleta no checkpoint as páginas que faltam, dividindo por data a busca que passa do alcance.

        A primeira sessão decide a divisão pela contagem e fixa no manifesto o
        fim das janelas (``data_juntada_fim`` ou a data de hoje), fora da
        identidade da busca. A retomada de uma busca dividida segue a divisão,
        sem requisitar de novo a busca inteira. O checkpoint que já tem páginas
        de uma coleta sem divisão (``auto_chunk=False`` numa sessão anterior, ou
        de antes do limite de 200 documentos) não é dividido: segue até o
        alcance e avisa.

        O aviso do custo da divisão sai só na sessão que a decide: na
        retomada, o número seria o da busca inteira, não o do que falta.
        """
        retomada = checkpoint.divisao is not None
        if not retomada:
            # O checkpoint com páginas de uma coleta sem divisão segue sem ela: dividir apagaria essas páginas.
            if not self._coletar(inp, checkpoint.diretorio, checkpoint, dividir=dividir and not checkpoint.gravadas):
                return
            pedida = (ler_data_usuario(inp.data_juntada_inicio), ler_data_usuario(inp.data_juntada_fim))
            inicio, fim = divisao_por_data.fechar_janela(pedida, DATA_INICIO_PISO_DATE)
            # Sem o fim pedido, a página 1 é de outra busca e só serve à janela que a divisão parte, pela
            # contagem; a de um dia é baixada como está, e a página é pedida de novo com o fim.
            reaproveitar = inp.data_juntada_fim is not None or inicio < fim
            checkpoint.dividir(fim.isoformat(), inicio_da_busca=inicio.isoformat() if reaproveitar else None)
        if not checkpoint.divisao_concluida:
            self._coletar_dividindo(inp, checkpoint.diretorio, checkpoint, anunciar=not retomada)
        checkpoint.concluir_divisao()

    def _coletar(
        self,
        inp: InputListarDecisoesFalcao,
        destino: Path,
        checkpoint: _checkpoint.Checkpoint | None = None,
        *,
        dividir: bool = False,
    ) -> bool:
        """Requisita as páginas pedidas que faltam em ``destino``.

        Sem ``checkpoint``, ``destino`` está vazio e nada é pulado. Com
        ``dividir``, se a busca passa do alcance (``_ALCANCE``), para depois da
        primeira página, já gravada, e devolve ``True``: a busca vai ser dividida por data.
        """
        gravadas = checkpoint.gravadas if checkpoint is not None else set()
        total_anterior = checkpoint.total if checkpoint is not None else None
        # A página além do alcance já foi recusada em ``_baixar``; a além do total real sai depois de lê-lo.
        alcancaveis = inp.paginas_normalizadas
        # A menor pagina pendente serve tambem para ler o total; com
        # ``paginas`` que nao inclui a 1, isso poupa uma requisicao.
        primeira = self._primeira_pendente(alcancaveis, gravadas, total_anterior, inp.tamanho_pagina)
        if primeira is None:
            if total_anterior is not None:
                self._avisar_sem_pendentes(inp, alcancaveis, total_anterior, gravadas)
            return False
        arquivo_inicial = destino / f"{inp.colecao}_{primeira:04d}.json"
        total, total_paginas, conferencia = self._abrir_coleta(inp, primeira, arquivo_inicial, gravadas)
        if checkpoint is not None:
            checkpoint.observar(total)
        if dividir and total > _ALCANCE:
            return True
        if self.verbose:
            logger.info(
                "Falcao/%s: %d resultados (entrega até %d) em %d paginas de %d.",
                inp.colecao, total, _ALCANCE, total_paginas,
                inp.tamanho_pagina,
            )
        self._avisar_alcance(inp, total, total_paginas)

        pendentes = [
            p
            for p in paginas_no_intervalo(alcancaveis, total_paginas, tribunal="Falcao")
            if p not in gravadas
        ]
        if primeira not in pendentes:
            arquivo_inicial.unlink()
        self._avisar_ordem_entre_paginas(inp, pendentes, checkpoint)
        self._baixar_restantes(inp, destino, [p for p in pendentes if p != primeira], conferencia)
        return False

    def _baixar_restantes(
        self, inp: InputListarDecisoesFalcao, destino: Path, paginas: list[int], conferencia: ConferenciaDePaginas,
    ) -> None:
        """Requisita, confere e grava em ``destino`` as ``paginas``, depois da primeira da coleta."""
        for pagina in tqdm(paginas, desc=f"Falcao/{inp.colecao}", disable=not self.verbose):
            conteudo = self._buscar_pagina(inp, pagina)
            # Antes de gravar: a página reprovada não entra no checkpoint como concluída.
            _conferir(conferencia, pagina, conteudo)
            _checkpoint.gravar_json(destino / f"{inp.colecao}_{pagina:04d}.json", conteudo)

    def _coletar_dividindo(
        self,
        inp: InputListarDecisoesFalcao,
        destino: Path,
        checkpoint: _checkpoint.Checkpoint | None = None,
        *,
        anunciar: bool = True,
    ) -> None:
        """Baixa em ``destino`` a busca que passa do alcance, dividida por data de juntada.

        Sem ``checkpoint``, a página 1 da busca, já gravada por ``_coletar`` na
        mesma ordem, é a primeira que a divisão pede: sai do disco, sem nova
        requisição, e cada página recebida vai logo para ``destino``, como no
        laço comum: a interrupção não perde a cota gasta. Com ``checkpoint``,
        as janelas vão até o fim fixado no manifesto, e cada página fica na
        pasta da sua janela (:class:`_BuscaNoCheckpoint`): a retomada refaz a
        mesma divisão lendo do disco as páginas já recebidas. Ao fim, as
        páginas são regravadas em ``destino`` sem os documentos repetidos
        entre janelas; no ``ColetaParcialError``, só sem checkpoint.
        ``anunciar=False`` cala o aviso da divisão, já emitido na sessão que a decidiu.
        """
        buscar: Callable[[str | None, str | None, int], dict]
        if checkpoint is None:
            self._avisar_ordem_instavel(inp)  # com checkpoint, ``_baixar`` já avisou
            buscar, fim = self._buscar_gravando(inp, destino), inp.data_juntada_fim

            def parse(paginas: list[dict]) -> pd.DataFrame:
                _gravar_paginas(destino, inp.colecao, paginas)
                return _tabela((dados, inp.colecao) for dados in paginas)
        else:
            buscar, fim = _BuscaNoCheckpoint(self._buscar_pagina, inp, checkpoint), checkpoint.fim_da_divisao

            def parse(paginas: list[dict]) -> pd.DataFrame:
                return _tabela((dados, inp.colecao) for dados in paginas)

        busca = BuscaComTeto(
            tribunal="Falcao",
            rotulo="data_juntada",
            teto=_ALCANCE,
            teto_da_contagem=_TETO_DA_CONTAGEM,
            por_pagina=inp.tamanho_pagina,
            # O mesmo ``dataInicio`` da busca só com o fim: as janelas cobrem o que ela cobre.
            piso=DATA_INICIO_PISO_DATE,
            buscar=buscar,
            **leitores_json(RESPOSTA),
            parse=parse,
            sleep_time=0,  # a espera fica em ``_buscar_pagina``: a página lida do disco não espera
            data_do_item=data_juntada,
            anunciar_divisao=anunciar,
            nota_da_divisao=NOTA_DO_BLOQUEIO,
        )
        # O checkpoint dividido antes do corte proporcional segue partindo ao meio, com as mesmas janelas.
        corte = checkpoint is None or checkpoint.corte_proporcional
        try:
            paginas = baixar_dividindo_por_data(busca, inp.data_juntada_inicio, fim, corte_proporcional=corte)
        except Exception as erro:
            if isinstance(buscar, _BuscaNoCheckpoint):
                buscar.descartar_reprovada(erro)
            raise
        _gravar_paginas(destino, inp.colecao, paginas)

    def _buscar_gravando(
        self, inp: InputListarDecisoesFalcao, destino: Path,
    ) -> Callable[[str | None, str | None, int], dict]:
        """``buscar`` da divisão sem checkpoint: a página 1 sai do disco, e cada página vai para ``destino``."""
        arquivo_inicial = destino / f"{inp.colecao}_0001.json"
        reaproveitada: dict | None = json.loads(arquivo_inicial.read_text(encoding="utf-8"))
        arquivo_inicial.unlink()
        recebidas = 0

        def buscar(inicio: str | None, fim: str | None, pagina: int) -> dict:
            nonlocal recebidas, reaproveitada
            if reaproveitada is not None:
                # A divisão começa pela página 1 da busca como veio: ``inicio`` e ``fim`` de ``inp``.
                dados, reaproveitada = reaproveitada, None
            else:
                dados = self._buscar_pagina(_janela(inp, inicio, fim), pagina)
            recebidas += 1
            # Seis dígitos mantêm a ordem dos nomes na ordem de chegada; ``_gravar_paginas`` os troca no fim.
            _checkpoint.gravar_json(destino / f"{inp.colecao}_{recebidas:06d}.json", dados)
            return dados

        return buscar

    def _abrir_coleta(
        self, inp: InputListarDecisoesFalcao, primeira: int, arquivo: Path, gravadas: set[int],
    ) -> tuple[int, int, ConferenciaDePaginas]:
        """Requisita e grava a primeira página pendente e lê nela o total da busca.

        Devolve o total, as páginas alcançáveis e a conferência das demais
        páginas da coleta, que já conferiu esta quando ela está no total. Na
        retomada, a conferência conhece antes as páginas ``gravadas`` no
        checkpoint, e a página que repete uma delas é recusada.
        """
        dados = self._buscar_pagina(inp, primeira)
        # O total ou um aviso convertido em erro não pode apagar a resposta recebida.
        _checkpoint.gravar_json(arquivo, dados)
        total, total_paginas = self._total_da_resposta(dados, inp.tamanho_pagina)
        conferencia = ConferenciaDePaginas("Falcao", n_pags=total_paginas, n_resultados=total, itens="documentos")
        _conhecer_gravadas(conferencia, arquivo.parent, inp.colecao, gravadas)
        if primeira <= total_paginas:
            try:
                _conferir(conferencia, primeira, dados)
                # Só a página 1 recebida agora: a do checkpoint foi conferida quando chegou, com o total de então,
                # e a busca que tinha uma página só pode ter crescido.
                if primeira == 1:
                    exigir_pagina_cheia(
                        total_paginas,
                        RESPOSTA.n_itens(dados),
                        resultados_por_pagina=inp.tamanho_pagina,
                        tribunal="Falcao",
                    )
            except PaginaInesperadaError:
                # No checkpoint, o arquivo com a lista ``documentos`` conta como página concluída.
                arquivo.unlink()
                raise
        return total, total_paginas, conferencia

    def _avisar_sem_pendentes(
        self, inp: InputListarDecisoesFalcao, alcancaveis: Paginas | None, total_anterior: int, gravadas: set[int],
    ) -> None:
        """Retomada sem nada a requisitar: avisa das pedidas além do total e do alcance, salvo na pasta completa."""
        ultima = self._total_paginas(total_anterior, inp.tamanho_pagina)
        if alcancaveis is not None:
            paginas_no_intervalo(alcancaveis, ultima, tribunal="Falcao")
        if not gravadas.issuperset(range(1, math.ceil(total_anterior / inp.tamanho_pagina) + 1)):
            # A pasta de antes do limite pode ter páginas além do alcance: a coleta parou na última delas.
            self._avisar_alcance(inp, total_anterior, max(ultima, max(gravadas, default=0)))

    def _primeira_pendente(
        self, alcancaveis: Paginas | None, gravadas: set[int], total_anterior: int | None, tamanho_pagina: int,
    ) -> int | None:
        """Menor página a requisitar, ou ``None`` se nenhuma das pedidas falta.

        É a menor, como em :func:`baixar_paginas_pedidas`: se ela passa do
        total, as demais também passam, e nenhuma outra requisição é gasta.
        ``alcancaveis`` são as páginas pedidas dentro do alcance (``None``, todas):
        o backend rejeita as demais. Na retomada, vale o total da sessão
        anterior: página além dele não gasta a cota, e o checkpoint completo
        não requisita nada.
        """
        ultima = self._total_paginas(_ALCANCE if total_anterior is None else total_anterior, tamanho_pagina)
        # Pedidas dentro do alcance (``_baixar``): percorrê-las custa no máximo ``ultima`` passos.
        candidatas = range(1, ultima + 1) if alcancaveis is None else paginas_unicas(alcancaveis)
        return min((p for p in candidatas if p <= ultima and p not in gravadas), default=None)

    def _params(self, inp: InputListarDecisoesFalcao, pagina: int) -> dict:
        return build_pesquisa_params(inp, session_id=self.session_id, pagina=pagina)

    def _buscar_pagina(self, inp: InputListarDecisoesFalcao, pagina: int) -> dict:
        resp = self._pedir_repetindo_a_falha_passageira(self._params(inp, pagina), pagina)
        # O perfil ``listagem`` já retenta o corpo que não é JSON (``expect_json``); ``corpo_json`` cobre a
        # política que desliga essa retentativa. A página reconhecida é um objeto JSON com a lista ``documentos``.
        return cast(dict, exigir_pagina(corpo_json(resp), _PESQUISA, pagina=pagina, url=resp.url))

    def _pedir_repetindo_a_falha_passageira(self, params: dict, pagina: int) -> requests.Response:
        """O pedido da página, repetido enquanto o backend responde o 400 passageiro.

        Todo pedido da busca passa por aqui (página única, coleta integral,
        divisão por data, retomada e download). O primeiro espera ``sleep_time``,
        como qualquer pedido; a repetição ``n`` espera
        ``min(n, _ESPERA_MAXIMA_NA_FALHA_PASSAGEIRA)`` segundos, ou ``sleep_time``
        se maior. As demais falhas seguem o perfil ``listagem``.
        Persistindo em :data:`_TENTATIVAS_NA_FALHA_PASSAGEIRA` pedidos, levanta
        :class:`FalhaPassageiraDoBackendError`.
        """
        intervalo, resposta = self.sleep_time, None
        for tentativa in range(1, _TENTATIVAS_NA_FALHA_PASSAGEIRA + 1):
            try:
                with self._intervalo.pedido(intervalo):
                    return self._request_with_retry(
                        "GET", SEARCH_URL, params=params, perfil="listagem",
                        on_response=partial(verificar_resposta, pagina=pagina),
                    )
            except FalhaPassageiraDoBackendError as erro:
                resposta = erro.response
                # INFO, e não WARNING: em 05/12/2026 quase metade dos pedidos passava por aqui.
                logger.info(
                    "Falcao: HTTP 400 %r na página %d (pedido %d/%d).",
                    FALHA_PASSAGEIRA, pagina, tentativa, _TENTATIVAS_NA_FALHA_PASSAGEIRA,
                )
                intervalo = max(self.sleep_time, min(tentativa, _ESPERA_MAXIMA_NA_FALHA_PASSAGEIRA))
        raise FalhaPassageiraDoBackendError(
            f"O backend do Falcao respondeu HTTP 400 {FALHA_PASSAGEIRA!r} em {_TENTATIVAS_NA_FALHA_PASSAGEIRA} "
            f"pedidos seguidos da página {pagina}. A falha é do backend, não dos filtros: repita a chamada "
            "mais tarde (com retomada=, só as páginas que faltam são pedidas).",
            response=resposta,
        )

    @staticmethod
    def _validar_input(
        pesquisa: str | None, paginas_norm: list | range | None, kwargs: dict, metodo: str,
    ) -> InputListarDecisoesFalcao:
        """Coage e valida datas e instancia o schema."""
        kwargs = dict(kwargs)
        converter_intervalo_usuario(kwargs, "data_juntada", InputListarDecisoesFalcao.BACKEND_DATE_FORMAT)
        try:
            # ``model_validate`` porque ``pesquisa`` chega como ``str | None``:
            # quem recusa ``None`` (sem termo) e o proprio schema.
            inp: InputListarDecisoesFalcao = InputListarDecisoesFalcao.model_validate(
                {"pesquisa": pesquisa, "paginas": paginas_norm, **kwargs},
            )
        except ValidationError as exc:
            raise_on_extra_kwargs(exc, metodo, schema_cls=InputListarDecisoesFalcao)
            raise
        # A coleta integral e a retomável não usam a relevância, que varia (ver ``listar_decisoes``).
        integral_ou_retomavel = inp.paginas_normalizadas is None or inp.retomada is not None
        if inp.ordenacao is None and inp.colecao != _SEM_DATA_DE_JUNTADA and integral_ou_retomavel:
            inp = inp.model_copy(update={"ordenacao": _ORDEM_DE_COLETA})
        return inp

    def _avisar_ordem_entre_paginas(
        self, inp: InputListarDecisoesFalcao, pendentes: list[int], checkpoint: _checkpoint.Checkpoint | None,
    ) -> None:
        """Sem checkpoint, avisa da ordem instável só na coleta de mais de uma página.

        Com checkpoint, ``_baixar`` já avisou antes de requisitar, pois as páginas se
        somam entre sessões.
        """
        if checkpoint is None and len(pendentes) > 1:
            self._avisar_ordem_instavel(inp)

    @staticmethod
    def _avisar_ordem_instavel(inp: InputListarDecisoesFalcao) -> None:
        """Avisa, na ordem de relevância, que a coleta junta páginas de ordem instável (ver :meth:`listar_decisoes`)."""
        if inp.ordenacao in (None, "mais_relevante"):
            avisar(
                "A ordem de relevância do Falcao (mais_relevante) varia entre chamadas da mesma busca: "
                "páginas requisitadas em momentos diferentes podem repetir ou omitir "
                "documentos. Para coleta de várias páginas, use ordenacao='menos_recente' com "
                "data_juntada_fim fechado no passado, ou confira duplicatas no resultado.",
                UserWarning,
            )

    @staticmethod
    def _avisar_alcance(inp: InputListarDecisoesFalcao, total: int, total_paginas: int) -> None:
        """Com ``paginas=None``, avisa que a coleta sem divisão para no alcance e diz o que fazer.

        Chega aqui ``precedentes``, ``auto_chunk=False`` e a pasta de ``retomada`` sem divisão.
        """
        if inp.paginas_normalizadas is not None or total <= _ALCANCE:
            return
        if inp.colecao == _SEM_DATA_DE_JUNTADA:
            saida = (
                "A coleção precedentes não tem data de juntada: restrinja a busca por outro filtro para alcançá-los."
            )
        elif inp.retomada is not None:
            saida = (
                "A pasta de retomada tem páginas de uma coleta sem divisão por data, que segue sem dividir; "
                "para baixar a busca inteira, dividida por data de juntada (auto_chunk=True), use outra pasta."
            )
        else:
            saida = "Com auto_chunk=True (o default), a busca é dividida por data de juntada e baixada inteira."
        quantos = busca_com_teto.descrever_contagem(total, _TETO_DA_CONTAGEM)  # o de BuscaComTeto.descrever
        avisar(
            f"Falcao: a busca tem {quantos} resultados, e o backend só entrega os {_ALCANCE} primeiros ao usuário "
            f"não autenticado; a coleta para na página {total_paginas}, e os demais não foram baixados. {saida}"
        )

    @staticmethod
    def _total_da_resposta(dados: dict, tamanho_pagina: int) -> tuple[int, int]:
        """``quantidadeTotal`` e as páginas que o backend entrega; a contagem ausente levanta.

        A contagem que falta ou não é inteiro vai como ``None`` para
        :func:`~juscraper.utils.pagination.contagem_pelos_resultados` (por ``RESPOSTA.contagem``), que levanta
        ``PaginaInesperadaError``.
        """
        contagem = RESPOSTA.contagem(dados, resultados_por_pagina=tamanho_pagina, tribunal="Falcao")
        total = contagem.n_resultados
        # As páginas da contagem não valem: o backend só entrega os ``_ALCANCE`` primeiros documentos.
        return total, FalcaoScraper._total_paginas(total, tamanho_pagina)

    @staticmethod
    def _total_paginas(total: int, tamanho_pagina: int) -> int:
        """As páginas de uma busca de ``total`` documentos que o backend entrega (``_ALCANCE``)."""
        return max(1, math.ceil(min(total, _ALCANCE) / tamanho_pagina))


class _BuscaNoCheckpoint:
    """``buscar`` da divisão com checkpoint: a página recebida antes sai do disco; a que falta é requisitada.

    As páginas ficam na pasta da janela (``janelas/{inicio}_{fim}/``, ver
    :mod:`._checkpoint`). A divisão segue as contagens das primeiras páginas
    das janelas: lidas do disco, elas refazem as mesmas janelas, e a retomada
    só requisita o que falta.
    """

    def __init__(
        self,
        requisitar: Callable[[InputListarDecisoesFalcao, int], dict],
        inp: InputListarDecisoesFalcao,
        checkpoint: _checkpoint.Checkpoint,
    ) -> None:
        self._requisitar = requisitar
        self._inp = inp
        self._checkpoint = checkpoint
        # A pasta da janela da página que a última chamada devolveu; ``None`` se a chamada falhou.
        self._janela_devolvida: Path | None = None

    def __call__(self, inicio: str | None, fim: str | None, pagina: int) -> dict:
        # ``inicio`` só é ``None`` na busca sem data inicial, que envia o piso; o fim é o do manifesto.
        chave = (inicio or DATA_INICIO_PISO, cast(str, fim), pagina)
        self._janela_devolvida = None
        dados = self._checkpoint.pagina_da_janela(*chave)
        if dados is None:
            dados = self._requisitar(_janela(self._inp, inicio, fim), pagina)
            self._checkpoint.gravar_na_janela(*chave, dados)
        self._janela_devolvida = self._checkpoint.pasta_da_janela(*chave[:2])
        return dados

    def descartar_reprovada(self, erro: Exception) -> None:
        """Apaga a janela cuja página a conferência da divisão reprovou: a retomada a baixa de novo.

        A conferência segue a contagem da página 1 da janela, que pode ter
        vindo do disco, de outra sessão: se o índice mudou, só apagar a página
        reprovada faria toda retomada falhar nela de novo.
        """
        causa = erro.__cause__ if isinstance(erro, ColetaParcialError) else erro
        reprovada = isinstance(causa, (PaginaInesperadaError, RespostaInesperadaDaDivisaoError))
        if reprovada and self._janela_devolvida is not None:
            shutil.rmtree(self._janela_devolvida, ignore_errors=True)


def _janela(inp: InputListarDecisoesFalcao, inicio: str | None, fim: str | None) -> InputListarDecisoesFalcao:
    """A busca restrita à janela de data de juntada."""
    return inp.model_copy(update={"data_juntada_inicio": inicio, "data_juntada_fim": fim})


def _tabela(paginas: Iterable[tuple[dict, str]]) -> pd.DataFrame:
    """O DataFrame de pares (página, coleção), com as colunas de :meth:`FalcaoScraper.listar_decisoes_parse`."""
    return tabela([linha for dados, colecao in paginas for linha in parse_documentos(dados, colecao)],
                  COLUNAS_GARANTIDAS)


def _gravar_paginas(destino: Path, colecao: str, paginas: list[dict]) -> None:
    """Grava as páginas em ordem, ``{colecao}_0001.json`` em diante.

    A busca dividida pode passar de 9999 páginas: os números ganham dígitos para
    a ordem dos nomes, que :meth:`FalcaoScraper.listar_decisoes_parse` segue,
    continuar a das páginas.
    """
    # ``destino`` é da coleta: saem as páginas gravadas na chegada, ainda com os repetidos entre janelas.
    _checkpoint.apagar_paginas(destino, colecao)
    largura = max(4, len(str(len(paginas))))
    for numero, dados in enumerate(paginas, start=1):
        _checkpoint.gravar_json(destino / f"{colecao}_{numero:0{largura}d}.json", dados)


def _conhecer_gravadas(conferencia: ConferenciaDePaginas, destino: Path, colecao: str, gravadas: set[int]) -> None:
    """Passa as páginas do checkpoint pela conferência, para a retomada recusar a página que repete uma delas."""
    for pagina in sorted(gravadas):
        arquivo = destino / f"{colecao}_{pagina:04d}.json"
        _conferir(conferencia, pagina, json.loads(arquivo.read_text(encoding="utf-8")))


def _conferir(conferencia: ConferenciaDePaginas, pagina: int, dados: dict) -> None:
    """Confere a página dentro do total: traz documento e não repete outra desta coleta."""
    conferencia.conferir_itens(pagina, RESPOSTA.itens_da_pagina(dados))
