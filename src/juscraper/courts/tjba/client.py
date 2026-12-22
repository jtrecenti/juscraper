"""Scraper for the Tribunal de Justica do Estado da Bahia (TJBA)."""

from collections.abc import Mapping
from typing import Any, ClassVar, NoReturn

import numpy as np
import pandas as pd

from juscraper.core.avisos import avisar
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

    def cjsg_parse(self, resultados_brutos: list | PastaDeRetomada) -> pd.DataFrame:
        """Converte os resultados de :meth:`cjsg_download` em tabela e avisa da decisão que veio repetida.

        A ordem do portal entre decisões da mesma data de publicação muda de um
        pedido para outro, e a mesma decisão pode vir em duas páginas, no lugar
        de outra, que fica de fora (``docs/condutas-dos-sistemas.qmd``, "Ordem
        que se embaralha entre as páginas"). A tabela fica como o portal
        entregou; a repetição sai num :class:`~juscraper.courts.tjba.exceptions.DecisoesRepetidasWarning`.
        A coleta completa de :meth:`cjsg_download` (``paginas=None``) já a evita (ver :meth:`cjsg`).

        Args:
            resultados_brutos: Lista devolvida por :meth:`cjsg_download` ou
                pasta de ``retomada``, cujas tabelas são juntadas.

        Returns:
            Uma linha por decisão entregue, com as colunas descritas em :meth:`cjsg`.
        """
        tabela = super().cjsg_parse(resultados_brutos)
        # Sem o ``hash``, duas decisões do mesmo processo, dia e órgão empatam nas outras colunas.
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
        """Pesquisa jurisprudência do TJBA (download + parse).

        Devolve um DataFrame pronto para análise.

        A coluna ``ementa`` traz o campo que a API chama de ementa, sem
        alteração, e ele costuma ser a decisão inteira: em 30/11/2026, nos 12
        acórdãos de ``cjsg('"apostas online"')``, a mediana foi de cerca de
        8.300 caracteres, começando pelo cabeçalho do tribunal e pelas partes,
        e metade trazia o relatório. Trate a coluna como o texto da decisão e
        procure a ementa dentro dele se a análise precisar só dela.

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
            paginas: Páginas a baixar (1-based). ``int``: ``paginas=3`` baixa as
                páginas 1 a 3. ``range``: ``range(1, 4)`` baixa as páginas 1 a 3.
                ``None``: baixa todas.
                O portal só entrega os 10.000 primeiros resultados de uma busca
                (1000 páginas de 10): página pedida além desse teto levanta
                ``ValueError`` antes de qualquer requisição, e ``None`` numa busca
                maior divide a busca por data de publicação (ver ``auto_chunk``).
            **kwargs: Filtros aceitos por nome. Nome desconhecido levanta ``TypeError``.

                * ``numero_recurso`` (str | None): Número do processo/recurso.
                * ``orgaos`` (list | None): Lista de IDs de órgão julgador.
                * ``relatores`` (list | None): Lista de IDs de relator.
                * ``classe`` (list | None): Lista de IDs de classe.
                * ``data_publicacao_inicio`` (str | date | None): Data inicial de publicação: ``DD/MM/AAAA``,
                  ``DD-MM-AAAA``, ``AAAA-MM-DD``, ``AAAA/MM/DD``, ``date`` ou
                  ``datetime``.
                * ``data_publicacao_fim`` (str | date | None): Data final de publicação (mesmos formatos).
                * ``segundo_grau`` (bool): Inclui resultados do segundo grau (default ``True``).
                * ``turmas_recursais`` (bool): Inclui resultados das turmas recursais (default
                  ``True``).
                * ``tipo_acordaos`` (bool): Inclui acórdãos (default ``True``).
                * ``tipo_decisoes_monocraticas`` (bool): Inclui decisões monocráticas (default
                  ``True``).
                * ``ordenado_por`` (Literal["dataPublicacao", "relevancia"]):
                  ``"dataPublicacao"`` (default) ou ``"relevancia"``.
                * ``tamanho_pagina`` (int): Resultados por página (default 10).
                * ``auto_chunk`` (bool): Default ``True``. Com ``paginas=None``, a busca com mais de
                  10.000 resultados é dividida em janelas de data de publicação que
                  cabem no teto do portal, da mais recente para a mais antiga, e todas
                  são baixadas; a soma pode diferir do total inicial, porque o portal
                  segue indexando. A primeira divisão emite ``UserWarning`` com o
                  total e o número aproximado de requisições (~1 s cada). O dia que
                  sozinho passa do teto vem até o teto, com ``UserWarning``. Se uma
                  requisição falha depois de outra página baixada, levanta
                  ``ColetaParcialError``, com a busca dividida ou não:
                  ``.resultado`` traz o DataFrame do que foi baixado (também em
                  ``cjsg_download``), e a mensagem diz o intervalo de datas ou as
                  páginas que faltam. Com ``False``, ``None`` baixa as páginas até
                  o teto e emite ``UserWarning``. Sem efeito com ``paginas``
                  explícito.
                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada página lida vai para ela, e repetir a
                  chamada com os mesmos parâmetros e a mesma pasta baixa só as
                  páginas que faltam. Detalhes em
                  ``docs/api-conventions.qmd``, "Resumable collection".

        Raises:
            InvalidJSONResponseError: Quando a resposta continua sem JSON (corpo
                vazio ou HTML) depois das tentativas do perfil ``"cjsg"``, ou
                traz JSON que não é objeto. Subclasse de ``ValueError``.
            TypeError: Quando todos os erros são kwargs desconhecidos.
            ValidationError: Para os demais erros de validação do schema.
            ValueError: Quando uma página pedida passa do teto de 10.000 resultados
                do portal, ou quando a API GraphQL responde com erros.
            ColetaParcialError: Quando uma requisição falha depois de outra
                página baixada, com a busca dividida por data ou não;
                ``.resultado`` traz o que foi baixado.

        Returns:
            Resultados de jurisprudência, uma linha por decisão.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjba = jus.scraper("tjba")
            >>> df = tjba.cjsg("dano moral", paginas=1,
            ...                data_publicacao_inicio="2024-01-01")
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa, paginas, **kwargs))
