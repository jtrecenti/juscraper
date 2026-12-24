"""Raspador do Tribunal de Justiça do Estado da Bahia (TJBA)."""

import functools
from collections.abc import Mapping
from typing import Any, ClassVar, NoReturn

import numpy as np
import pandas as pd

from juscraper.common.avisos import avisar
from juscraper.common.opcoes import CatalogosLidos
from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgScraper, sem_cposg
from juscraper.utils.pagination import PastaDeRetomada

from . import parse
from .download import COLUNAS_DA_DECISAO, cjsg_download
from .exceptions import DecisoesRepetidasWarning
from .schemas import InputCJSGTJBA


class TJBAScraper(CjsgScraper[InputCJSGTJBA]):
    """Raspador do Tribunal de Justiça do Estado da Bahia."""

    cposg = sem_cposg
    INPUT_CJSG = InputCJSGTJBA
    _cjsg_download = staticmethod(cjsg_download)
    _cjsg_parse = staticmethod(parse.cjsg_parse)

    BASE_URL = "https://jurisprudenciaws.tjba.jus.br/graphql"

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cjsg": RequestPolicy(timeout=60, expect_json=True),
    }

    def __init__(self, *, sleep_time: float = 1.0, politica: Mapping[str, Mapping[str, Any]] | None = None) -> None:
        """Cria o raspador.

        Args:
            sleep_time: Pausa, em segundos, antes de cada página depois da
                primeira. Default 1.
            politica: Ajustes por campo dos perfis HTTP do raspador (ver
                :class:`~juscraper.core.http.RequestPolicy`), por exemplo
                ``{"cjsg": {"timeout": 60, "max_retries": 5}}``.
        """
        super().__init__("TJBA", sleep_time=sleep_time, politica=politica)
        # As listas de opções lidas do portal ficam nesta instância (``CatalogosLidos``).
        self._cjsg_download = functools.partial(cjsg_download, catalogos=CatalogosLidos())

    def cjsg_parse(self, resultados_brutos: list | PastaDeRetomada) -> pd.DataFrame:
        """Converte os resultados de :meth:`cjsg_download` em tabela e avisa da decisão que veio repetida.

        A ordem do portal entre decisões da mesma data de publicação muda de um
        pedido para outro, e a mesma decisão pode vir em duas páginas, no lugar
        de outra, que fica de fora (``docs/condutas-dos-sistemas.md``, "Ordem
        que se embaralha entre as páginas"). A tabela fica como o portal
        entregou; a repetição sai num :class:`~juscraper.courts.tjba.exceptions.DecisoesRepetidasWarning`.
        A coleta completa de :meth:`cjsg_download` (``paginas=None``) já a evita (ver :meth:`cjsg`).
        Só as linhas com ``hash`` entram na conta: duas decisões sem ``hash`` do mesmo processo, dia e órgão
        ficam na tabela, porque a coleta completa as distingue pelo texto, e não pelas colunas do aviso.

        Args:
            resultados_brutos: Lista devolvida por :meth:`cjsg_download` ou
                pasta de ``retomada``, cujas tabelas são juntadas.

        Returns:
            Uma linha por decisão entregue, com as colunas descritas em :meth:`cjsg`.
        """
        tabela = super().cjsg_parse(resultados_brutos)
        # Sem o ``hash``, duas decisões do mesmo processo, dia e órgão empatam nas colunas de ``COLUNAS_DA_DECISAO``:
        # a coleta completa as distingue pelo texto (``_chave_da_decisao``), mas a tabela não tem coluna para isso.
        n_repetidas = int((tabela.duplicated(COLUNAS_DA_DECISAO) & tabela["hash"].notna()).sum())
        if n_repetidas:
            quantas = "1 decisão veio repetida" if n_repetidas == 1 else f"{n_repetidas} decisões vieram repetidas"
            avisar(
                f"TJBA: {quantas} no resultado. O portal ordena as decisões da mesma data de publicação de um "
                "jeito diferente a cada pedido de página, e cada repetição pode ter tomado o lugar de outra "
                "decisão, que ficou de fora. A coleta completa (paginas=None) já tira as repetidas e repassa as "
                "páginas; com paginas=, para completar a coleta, repita a busca e junte os resultados sem "
                f"as repetições ({', '.join(COLUNAS_DA_DECISAO)} identificam a decisão).",
                DecisoesRepetidasWarning,
            )
        return tabela

    def cpopg(self, id_cnj: str | list[str]) -> NoReturn:
        """Consulta processual de primeiro grau: não implementada para o TJBA, porque o portal exige captcha.

        A consulta pública do PJe de 1º grau (pje1g-consulta.tjba.jus.br) exige um
        Tencent Captcha de arrastar, validado no servidor, que pede uma pessoa
        (revalidado em 10/12/2026, issue #370).

        Raises:
            NotImplementedError: Sempre; a mensagem explica o captcha.
        """
        raise NotImplementedError(
            "Consulta de processos de 1º grau não implementada para o TJBA: a consulta pública do PJe "
            "(pje1g-consulta.tjba.jus.br) exige um Tencent Captcha de arrastar, validado no servidor, que "
            "pede uma pessoa, também num navegador controlado por automação; sem ele, a API responde "
            "'A verificação de segurança (captcha) não foi validada' (revalidado em 10/12/2026, issue #370)."
        )

    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca jurisprudência no TJBA.

        O portal desempata de um jeito diferente a cada pedido as decisões da
        mesma data de publicação, e a paginação repete umas e perde outras com o
        total certo. Com ``paginas=None``, a coleta tira as repetidas e pede as
        páginas de cada janela de novo, até 4 vezes, até somarem o total; duas
        passadas seguidas sem decisão nova a encerram, com ``UserWarning`` com o
        que o portal não serviu (em 14/03/2024, ele informa 1.020 decisões e serve
        1.016). Custa até 4 pedidos a mais por página num dia cheio, e nenhum se a primeira passada já soma o total. Com
        ``paginas`` explícito, a tabela fica como o portal entrega, e a decisão
        repetida sai em :class:`~juscraper.courts.tjba.exceptions.DecisoesRepetidasWarning`.

        Args:
            pesquisa: Termo de busca.
            paginas: Páginas 1-based; ``None`` baixa todas. O portal entrega só
                os 10.000 primeiros resultados.
            **kwargs: [Filtros](../filtros.md#InputCJSGTJBA) de :class:`InputCJSGTJBA`.

        Com ``paginas=None`` e ``auto_chunk``, a busca acima do teto é dividida
        por data de publicação, da mais recente para a mais antiga, a partir de
        01/02/1980 sem data inicial; a soma pode diferir do total inicial,
        porque o portal segue indexando. O dia que sozinho passa do teto vem até
        10.000 resultados, com ``UserWarning``.

        ``relatores`` é conferido na lista de relatores do portal, lida na
        primeira busca que a usa e guardada na instância do raspador, sem
        validade: para a lista nova, crie outro raspador.

        Raises:
            TypeError: Filtro desconhecido.
            ValidationError: Filtro inválido.
            ValueError: Página além do teto de 10.000 resultados, antes da
                requisição; nome de ``relatores`` fora da lista de relatores do
                portal, antes da busca; ou erro na resposta da API GraphQL.
            InvalidJSONResponseError: Resposta sem JSON (corpo vazio ou HTML)
                depois das tentativas do perfil ``"cjsg"``, ou JSON que não é objeto.
            PaginaInesperadaError: Lista de relatores do portal que não vem,
                lida antes da busca com ``relatores``; primeira página sem
                ``itemCount``; ou página dentro do total vazia ou com as
                decisões de outra.
            ColetaParcialError: Falha depois de outra página baixada, também na
                divisão por data; ``.resultado`` traz o que foi baixado, e a
                mensagem, o intervalo ou as páginas que faltam.

        Avisos:
            ``UserWarning``: Na primeira divisão por data, com o total e o número
            aproximado de requisições, e, com ``auto_chunk=False``, quando a
            coleta para no teto.

        Returns:
            Uma linha por decisão. A ``ementa`` é o campo que a API chama assim,
                e costuma ser a decisão inteira, com cabeçalho, partes e às vezes
                o relatório (mediana de cerca de 8.300 caracteres em 30/11/2026);
                procure a ementa dentro dele se a análise precisar só dela.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjba = jus.scraper("tjba")
            >>> df = tjba.cjsg("dano moral", paginas=1,
            ...                data_publicacao_inicio="2024-01-01")
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa, paginas, **kwargs))
