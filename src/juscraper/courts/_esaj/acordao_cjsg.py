"""PDF da decisão, acórdão ou monocrática, pelo ``cd_acordao`` do cjsg do eSAJ, sem login nem captcha.

O link de inteiro teor da página do cjsg leva a
``cjsg/getArquivo.do?cdAcordao=...&cdForo=...``, e a linha do cjsg já traz os
dois códigos (``cd_acordao`` e ``cd_foro``): um pedido por acórdão, numa
sessão nova. Como o código é da própria decisão, não há escolha entre as do
processo. A linha de monocrática traz o código do mesmo jeito: em 24/12/2026, 15
de 15 no TJSP e no TJMS, julgadas em 2015, 2021 e 2026, deram o PDF com o número
do processo da linha (#1342).

No TJSP (sonda de 2026-11-19) e no TJMS (desde dezembro de 2026; sonda de
2026-12-16), essa URL redireciona para ``cjsg/jsp/verificarLoginArquivo.jsp``,
uma página que carrega ``sajcas/verificarLogin.js`` e, sem login no CAS, manda
por JavaScript para a mesma URL com ``casChecked=true``. Com esse parâmetro, o
PDF vem direto. O TJCE serve o PDF com ou sem ele (sonda de 2026-12-16). Por
isso o pedido leva ``casChecked=true`` em todo tribunal desta rota: é o
parâmetro com que o próprio eSAJ volta ao acesso anônimo.

No TJAC, TJAL e TJAM, a URL devolve a página de reCAPTCHA, com ou sem
``casChecked`` (sondas de 2026-11-28 e 2026-12-16); os três baixam o acórdão pela
movimentação do processo, em :mod:`.acordao`. Por isso a resposta só é gravada
quando começa por ``%PDF-``.
"""

from __future__ import annotations

import logging
import re
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

from juscraper.common.sob_demanda import modulo_sob_demanda, pd

from ...utils.lote import DownloadEmLote, baixar_do_cjsg
from ...utils.pagination._chamada import Chamada
from .base import EsajSearchScraper

if TYPE_CHECKING:
    from ...core import download as _core_download
    from . import acordao as _acordao
    from . import parse as _parse
    from . import pasta as _pasta
    from . import schemas as _schemas
else:
    _core_download = modulo_sob_demanda("juscraper.core.download")
    _acordao = modulo_sob_demanda("juscraper.courts._esaj.acordao")
    _parse = modulo_sob_demanda("juscraper.courts._esaj.parse")
    _pasta = modulo_sob_demanda("juscraper.courts._esaj.pasta")
    _schemas = modulo_sob_demanda("juscraper.courts._esaj.schemas")

logger = logging.getLogger("juscraper._esaj.acordao_cjsg")

_CODIGO = re.compile(r"[0-9]+")


_LOTE_ACORDAO_CJSG = DownloadEmLote(
    colunas=("cd_acordao", "cd_foro"), logger=logger, descricao="download(s) de acórdão"
)


class EsajAcordaoCjsgScraper(EsajSearchScraper):
    """Base eSAJ que baixa o PDF do acórdão pelo ``cd_acordao`` do cjsg; ver o docstring do módulo."""

    def baixar_acordao(
        self, cd_acordao: str | float, cd_foro: str | float, diretorio: str | Path | None = None
    ) -> str:
        """Baixa o PDF do inteiro teor da decisão de uma linha do cjsg, acórdão ou monocrática.

        Um pedido por acórdão, sem login e sem captcha. Devolve o PDF como o
        tribunal o publica; a extração de texto fica com quem usa a biblioteca.
        O PDF que já está no destino (o arquivo começa com ``%PDF-``) volta
        sem pedido; o arquivo que não começa assim (vazio, uma página HTML) é
        baixado outra vez.

        Args:
            cd_acordao: Coluna ``cd_acordao`` do cjsg; o ``float``
                inteiro da coluna lida de CSV também vale.
            cd_foro: Coluna ``cd_foro`` do cjsg, também como
                ``float`` inteiro.
            diretorio: Pasta de destino. Default
                :attr:`download_path`. O PDF vai para
                ``<diretorio>/acordaos/<cd_acordao>.pdf`` ou, na decisão de turma
                recursal, ``<cd_acordao>_<cd_foro>.pdf``: no TJSP, o mesmo
                ``cd_acordao`` é de decisões diferentes em foros diferentes.

        Raises:
            EntradaInvalidaError: Código vazio ou que não é só dígitos. Herda
                de ``ValueError``.
            DocumentoNaoPdfError: ``getArquivo.do`` respondeu sem ``%PDF-``
                (página "Arquivo não localizado", captcha ou desvio ao login); nada é
                gravado.

        Returns:
            Caminho do PDF gravado.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjms = jus.scraper("tjms")  # ou outro tribunal com esta rota
            >>> df = tjms.cjsg("dano moral", paginas=1)
            >>> caminho = tjms.baixar_acordao(df.cd_acordao[0], df.cd_foro[0])
        """
        acordao = _acordao.codigo_da_linha("cd_acordao", cd_acordao, _CODIGO, "cjsg")
        foro = _acordao.codigo_da_linha("cd_foro", cd_foro, _CODIGO, "cjsg")
        params = {"cdAcordao": acordao, "cdForo": foro, "casChecked": "true"}
        destino = Path(diretorio or self.download_path) / "acordaos" / f"{_parse.chave_da_decisao(acordao, foro)}.pdf"

        def pedir() -> bytes:
            resposta = self._get_espacado(f"{self.BASE_URL}cjsg/getArquivo.do", params=params)
            return _pasta.conteudo_pdf(resposta, "getArquivo.do", partial(_pasta.DocumentoNaoPdfError, acordao))

        return _core_download.baixar_arquivo(destino, pedir)

    def baixar_acordaos(
        self, cjsg: pd.DataFrame, diretorio: str | Path | None = None, *, retomada: str | Path | None = None
    ) -> pd.DataFrame:
        """Baixa o PDF da decisão de cada linha do cjsg, acórdão ou monocrática; ver :meth:`baixar_acordao`.

        Args:
            cjsg: Saída de ``cjsg``, ou qualquer tabela com as
                colunas ``cd_acordao`` e ``cd_foro``.
            diretorio: Pasta de destino. Default :attr:`download_path`.
            retomada: Pasta da coleta retomável. Com ela, cada linha vai para a
                pasta assim que baixada, e repetir a chamada com a mesma tabela e
                a mesma pasta baixa só as que faltam, que falharam por motivo
                passageiro, inclusive ``nao_pdf`` (a de ``entrada_invalida`` fica), ou
                cujo PDF não está mais no caminho gravado; a
                tabela devolvida é a da pasta, com índice novo. A pasta com
                outra tabela levanta ``PastaRecusadaError`` antes de qualquer
                pedido. Ver ``docs/api-conventions.md`` > "Coleta retomável".

        Raises:
            pydantic.ValidationError: ``cjsg`` que não é ``DataFrame``, ou
                ``diretorio`` ou ``retomada`` de tipo errado; nada é pedido.

        Returns:
            As linhas de entrada com ``caminho_acordao`` (``None`` quando
                falhou) e ``motivo_falha``. O motivo é ``entrada_invalida``,
                ``nao_pdf`` ou um motivo de rede de
                :data:`~juscraper.core.failures.MOTIVOS_FALHA`; as falhas saem
                também num único ``UserWarning`` ao fim. O primeiro
                ``bloqueio_anti_bot`` encerra o lote: as linhas seguintes saem
                com o mesmo motivo, sem pedido ao tribunal. O mesmo vale para
                o ``erro_de_gravacao``, do PDF que chegou e não pôde ser
                gravado (disco cheio, pasta sem permissão).

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjms = jus.scraper("tjms")  # ou outro tribunal com esta rota
            >>> cjsg = tjms.cjsg("dano moral", paginas=1)
            >>> cjsg = tjms.baixar_acordaos(cjsg, diretorio="acordaos")
        """
        inp = _schemas.InputBaixarAcordaosEsaj(cjsg=cjsg, diretorio=diretorio, retomada=retomada)
        chamada = Chamada(self.tribunal_name, f"{type(self).__name__}.baixar_acordaos")
        return baixar_do_cjsg(self.baixar_acordao, inp, _LOTE_ACORDAO_CJSG, chamada)
