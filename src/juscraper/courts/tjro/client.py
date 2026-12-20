"""Scraper for the Tribunal de Justica de Rondonia (TJRO)."""

from collections.abc import Mapping
from typing import Any, ClassVar

import numpy as np
import pandas as pd
import requests

from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgComDiretorioScraper, sem_cpopg, sem_cposg

from .download import CJSG_HEADERS, SITE_URL, cjsg_download_manager
from .parse import cjsg_parse_manager
from .schemas import InputCJSGTJRO


class TJROScraper(CjsgComDiretorioScraper[InputCJSGTJRO]):
    """Raspador do Tribunal de Justiça de Rondônia (TJRO).

    Usa o backend do JURIS, sobre Elasticsearch, em ``juris-back.tjro.jus.br``.
    """

    cpopg = sem_cpopg
    cposg = sem_cposg
    TRIBUNAL_NAME = "TJRO"
    INPUT_CJSG = InputCJSGTJRO
    _cjsg_download = staticmethod(cjsg_download_manager)
    _cjsg_parse = staticmethod(cjsg_parse_manager)

    BASE_URL = SITE_URL  # a página do JURIS; a busca vai a ``download.BASE_URL``, no backend

    def _configure_session(self, session: requests.Session) -> None:
        """Os cabeçalhos da página do JURIS, sem os quais o WAF bloqueia a busca (ver ``CJSG_HEADERS``)."""
        session.headers.update(CJSG_HEADERS)

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cjsg": RequestPolicy(timeout=30, expect_json=True),
    }

    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca jurisprudência no TJRO.

        Args:
            pesquisa: Termo de busca livre.
            paginas: Páginas 1-based; ``None`` baixa
                todas. Default ``None``. O portal só entrega os 10.000
                primeiros resultados de uma busca (1000 páginas): página
                pedida além da 1000 levanta ``ValueError`` antes de qualquer
                requisição, e ``None`` numa busca maior divide a busca por
                data de julgamento (ver ``auto_chunk``).
            **kwargs: Filtros aceitos por nome. Nome desconhecido levanta ``TypeError``.

                * ``tipo`` (list | None): Tipos de documento. Default backend
                  ``["EMENTA"]``. O backend compara o valor exato, com acento
                  e em maiúsculas: ``"EMENTA"``, ``"ACÓRDÃO"``, ``"DECISÃO"``,
                  ``"SENTENÇA"`` e ``"VOTO"``. ``"ACORDAO"`` ou ``"ementa"``
                  devolvem zero resultados.
                * ``numero_processo`` (str | None): Número CNJ, com ou sem a máscara.
                * ``relator`` (str | None): Nome inteiro do relator, como na coluna
                  ``relator`` (``"ROBERTO GIL DE OLIVEIRA"``; no índice os nomes
                  aparecem em maiúsculas e, nos casos medidos, sem acento, como
                  ``"JOSE TORRES FERREIRA"``); maiúsculas ou minúsculas.
                * ``orgao_julgador`` (int | str | None): ID do órgão julgador.
                * ``orgao_julgador_colegiado`` (int | str | None): ID do órgão colegiado.
                * ``classe`` (str | None): Nome da classe judicial, inteiro e com acento, como
                  na coluna ``classe`` (``"APELAÇÃO CÍVEL"``); maiúsculas ou minúsculas.
                * ``instancia`` (list | None): Instâncias (ex.: ``[1]``, ``[2]``, ``[1, 2]``).
                  Com o ``tipo`` padrão (``["EMENTA"]``, só 2º grau), ``[1]`` devolve
                  zero sem incluir ``"SENTENÇA"``.
                * ``termo_exato`` (bool): Se ``True``, busca a expressão exata: o termo vai entre aspas.
                  Termo que já traz aspas vai como veio. Default ``False``.
                * ``auto_chunk`` (bool): Default ``True``. Com ``paginas=None``, a busca
                  com mais de 10.000 resultados é dividida em janelas de data de
                  julgamento que cabem no teto do portal, da mais recente para a
                  mais antiga, e todas são baixadas: a ordem por relevância vale
                  dentro de cada janela, não entre elas, e a soma pode diferir
                  do total inicial, porque o portal segue indexando. A
                  primeira divisão emite ``UserWarning`` com o total e o número
                  aproximado de requisições (~1 s cada, 10 resultados por
                  página). O dia que sozinho passa do teto vem até o teto, com
                  ``UserWarning``. Com ``False``,
                  ``None`` baixa as 1000 primeiras páginas e emite
                  ``UserWarning``. Sem efeito com ``paginas`` explícito.
                * ``data_julgamento_inicio`` / ``data_julgamento_fim``
                  (str | date | None): ``DD/MM/AAAA``, ``DD-MM-AAAA``,
                  ``AAAA-MM-DD``, ``AAAA/MM/DD``, ``date`` ou ``datetime``.
                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada página lida vai para ela, e repetir a
                  chamada com os mesmos parâmetros e a mesma pasta baixa só as
                  páginas que faltam. Detalhes em
                  ``docs/api-conventions.qmd``, "Resumable collection".

        Raises:
            BotChallengeBlockedError: Quando o WAF do portal serve a página
                "Página Bloqueada" ("suspeita de robotização") no lugar do
                JSON; sai na primeira resposta, sem nova tentativa, com o texto
                da página. O WAF também bloqueia por alguns minutos o IP que
                faz muitos pedidos seguidos; a mensagem diz o que fazer.
            InvalidJSONResponseError: Quando a resposta continua sem JSON (corpo
                vazio ou HTML) depois das tentativas do perfil ``"cjsg"``, ou
                traz JSON que não é objeto. Subclasse de ``ValueError``.
            TypeError: Quando um kwarg desconhecido é passado.
            ValidationError: Quando um filtro tem formato inválido.
            ColetaParcialError: Quando uma requisição falha depois de outra
                página baixada, com a busca dividida por data ou não.
                ``.resultado`` traz o DataFrame do que foi baixado, também em
                ``cjsg_download``, e a mensagem diz o intervalo de datas ou as
                páginas que faltam.

        Returns:
            DataFrame com as decisões. ``id_documento`` traz a chave do
                documento no portal (o ``_id`` da resposta). O portal indexa
                algumas decisões duas vezes, como dois documentos de conteúdo
                igual: as linhas saem iguais em todas as outras colunas, e
                nenhuma é removida.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjro = jus.scraper("tjro")
            >>> df = tjro.cjsg("dano moral", paginas=1,
            ...                data_julgamento_inicio="2024-01-01")

        See Also:
            :class:`InputCJSGTJRO` — schema pydantic e a fonte da verdade dos
            filtros aceitos.
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa, paginas, **kwargs))
