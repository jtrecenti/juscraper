"""Raspador do Tribunal de Justiça do Estado da Bahia (TJBA)."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Literal, NoReturn, overload

from juscraper.common.avisos import avisar
from juscraper.common.contagem_previa import TotalDeResultados, com_count_only
from juscraper.common.escopo import EscopoDoCjsg
from juscraper.common.lacunas import LacunaDaBusca
from juscraper.common.sob_demanda import atributo_sob_demanda, modulo_sob_demanda, np, pd, valor_sob_demanda
from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgComCatalogos, CjsgScraper, ConstrutorComPastaMixin, sem_cposg
from juscraper.utils.lote import baixar_do_cjsg
from juscraper.utils.pagination._chamada import Chamada, PastaDeRetomada

from .acordao import (
    EXTENSOES,
    INTEIRO_TEOR_URL,
    LOTE_ACORDAOS,
    PERFIL_ACORDAO,
    conferir_encontrado,
    extensao_do_arquivo,
    hash_da_linha,
)
from .exceptions import DecisoesRepetidasWarning

if TYPE_CHECKING:
    from juscraper.core import download as _core_download
    from juscraper.utils.pagination import retomada as _retomada
    from juscraper.utils.pagination.retomada import OpcoesDaPasta

    from . import download as _download_mod
    from . import parse as _parse_mod
    from . import schemas as _schemas
    from .schemas import InputCJSGTJBA

    _CatalogosTJBA = CjsgComCatalogos[InputCJSGTJBA]
    _BaseTJBA = CjsgScraper[InputCJSGTJBA]
else:
    _core_download = modulo_sob_demanda("juscraper.core.download")
    _retomada = modulo_sob_demanda("juscraper.utils.pagination.retomada")
    _download_mod = modulo_sob_demanda("juscraper.courts.tjba.download")
    _parse_mod = modulo_sob_demanda("juscraper.courts.tjba.parse")
    _schemas = modulo_sob_demanda("juscraper.courts.tjba.schemas")
    _CatalogosTJBA = CjsgComCatalogos
    _BaseTJBA = CjsgScraper


def _baixar_cjsg_tjba(*args: Any, **kwargs: Any) -> list:
    return _download_mod.cjsg_download(*args, **kwargs)


def _ler_cjsg_tjba(resultados: list) -> pd.DataFrame:
    return _parse_mod.cjsg_parse(resultados)


class TJBAScraper(  # pylint: disable=too-many-ancestors  # o construtor, as listas do portal e o parser são mixins
    ConstrutorComPastaMixin, _CatalogosTJBA, _BaseTJBA
):
    """Raspador do Tribunal de Justiça do Estado da Bahia."""

    TRIBUNAL_NAME = "TJBA"
    cposg = sem_cposg
    if TYPE_CHECKING:
        INPUT_CJSG: type[InputCJSGTJBA]
        _tipos_da_pasta_antiga: ClassVar[Mapping[str, str | None]]
        _opcoes_da_pasta: ClassVar[OpcoesDaPasta]
    else:
        INPUT_CJSG = atributo_sob_demanda("juscraper.courts.tjba.schemas:InputCJSGTJBA")
        _tipos_da_pasta_antiga = atributo_sob_demanda("juscraper.courts.tjba.parse:TIPOS_DA_PASTA_ANTIGA")
        _opcoes_da_pasta = valor_sob_demanda(
            lambda: _retomada.OpcoesDaPasta(identidade=_download_mod.IDENTIDADE_DA_CHAVE)
        )
    ESCOPO_CJSG = EscopoDoCjsg(
        traz="Acórdãos do 2º grau e das turmas recursais (`segundo_grau`, `turmas_recursais`), inclusive os do "
        "SAJ, que o portal rotula de monocráticas; sem termo de busca, também as monocráticas do PJe. Só o "
        "que tem esse rótulo, com `tipo_acordaos=False`; sem ele, com `tipo_decisoes_monocraticas=False`",
        por_pagina="250",
        le_o_termo="Qualquer uma das palavras; `AND` exige todas, e aspas buscam a frase exata. `E` não liga as "
        "palavras",
        monocraticas=False,
        monocraticas_sem_termo=True,
        palavras="qualquer",
        padrao={"tipo_acordaos": True},
    )
    _cjsg_download = staticmethod(_baixar_cjsg_tjba)
    LACUNAS_CJSG = (
        LacunaDaBusca(
            inicio=date(2026, 10, 9),
            fim=None,
            medida_em=date(2026, 12, 29),
            texto="quase não havia decisões publicadas depois de 08/10/2026, e nenhuma em novembro e dezembro; "
            "só em novembro de 2025, eram 21.618",
            data="publicacao",
        ),
    )
    _cjsg_parse = staticmethod(_ler_cjsg_tjba)

    BASE_URL = "https://jurisprudenciaws.tjba.jus.br/graphql"

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cjsg": RequestPolicy(timeout=60, expect_json=True),
        PERFIL_ACORDAO: RequestPolicy(timeout=60),
    }

    def cjsg_parse(self, resultados_brutos: list | PastaDeRetomada) -> pd.DataFrame:
        """Converte os resultados de :meth:`cjsg_download` em tabela e avisa da decisão que veio repetida.

        A tabela fica como o portal entregou; a repetição sai num
        :class:`~juscraper.courts.tjba.exceptions.DecisoesRepetidasWarning`,
        que conta à parte a cópia da mesma página, que o portal guarda em
        dobro, e a repetida em outra página, que pode ter tomado o lugar de
        outra decisão: a ordem do portal entre as da mesma data de publicação
        muda de um pedido para outro (``docs/condutas-dos-sistemas.md``).
        A coleta completa de :meth:`cjsg_download` (``paginas=None``) já a evita (ver :meth:`cjsg`).
        Só as linhas com ``hash`` entram na conta: sem ele, a coleta completa olha também o relator, a classe
        e o tipo, que não estão nas colunas do aviso.

        Args:
            resultados_brutos: Lista devolvida por :meth:`cjsg_download` ou
                pasta de ``retomada``, cujas tabelas são juntadas.

        Returns:
            Uma linha por decisão entregue, com as colunas descritas em :meth:`cjsg`.
        """
        tabela = super().cjsg_parse(resultados_brutos)
        # Sem o ``hash``, a chave (``_chave_da_decisao``) tem mais campos que ``COLUNAS_DA_DECISAO``.
        n_repetidas = int((tabela.duplicated(_download_mod.COLUNAS_DA_DECISAO) & tabela["hash"].notna()).sum())
        if n_repetidas:
            quantas = "1 decisão veio repetida" if n_repetidas == 1 else f"{n_repetidas} decisões vieram repetidas"
            # A tabela da pasta de ``retomada`` não diz a página de cada linha.
            n_copias, onde = 0, "em página que a pasta não informa"
            if isinstance(resultados_brutos, list):
                n_copias, onde = _download_mod.copias_na_mesma_pagina(resultados_brutos), "em outra página"
            motivos = []
            if n_copias:
                motivos.append(
                    f"{n_copias} na mesma página que a outra: o portal guarda a decisão em dobro e conta as duas no "
                    "total, e nenhuma outra ficou de fora por isso."
                )
            if n_outras := n_repetidas - n_copias:
                motivos.append(
                    f"{n_outras} {onde}: pode ser cópia do portal ou ter tomado o "
                    "lugar de outra decisão, que ficou de fora, porque a ordem das decisões da mesma data de "
                    "publicação muda a cada pedido. Para completar a coleta, repita a busca e junte os resultados."
                )
            avisar(
                f"TJBA: {quantas} no resultado. {' '.join(motivos)} Para tirar as repetidas, use "
                f"{', '.join(_download_mod.COLUNAS_DA_DECISAO)}, que identificam a decisão. A coleta completa "
                "(paginas=None) já as tira e repassa as páginas.",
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

    @overload
    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        *,
        count_only: Literal[True],
        **kwargs: Any,
    ) -> TotalDeResultados: ...

    @overload
    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame: ...

    @com_count_only
    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca acórdãos no TJBA; as monocráticas do PJe, com termo de busca, só com ``tipo_acordaos=False``.

        Vêm as decisões do 2º grau e das turmas recursais. Na busca com termo, o
        portal deixa de fora as monocráticas do PJe, o sistema atual, mesmo com os
        dois tipos ligados: um
        :class:`~juscraper.common.exceptions.MonocraticasDeForaWarning` avisa. Sem
        termo, elas vêm.

        O portal desempata de um jeito diferente a cada pedido as decisões da
        mesma data de publicação, e a paginação repete umas e perde outras com o
        total certo. Também guarda em dobro muitas decisões do SAJ e do Projudi,
        publicadas de 2015 a 2023, e conta as cópias no total.
        Com ``paginas=None``, a coleta tira as repetidas e pede as páginas de
        cada janela de novo, até 4 vezes, até as decisões distintas e as cópias
        da mesma página somarem o total; duas passadas seguidas sem decisão nova
        a encerram, com ``UserWarning``. Nesses anos, o dia com mais de 250
        decisões se parte em páginas, as cópias separadas não se distinguem da
        troca de ordem, e cada página é pedida três vezes; ``tamanho_pagina``
        maior, com um período curto, evita isso. Com
        ``paginas`` explícito, a tabela fica como o portal entrega, e a decisão
        repetida sai em :class:`~juscraper.courts.tjba.exceptions.DecisoesRepetidasWarning`.

        Args:
            pesquisa: Termo de busca. Palavras soltas trazem as decisões com
                qualquer uma delas; para exigir todas, ligue-as com ``AND``
                (``"dano AND moral"``); aspas buscam a frase exata. ``E`` não
                liga as palavras: conta como mais uma.
            paginas: Páginas 1-based; ``None`` baixa todas. O portal entrega só
                os 10.000 primeiros resultados.
            **kwargs: [Filtros](../filtros.md#InputCJSGTJBA) de :class:`InputCJSGTJBA`.

        Com ``paginas=None`` e ``auto_chunk``, a busca acima do teto é dividida
        por data de publicação, da mais recente para a mais antiga, a partir de
        01/02/1980 sem data inicial; a soma pode diferir do total inicial,
        porque o portal segue indexando. O dia que sozinho passa do teto vem até
        10.000 resultados, com ``UserWarning``.

        ``relatores``, ``orgaos`` e ``classe`` são conferidos nas listas do
        portal, cada uma lida na primeira busca que a usa e guardada na
        instância do raspador, sem validade: para a lista nova, crie outro
        raspador.

        Raises:
            TypeError: Filtro desconhecido.
            ValidationError: Filtro inválido.
            ValueError: Página além do teto de 10.000 resultados, antes da
                requisição; ``relatores``, ``orgaos`` ou ``classe`` fora da lista do
                portal, antes da busca; ou erro na resposta da API GraphQL.
            InvalidJSONResponseError: Resposta sem JSON (corpo vazio ou HTML)
                depois das tentativas do perfil ``"cjsg"``, ou JSON que não é objeto.
            PaginaInesperadaError: Lista do portal que não vem, lida antes da
                busca com ``relatores``, ``orgaos`` ou ``classe``; primeira página sem
                ``itemCount``; ou página dentro do total vazia ou com as
                decisões de outra.
            ColetaParcialError: Falha depois de outra página baixada, também na
                divisão por data; ``.resultado`` traz o que foi baixado, e a
                mensagem, o intervalo ou as páginas que faltam.

        Avisos:
            ``MonocraticasDeForaWarning``: Busca com termo e os dois tipos, que
            deixa de fora as monocráticas do PJe, publicadas de 2020 em diante.
            Subclasse de ``UserWarning``, em ``juscraper.common.exceptions``.
            ``UserWarning``: Na primeira divisão por data, com o total e o número
            aproximado de requisições, e, com ``auto_chunk=False``, quando a
            coleta para no teto.
            ``AcordaosDoSajForaWarning``: Busca com
            ``tipo_decisoes_monocraticas=False`` que alcança o 2º grau de 2012 a
            junho de 2022: saem também os acórdãos do SAJ, que o portal rotula de
            monocráticas. Subclasse de ``UserWarning``, em
            ``juscraper.courts.tjba.exceptions``.

        Returns:
            Uma linha por decisão. ``instancia`` diz de quem ela é,
                ``"segundo_grau"`` (as Câmaras) ou ``"turma_recursal"``.
                ``tipo_decisao`` é ``"acordao"`` ou ``"monocratica"``, e sai
                vazia nas decisões do SAJ, que o portal rotula de monocráticas e
                eram acórdãos em todas as conferidas; ``tipo_decisao_portal``
                traz o rótulo dele (``"ACORDAO"`` ou ``"DECISAO_MONOCRATICA"``).
                ``inteiro_teor`` traz o texto inteiro, um
                parágrafo por linha, onde a API o entrega: nas decisões do
                Projudi (Turmas Recursais), do SAJ (Câmaras, até 2022) e nas
                monocráticas do PJe. Nos acórdãos do PJe, das Câmaras e das
                Turmas, sai ``None``, porque a API só traz o cabeçalho, a ementa
                e o acórdão; o relatório e o voto vêm por :meth:`baixar_acordaos`.
                ``ementa`` é o campo que a API chama assim: no Projudi e nas
                monocráticas do PJe, a decisão inteira; nos acórdãos do PJe, o
                cabeçalho, a ementa e o acórdão; no SAJ, só a ementa.
                ``hash`` é o código que :meth:`baixar_acordaos` recebe, calculado
                do texto; nas monocráticas do PJe, vem vazio.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjba = jus.scraper("tjba")
            >>> df = tjba.cjsg("dano moral", paginas=1,
            ...                data_publicacao_inicio="2024-01-01")
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa, paginas, **kwargs))

    def baixar_acordao(self, hash_decisao: str, diretorio: str | Path | None = None) -> str:
        """Baixa o inteiro teor de uma decisão da busca, no formato em que o portal o serve.

        É o arquivo do botão "Inteiro Teor": HTML nos acórdãos do PJe, com o
        relatório, o voto, a ementa e o acórdão; HTML, PDF ou DOC nas decisões
        do Projudi; PDF nas do SAJ. É gravado como veio. O HTML do Projudi pode
        estar em Windows-1252, sem o declarar; o texto sai, por exemplo, com
        ``juscraper.common.texto.html_para_texto``.

        Um pedido por documento, a ``sleep_time`` segundos ou mais do anterior.
        O arquivo que já está no destino volta sem pedido.

        Args:
            hash_decisao: Coluna ``hash`` do :meth:`cjsg`.
            diretorio: Pasta de destino; ``None`` usa :attr:`download_path`. O
                arquivo vai para ``<diretorio>/acordaos/<hash>``, com a extensão
                ``.html``, ``.pdf`` ou ``.doc``.

        Raises:
            EntradaInvalidaError: ``hash_decisao`` vazio, como nas monocráticas do PJe,
                ou fora da forma do portal; antes do pedido. Subclasse de
                ``ValueError``.
            DocumentoNaoEncontradoError: O portal não tem o documento (HTTP 404).
            PaginaInesperadaError: A resposta não é HTML, PDF nem DOC, ou é
                outra página; nada é gravado.

        Returns:
            Caminho do arquivo gravado.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjba = jus.scraper("tjba")
            >>> df = tjba.cjsg("dano moral", paginas=1, turmas_recursais=False)
            >>> caminho = tjba.baixar_acordao(df["hash"].iloc[0])
        """
        codigo = hash_da_linha(hash_decisao)
        pasta = Path(diretorio if diretorio is not None else self.download_path) / "acordaos"

        def pedir() -> tuple[bytes, str]:
            with self.intervalo_entre_pedidos.pedido(self.sleep_time):
                resposta = self._request_with_retry(
                    "GET",
                    f"{INTEIRO_TEOR_URL}{codigo}",
                    perfil=PERFIL_ACORDAO,
                    on_response=lambda resposta: conferir_encontrado(resposta, codigo),
                )
            return resposta.content, extensao_do_arquivo(resposta, codigo)

        return _core_download.baixar_com_extensao(pasta, codigo, EXTENSOES, pedir)

    def baixar_acordaos(
        self, cjsg: pd.DataFrame, diretorio: str | Path | None = None, *, retomada: str | Path | None = None
    ) -> pd.DataFrame:
        """Baixa o inteiro teor de cada linha da busca; ver :meth:`baixar_acordao`.

        Um pedido por linha, na ordem da tabela, salvo a linha cujo arquivo já
        está em ``diretorio``, como a que repete um ``hash`` já baixado. A falha
        de uma linha não interrompe o lote. As decisões que já trazem o texto em ``inteiro_teor`` dispensam
        o download; para só as outras, passe
        ``df[df["inteiro_teor"].isna()]``.

        Args:
            cjsg: Saída de :meth:`cjsg`, ou tabela com a coluna ``hash``.
            diretorio: Pasta de destino; ``None`` usa :attr:`download_path`.
            retomada: Pasta da coleta retomável: cada linha vai para ela assim
                que baixada, e repetir a chamada pede só as que faltam, que
                falharam por motivo passageiro ou cujo arquivo não está mais no
                caminho gravado.

        Raises:
            pydantic.ValidationError: ``cjsg`` que não é ``DataFrame``, ou
                ``diretorio`` ou ``retomada`` de tipo errado; nada é pedido.
            PastaRecusadaError: Pasta de ``retomada`` de outra tabela.

        Returns:
            As linhas da entrada com ``caminho_acordao`` (``None`` na falha) e
                ``motivo_falha``: ``entrada_invalida`` (também nas monocráticas
                do PJe, sem ``hash``), ``nao_encontrado``,
                ``resposta_inesperada`` ou um motivo de rede de
                :data:`~juscraper.core.failures.MOTIVOS_FALHA`, num
                ``UserWarning`` ao fim. O primeiro ``erro_de_gravacao``
                encerra o lote, e as linhas seguintes saem com ele, sem pedido.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjba = jus.scraper("tjba")
            >>> df = tjba.cjsg("dano moral", paginas=1, turmas_recursais=False)
            >>> df = tjba.baixar_acordaos(df, diretorio="tjba", retomada="tjba_acordaos")
        """
        inp = _schemas.InputBaixarAcordaosTJBA(cjsg=cjsg, diretorio=diretorio, retomada=retomada)
        return baixar_do_cjsg(self.baixar_acordao, inp, LOTE_ACORDAOS, Chamada("TJBA", "TJBAScraper.baixar_acordaos"))
