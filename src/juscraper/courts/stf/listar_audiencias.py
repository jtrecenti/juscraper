"""As audiências públicas do STF: a lista do portal e o download dos arquivos."""
from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING

from juscraper.common.sob_demanda import modulo_sob_demanda, pd
from juscraper.core.base import PastaDeDownloadMixin
from juscraper.utils.lote import DownloadEmLote, baixar_em_lote, rotulo_da_linha
from juscraper.utils.pagination._chamada import Chamada

from .portal import PortalSTFMixin

if TYPE_CHECKING:
    from juscraper.core import download as _core_download
    from juscraper.core import tabelas as _tabelas

    from . import audiencias as _audiencias
    from . import audiencias_schemas as _schemas
else:
    _core_download = modulo_sob_demanda("juscraper.core.download")
    _tabelas = modulo_sob_demanda("juscraper.core.tabelas")
    _audiencias = modulo_sob_demanda("juscraper.courts.stf.audiencias")
    _schemas = modulo_sob_demanda("juscraper.courts.stf.audiencias_schemas")

_LOTE = DownloadEmLote(
    origem="listar_audiencias",
    colunas=("url_documento",),
    coluna_caminho="caminho_documento",
    descricao="download(s) de documento de audiência",
    logger=logging.getLogger("juscraper.stf"),
    rotulo=lambda linha: rotulo_da_linha(linha, "url_documento", "documento", "titulo"),
)


class AudienciasSTFMixin(PortalSTFMixin, PastaDeDownloadMixin):
    """As audiências públicas do :class:`~juscraper.courts.stf.client.STFScraper`."""

    def _pagina_de_audiencias(self, pagina: int) -> str:
        resposta = self._pedir_ao_portal(
            _audiencias.AUDIENCIAS_URL, params={"tipo": "realizada", "pagina": str(pagina)}
        )
        return resposta.content.decode("utf-8", errors="replace")

    def listar_audiencias(self) -> pd.DataFrame:
        """Lista as audiências públicas do STF, desde a primeira, de 2007, com os arquivos de cada uma.

        A lista vem inteira, num pedido por página de 20 audiências: eram três
        em 27/12/2026, com 52 audiências.

        Raises:
            PaginaInesperadaError: O portal respondeu outra página.
            BotChallengeBlockedError: O portal recusou o pedido.

        Returns:
            Uma linha por documento, da audiência mais nova à mais antiga; a audiência
                sem documento sai numa linha com ``documento`` e ``url_documento`` vazios.
                ``numero``, ``titulo``, ``data_inicio``, ``data_fim`` (o período que o portal
                informa, que pode começar antes da audiência), ``ministro`` (quem a convocou),
                ``processos`` (como ``["ADI 4650"]``), ``incidentes`` (o número interno
                deles, que ``consultar_processos`` e ``listar_pecas`` aceitam) e ``descricao``, o texto
                da página, se repetem em cada documento. ``ministro`` e ``processos`` saem
                desse texto; o que ele não diz fica vazio.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> stf = jus.scraper("stf")
            >>> audiencias = stf.listar_audiencias()
            >>> transcricoes = audiencias[audiencias["documento"].str.contains("Transcri", na=False)]
        """
        _schemas.InputListarAudienciasSTF()
        primeira = self._pagina_de_audiencias(1)
        linhas = _audiencias.parse_audiencias(primeira)
        for pagina in range(2, _audiencias.parse_ultima_pagina(primeira) + 1):
            linhas += _audiencias.parse_audiencias(self._pagina_de_audiencias(pagina))
        return _audiencias.tabela_de_audiencias(linhas)

    def baixar_documento_audiencia(self, url_documento: str, diretorio: str | Path | None = None) -> str:
        """Baixa um documento de audiência pública, o de uma linha do :meth:`listar_audiencias`.

        O arquivo que já está no destino volta sem pedido.

        Args:
            url_documento: A coluna ``url_documento`` do :meth:`listar_audiencias`.
            diretorio: Pasta de destino; ``None`` usa :attr:`download_path`. O
                arquivo vai para ``<diretorio>/audiencias/``, em PDF ou, em alguns dos
                antigos, em DOCX.

        Raises:
            EntradaInvalidaError: Endereço que não é de documento de audiência,
                como a célula vazia; antes do pedido. Subclasse de ``ValueError``.
            DocumentoIndisponivelError: O STF respondeu sem o arquivo; nada é gravado.
            BotChallengeBlockedError: O portal recusou o pedido.

        Returns:
            Caminho do arquivo gravado.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> stf = jus.scraper("stf")
            >>> audiencias = stf.listar_audiencias()
            >>> caminho = stf.baixar_documento_audiencia(audiencias["url_documento"].dropna().iloc[0])
        """
        url, nome = _audiencias.endereco_e_nome(url_documento)
        return _core_download.baixar_com_extensao(
            Path(diretorio or self.download_path) / "audiencias",
            nome,
            _audiencias.EXTENSOES,
            lambda: _audiencias.arquivo_da_resposta(self._pedir_ao_portal(url, perfil="documento"), url),
        )

    def baixar_documentos_audiencias(
        self, audiencias: pd.DataFrame, diretorio: str | Path | None = None, *, retomada: str | Path | None = None
    ) -> pd.DataFrame:
        """Baixa o documento de cada linha do :meth:`listar_audiencias`; ver :meth:`baixar_documento_audiencia`.

        Baixa todas as linhas que recebe: filtre antes a tabela pelos
        documentos que quer. A falha de uma linha não interrompe o lote.

        Args:
            audiencias: Saída de :meth:`listar_audiencias`, inteira ou filtrada, ou tabela com a
                coluna ``url_documento``.
            diretorio: Pasta de destino; ``None`` usa :attr:`download_path`.
            retomada: Pasta da coleta retomável: repetir a chamada pede só as
                linhas que faltam, que falharam por motivo passageiro ou cujo
                arquivo não está mais no caminho gravado.

        Raises:
            pydantic.ValidationError: ``audiencias`` que não é ``DataFrame``, ou
                ``diretorio`` ou ``retomada`` de tipo errado; nada é pedido.
            PastaRecusadaError: Pasta de ``retomada`` de outra tabela.

        Returns:
            As linhas da entrada com ``caminho_documento`` (``None`` na falha) e
                ``motivo_falha``: ``entrada_invalida`` (linha sem ``url_documento``),
                ``nao_pdf`` (o STF respondeu sem o arquivo) ou um motivo de rede de
                :data:`~juscraper.core.failures.MOTIVOS_FALHA`, num ``UserWarning`` ao
                fim. O primeiro ``bloqueio_anti_bot`` ou ``erro_de_gravacao`` encerra o
                lote, e as linhas seguintes saem com ele, sem pedido.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> stf = jus.scraper("stf")
            >>> audiencias = stf.listar_audiencias()
            >>> da_adi = audiencias[audiencias["processos"].apply(lambda processos: "ADI 4650" in processos)]
            >>> da_adi = stf.baixar_documentos_audiencias(da_adi, diretorio="stf")
        """
        inp = _schemas.InputBaixarDocumentosAudienciasSTF(
            audiencias=audiencias, diretorio=diretorio, retomada=retomada
        )
        return baixar_em_lote(
            inp.audiencias,
            lambda linha: self.baixar_documento_audiencia(linha.url_documento, inp.diretorio),
            _LOTE,
            Chamada("STF", "STFScraper.baixar_documentos_audiencias"),
            inp=inp,
        )
