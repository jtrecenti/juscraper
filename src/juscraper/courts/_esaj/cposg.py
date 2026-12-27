"""Consulta de processos de segundo grau (``cposg``) do eSAJ, pelo número CNJ, e o ``vinculos`` dos dois graus.

:class:`EsajCposgScraper` dá o ``cposg``, o ``cposg_download`` e o ``cposg_parse`` aos tribunais eSAJ, sem login
nem captcha. O fluxo é o mesmo em todos: ``search.do`` com o número, que abre o processo, o modal de incidentes ou
a listagem; ``show.do`` de cada processo listado; e as movimentações, na própria página ou à parte, em
``carregarMovimentacoesAjax.do``. A rota muda com o tribunal (``CPOSG_PATH``).

O download está em :mod:`.cposg_download`, a leitura em :mod:`.cposg_parse`, os vínculos em :mod:`.vinculos_cposg`,
e o laço do lote, com as linhas de falha, em :mod:`.falhas_processo`.
"""
from __future__ import annotations

import shutil
from collections.abc import Callable, Iterable, Mapping
from functools import partial
from pathlib import Path
from typing import Any, ClassVar, Literal

from juscraper.common.sob_demanda import pd

from ...core.tabelas import juntar_tabelas
from ...schemas import InputVinculos
from ...utils.consulta_padrao import Padronizar
from ...utils.pagination import Retomada, recusar_diretorio_com_retomada, tabela_da_retomada
from ...utils.vinculos import avisar_falhas_dos_vinculos, coletar_nos_graus, tabela_de_vinculos
from .cpopg import EsajCpopgScraper
from .cposg_download import baixar_cposg
from .cposg_parse import cposg_parse_manager, linhas_do_processo, tabela_vazia
from .download import pasta_da_chamada
from .falhas_processo import (
    NaRetomada,
    arquivos_do_processo,
    avisar_falhas_da_pasta,
    avisar_falhas_de_processo,
    chave_do_registro,
    cnjs_unicos,
    motivos_da_pasta,
)
from .padrao import padronizar_cposg
from .retomada import ler_pasta_do_esaj
from .schemas import InputCPOPGDownloadEsaj, InputCPOSGEsaj
from .vinculos_cposg import NumeroAntigo, linhas_das_paginas_do_cposg
from .vinculos_parse import linhas_das_paginas_do_cpopg, vinculos_do_processo


class EsajCposgScraper(EsajCpopgScraper):
    """Base eSAJ com as consultas de processo dos dois graus: o ``cpopg`` e o ``cposg``.

    Attributes:
        NUMERO_ANTIGO: Como o tribunal escrevia o número antes do CNJ, para o :meth:`vinculos` reconhecer nele o
            processo pedido; ``None`` onde o formato não foi medido.
    """

    NUMERO_ANTIGO: ClassVar[NumeroAntigo | None] = None
    #: Leva a saída do ``cpopg`` e do ``cposg`` ao formato comum de ``jus.cpopg`` e ``jus.cposg``.
    PADRAO_DA_CONSULTA: ClassVar[Mapping[str, Padronizar]] = {
        **EsajCpopgScraper.PADRAO_DA_CONSULTA, "cposg": padronizar_cposg,
    }

    def cposg(self, id_cnj: str | Iterable[str], *, retomada: str | Path | None = None) -> pd.DataFrame:
        """Consulta processos de segundo grau pelo número CNJ.

        Baixa numa pasta nova de :attr:`download_path`
        (``cposg_composto/<data>_<sufixo>``) e, ao terminar, apaga só ela: o
        que um ``cposg_download`` anterior ou o usuário deixou ali não é lido
        nem apagado.

        Args:
            id_cnj: Número CNJ ou coleção deles, como no :meth:`cpopg`.
            retomada: Pasta da coleta retomável, como no :meth:`cpopg`.

        Raises:
            TypeError: Quando ``id_cnj`` não é texto nem coleção, ou é a
                tabela inteira, um dicionário ou ``bytes``.
            PastaRecusadaError: Quando ``retomada`` guarda outra busca, está
                corrompida, tem arquivos alheios ou é usada por outra
                execução, antes de qualquer pedido. Subclasse de ``ValueError``.
            ColetaParcialError: Com ``retomada``, quando a coleta para com
                processo gravado; ``.resultado`` traz a tabela da pasta.

        Returns:
            Uma linha por processo que a busca de cada número lista: a
                apelação e cada incidente dela (embargos de declaração,
                agravo interno) saem em linhas próprias, com o mesmo
                ``id_cnj``, o número pedido. ``cd_processo``, o código do
                processo no eSAJ, distingue as linhas; antes de um ``merge``
                pelo número, escolha a linha de cada um, pela ``classe``, por
                exemplo. Todo número pedido aparece, e só ele. ``processo`` é
                o número da página (``None`` na célula vazia), igual ao
                pedido salvo no incidente cujo cabeçalho não o traz e no
                recurso de número próprio. Vêm ainda os dados do processo
                (``data`` em ``date`` nas listas ``movimentacoes`` e
                ``decisoes``) e ``motivo_falha``: ``None`` no processo
                lido; no que falhou, os motivos do :meth:`cpopg`, em que
                ``nao_encontrado`` quer dizer que a consulta de 2º grau não
                mostra o número. As falhas saem num único ``UserWarning``. Com
                ``retomada``, a tabela da pasta, na ordem de ``id_cnj``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjal = jus.scraper("tjal")  # ou outro tribunal eSAJ, como o TJSP
            >>> df = tjal.cposg("0000000-00.0000.8.02.0001")
        """
        inp = InputCPOSGEsaj.model_validate({"id_cnj": id_cnj, "retomada": retomada})
        ids = inp.id_cnj
        if inp.retomada is not None:
            tabela = self.cposg_parse(self._cposg_na_retomada(inp))
            avisar_falhas_da_pasta(tabela, "processo", self._rotulo("cposg"), "Eles saem no DataFrame")
            return tabela
        # Lote vazio: nada foi pedido, e o parse da pasta sem processo levantaria.
        if not ids:
            return tabela_vazia()
        with pasta_da_chamada(self.download_path, "cposg_composto") as pasta:
            # Como no cpopg: o parse lê as falhas do download e avisa uma vez só.
            self._baixar_cposg(ids, str(pasta))
            result = cposg_parse_manager(str(pasta), metodo=self._rotulo("cposg"), pedidos=ids)
        shutil.rmtree(pasta)
        return result

    def cposg_download(
        self,
        id_cnj: str | Iterable[str],
        *,
        diretorio: str | Path | None = None,
        retomada: str | Path | None = None,
    ) -> dict[str, str] | str:
        """Baixa as páginas HTML do CPOSG.

        Args:
            id_cnj: Número CNJ ou coleção deles, como no :meth:`cpopg`.
            diretorio: Pasta desta chamada, no lugar de :attr:`download_path`.
                Não combina com ``retomada``.
            retomada: Como no :meth:`cposg`; cada processo vai para a pasta
                com as linhas do :meth:`cposg`, e não em HTML.

        Returns:
            ``{CNJ formatado: motivo_falha}`` dos processos que ficaram sem
                arquivo, com os motivos de :meth:`cposg`; vazio quando todos
                foram baixados. As falhas também saem num ``UserWarning`` e
                ficam gravadas na pasta, e :meth:`cposg_parse` as devolve no
                DataFrame. Com ``retomada``, a pasta dela, que
                :meth:`cposg_parse` lê.

        Raises:
            TypeError: Quando ``id_cnj`` não é texto nem coleção, ou é a
                tabela inteira, um dicionário ou ``bytes``.
            ValueError: Quando ``diretorio`` e ``retomada`` vêm juntos, antes de
                qualquer pedido.
        """
        inp = InputCPOSGEsaj.model_validate({"id_cnj": id_cnj, "retomada": retomada})
        if inp.retomada is not None:
            recusar_diretorio_com_retomada(diretorio, inp.retomada)
            # Os motivos saem do índice, sem ler a tabela: no cposg, são os das linhas dela.
            motivos: dict[str, str] = {}
            pasta = self._cposg_na_retomada(inp, motivos)
            avisar_falhas_de_processo(
                motivos, [], self._rotulo("cposg_download"), "Eles saem no DataFrame de cposg_parse",
            )
            return pasta
        falhas = self._baixar_cposg(inp.id_cnj, str(diretorio or self.download_path))
        avisar_falhas_de_processo(
            falhas, [], self._rotulo("cposg_download"),
            "Esses processos ficam sem arquivo; cposg_parse os devolve no DataFrame",
        )
        return falhas

    def _baixar_cposg(
        self, ids: list, pasta: str, *, na_retomada: NaRetomada | None = None, baixar_movimentacoes: bool = True,
    ) -> dict[str, str]:
        """Download do cposg sem o aviso, que fica com quem chama: ``cposg_download`` ou o parse do ``cposg``."""
        return baixar_cposg(self, ids, pasta, na_retomada=na_retomada, baixar_movimentacoes=baixar_movimentacoes)

    def _cposg_na_retomada(self, inp: InputCPOSGEsaj, motivos: dict[str, str] | None = None) -> str:
        """O lote do cposg com a pasta de ``inp.retomada`` (:meth:`_na_retomada`): a linha de cada processo.

        Em ``motivos``, quando dado, entram os de :func:`~juscraper.courts._esaj.falhas_processo.motivos_da_pasta`,
        lidos antes de a pasta fechar.
        """

        def baixar(raiz: str, retomada: Retomada | None) -> None:
            na_retomada = None if retomada is None else NaRetomada(retomada, linhas_do_processo)
            self._baixar_cposg(inp.id_cnj, raiz, na_retomada=na_retomada)
            if motivos is not None and retomada is not None:
                motivos.update(motivos_da_pasta(retomada, inp.id_cnj))

        return self._na_retomada(inp, self.download_path, "cposg", baixar)

    def cposg_parse(self, path: str | Path) -> pd.DataFrame:
        """Lê os arquivos HTML baixados por :meth:`cposg_download`.

        Com a coluna ``motivo_falha``, como no :meth:`cposg`: o arquivo que não
        pode ser lido e o processo que :meth:`cposg_download` não baixou nessa
        pasta saem numa linha com o motivo, e as falhas, num ``UserWarning``.
        A pasta de ``retomada`` se lê sem aviso, que sai no download.

        Args:
            path: Arquivo HTML de um processo, pasta do download (ou a
                subpasta ``cposg`` dela), ou a pasta de ``retomada``.

        Returns:
            Uma linha por arquivo, com ``processo``, ``id_cnj`` (o número da
                pasta do arquivo, ``None`` no arquivo fora dela),
                ``cd_processo`` (o código do nome do arquivo, ``None`` no
                arquivo com outro nome e na pasta de ``retomada`` gravada
                antes desta coluna), os dados do processo e
                ``motivo_falha``.

        Raises:
            FileNotFoundError: Quando ``path`` não existe.
            ValueError: Quando a pasta não tem arquivo de processo nem falha
                de download registrada, como no :meth:`cpopg_parse`.
        """
        return ler_pasta_do_esaj(
            path,
            lambda _: tabela_vazia(),
            lambda pasta: cposg_parse_manager(str(pasta), metodo=self._rotulo("cposg_parse")),
            tribunal=self.TRIBUNAL_NAME,
            metodo="cposg",
        ).reindex(columns=tabela_vazia().columns)  # a pasta gravada antes de uma coluna existir a traz vazia

    def vinculos(
        self,
        processos: str | Iterable[str],
        *,
        retomada: str | Path | None = None,
    ) -> pd.DataFrame:
        """Lista os processos ligados a cada número: recursos, cumprimentos de sentença, principal e apensos.

        Consulta cada número nos dois graus, e ``fonte`` diz de qual veio a
        linha: a página de 1º grau (``cpopg``) traz os cumprimentos de sentença
        e os incidentes; a de 2º grau (``cposg``), a apelação, que tem o mesmo
        número, o agravo de instrumento, que tem número próprio, e, a partir do
        agravo, o processo principal. Nada é inferido por partes ou assunto.
        Segue um nível só: os embargos de declaração de um agravo saem quando o
        número pedido é o do agravo. As movimentações não são baixadas.

        Args:
            processos: Número CNJ ou coleção deles, como no :meth:`cpopg`.
            retomada: Pasta da coleta retomável, como no :meth:`cpopg`, com uma
                subpasta por consulta, ``cpopg`` e ``cposg``: a chamada
                repetida consulta de novo só o grau que falhou.

        Raises:
            TypeError: Quando ``processos`` não é texto nem coleção, ou é a
                tabela inteira, um dicionário ou ``bytes``.
            pydantic.ValidationError: Quando o número solto é inválido, antes
                de qualquer pedido.
            PastaRecusadaError: Quando ``retomada`` guarda outra busca, está
                corrompida, tem arquivos alheios ou é usada por outra
                execução. Subclasse de ``ValueError``.
            ColetaParcialError: Com ``retomada``, quando o lote de um grau para
                com números sem consulta, ou, com ou sem ela, quando a segunda
                consulta para por um erro inesperado; ``.resultado`` traz as
                linhas dos dois graus já lidas.

        Returns:
            Uma linha por vínculo em cada ``fonte``, na ordem de ``processos``;
                a consulta sem vínculo sai numa linha só, e todo número pedido
                aparece nas duas. ``situacao`` é ``vinculado``;
                ``sem_vinculo``, quando a página declara que não há, o que
                vale só para a consulta de ``fonte`` (a de 1º grau pode dizer
                que não há recursos quando a de 2º traz o agravo); ou
                ``nao_informado``, quando a consulta não respondeu ou não tem o
                número (o motivo fica em ``motivo_falha``) ou a página não traz
                a seção. O número que só um dos graus tem sai no outro com
                ``nao_encontrado``: no ``cposg``, a consulta pública não mostra
                recurso, que pode não existir ou estar em segredo de justiça.
                ``sentido`` é o que o outro processo é para o pedido:
                ``derivado``, ``principal`` ou ``relacionado``, quando a página
                não diz qual é o principal. ``tipo`` é ``cumprimento``,
                ``recurso`` ou ``outro``, só pelo nome da classe.
                ``processo_vinculado`` é o número do outro processo: o mesmo do
                pedido na apelação; o antigo, sem o formato CNJ, quando a página
                de 2º grau só traz esse ("533.01.2009.010301-0"), que no TJAC,
                no TJAL, no TJAM e no TJCE pode ser o do próprio pedido; vazio no
                incidente numerado ("Embargos de Declaração Cível - 50000").
                O código do eSAJ em ``id_vinculado`` separa os processos de
                mesmo número. ``classe``, ``relacao`` (o lugar da página) e
                ``data`` (a do recebimento ou do apensamento) são os da página.
                O processo citado em mais de um lugar da mesma fonte sai uma
                vez; o citado nas duas, uma em cada. As falhas saem também num
                ``UserWarning``, menos o ``nao_encontrado`` num grau só.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjsp = jus.scraper("tjsp")
            >>> df = tjsp.vinculos("0016674-44.2023.8.26.0100")
            >>> df[["fonte", "situacao", "processo_vinculado", "classe"]]
        """
        inp = InputVinculos.model_validate({"processos": processos, "retomada": retomada})
        tabela = coletar_nos_graus(inp, self._vinculos_da_consulta)
        avisar_falhas_dos_vinculos(tabela, self._rotulo("vinculos"))
        return tabela

    def _vinculos_da_consulta(self, inp: InputVinculos, grau: str) -> pd.DataFrame:
        """A tabela do :meth:`vinculos` com o que a consulta de ``grau`` traz, sem o aviso das falhas."""
        return self._vinculos_do_cpopg(inp) if grau == "cpopg" else self._vinculos_do_cposg(inp)

    def _vinculos_do_cpopg(self, inp: InputVinculos) -> pd.DataFrame:
        """A tabela do :meth:`vinculos` com o que as páginas de 1º grau apontam, sem o aviso das falhas."""
        # Os vínculos estão na página do processo; as movimentações custariam pedidos a mais.
        consulta = InputCPOPGDownloadEsaj(id_cnj=inp.processos, baixar_movimentacoes=False)
        return self._vinculos_do_grau(
            inp, "cpopg", linhas_das_paginas_do_cpopg,
            lambda pasta, na_retomada: self._baixar_cpopg(consulta, pasta, na_retomada=na_retomada),
        )

    def _vinculos_do_grau(
        self,
        inp: InputVinculos,
        grau: Literal["cpopg", "cposg"],
        linhas_das_paginas: Callable[[list[Path], dict[str, Any]], list[dict[str, Any]]],
        baixar: Callable[[str, NaRetomada | None], dict[str, str]],
    ) -> pd.DataFrame:
        """A tabela dos vínculos de uma das consultas, com as páginas numa pasta da chamada, apagada ao fim.

        ``baixar(pasta, na_retomada)`` grava as páginas em ``<pasta>/<grau>`` e devolve os motivos dos números
        sem página, e ``linhas_das_paginas`` lê os vínculos das páginas de um
        número. Com ``inp.retomada``, a tabela é a da pasta dela.
        """
        ler = partial(
            vinculos_do_processo, tribunal=self.TRIBUNAL_NAME, fonte=grau, linhas_das_paginas=linhas_das_paginas,
        )
        if inp.retomada is not None:
            def baixar_na_pasta(raiz: str, retomada: Retomada | None) -> object:
                return baixar(raiz, None if retomada is None else NaRetomada(retomada, ler))

            return tabela_da_retomada(
                self._na_retomada(inp, self.download_path, "vinculos", baixar_na_pasta),
                lambda _: tabela_de_vinculos([]), tribunal=self.TRIBUNAL_NAME, metodo="vinculos",
            )
        if not inp.processos:
            return tabela_de_vinculos([])
        with pasta_da_chamada(self.download_path, "vinculos_composto") as pasta:
            falhas = baixar(str(pasta), None)
            tabelas = [
                ler(*arquivos_do_processo(pasta / grau, numero, falhas.get(chave_do_registro(numero))))
                for numero in cnjs_unicos(inp.processos)
            ]
        shutil.rmtree(pasta)
        return juntar_tabelas(tabelas, tabela_de_vinculos([]))

    def _vinculos_do_cposg(self, inp: InputVinculos) -> pd.DataFrame:
        """A tabela do :meth:`vinculos` com o que a consulta de 2º grau traz."""
        return self._vinculos_do_grau(
            inp, "cposg", partial(linhas_das_paginas_do_cposg, antigo=self.NUMERO_ANTIGO),
            lambda pasta, na_retomada: self._baixar_cposg(
                inp.processos, pasta, na_retomada=na_retomada, baixar_movimentacoes=False,
            ),
        )
