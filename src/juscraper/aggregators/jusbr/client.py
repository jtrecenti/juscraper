"""Cliente público do JusBR para a Plataforma Digital do Poder Judiciário."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Mapping
from functools import partial
from typing import Any, ClassVar, Literal

import requests

from juscraper.common.sob_demanda import pd

from ...common.cnj import clean_cnj, cnj_da_entrada, cnj_formatado, numero_de_processo_valido
from ...core.auth import validar_jwt
from ...core.failures import (
    COLUNA_MOTIVO_FALHA,
    MOTIVO_NAO_ENCONTRADO,
    MOTIVO_RESPOSTA_INESPERADA,
    STATUS_CONSULTA_FALHA,
    anotando_falhas_anteriores,
    avisar_falhas,
    avisar_linhas_puladas,
    capturar_falha_do_item,
    falha_de_processo,
    falhas_de_processos,
    motivo_de_varios_pedidos,
    rotulo_do_documento,
)
from ...core.http import STATUS_PASSAGEIROS, HTTPScraper, RequestPolicy
from ...utils.consulta_em_lote import LoteDeItens
from ...utils.lote import ColetaPorItem, LinhasDoItem, coletar_linhas_por_item, impressao_das_linhas
from ...utils.pagination import Chamada, impressao_dos_itens
from ...utils.params import validar_entrada
from .._pdpj_sso import CredencialPdpj, PdpjSsoMixin
from .._pdpj_sso.ausencia import motivo_do_documento
from .download import (
    USER_AGENT,
    fetch_document_binary,
    fetch_document_text,
    fetch_process_details,
    fetch_process_list,
)
from .linhas import (
    DocumentosDoProcesso,
    coluna_que_falta,
    documentos_por_processo,
    documentos_sem_pedido,
    falhas_do_download,
    linha_cpopg,
    linha_documento,
    linha_nao_encontrada,
    sem_detalhes,
    tabela_cpopg,
    tabela_cpopg_da_pasta,
    tabela_documentos,
)
from .parse import parse_process_details_response, parse_process_list_response, uuid_do_documento, uuid_do_href
from .schemas import InputAuthGovbrJusBR, InputAuthJusBR, InputCPOPGJusBR, InputDownloadDocumentsJusBR

logger = logging.getLogger(__name__)

# Descrição das falhas no aviso agregado e na nota do 401 de cada método.
_DESCRICAO_FALHAS_CPOPG = "consulta(s) de processo"
_DESCRICAO_FALHAS_DOCUMENTOS = "download(s) de documento"
_SINAL_PROCESSO_NAO_ENCONTRADO = (
    "a listagem respondeu 404 com a mensagem de que o processo não existe, ou sem nenhum processo"
)
_SINAL_DOCUMENTO_NAO_ENCONTRADO = "a API respondeu 404 com a mensagem de que não há registro do documento"


def _tentar(
    buscar: Callable[[], Any],
    descricao: str,
    falhas: list[str],
    motivo_de: Callable[[BaseException], str] | None = None,
) -> tuple[Any, str | None]:
    """Executa ``buscar``; na falha, devolve ``(None, motivo)`` com o motivo de ``motivo_de`` (``motivo_do_item``).

    O motivo entra em ``falhas`` com ``descricao``. O destino da falha é o de
    ``destino_da_falha`` (``juscraper.core.failures``).
    """
    with capturar_falha_do_item(motivo_de) as falha:
        return buscar(), None
    logger.warning("Falha em %s: %s", descricao, falha.motivo)
    falhas.append(f"{descricao}: {falha.motivo}")
    return None, falha.motivo


class JusbrScraper(PdpjSsoMixin, HTTPScraper):
    """Raspador para o JusBR (consulta unificada da PDPJ-CNJ).

    Este scraper interage com a API da Plataforma Digital do Poder Judiciário (PDPJ).
    """

    BASE_API_URL_V2 = "https://portaldeservicos.pdpj.jus.br/api/v2/processos/"
    BASE_API_URL_V1_DOCS = (
        "https://api-processo.data-lake.pdpj.jus.br/processo-api/api/v1/processos/"
    )

    # Schemas pydantic da API publica (``extra="forbid"``). Expostos como
    # atributos de classe — fonte da verdade dos parametros aceitos (mesmo
    # padrao do agregador irmao PDPJ).
    INPUT_AUTH = InputAuthJusBR
    INPUT_AUTH_GOVBR = InputAuthGovbrJusBR
    INPUT_CPOPG = InputCPOPGJusBR
    INPUT_DOWNLOAD_DOCUMENTS = InputDownloadDocumentsJusBR

    # ``JUSBR_JWT`` segue aceita porque o script de captura de fixtures ja a usa.
    NOMES_ENV_TOKEN = ("PDPJ_JWT", "JUSBR_JWT")

    # "listagem" serve à lista de processos e aos detalhes, que são JSON;
    # "documento", ao texto e ao binário, que são maiores e mais lentos. O
    # usuário ajusta qualquer campo com ``politica=`` no construtor.
    # O 401 é o da credencial de quem usa: sai CredencialRecusadaError, que propaga em todo laço.
    credencial_de_quem_usa: ClassVar[bool] = True
    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "listagem": RequestPolicy(
            timeout=15, retryable_statuses=STATUS_PASSAGEIROS, retry_on_timeout=True, expect_json=True,
        ),
        "documento": RequestPolicy(timeout=30, retryable_statuses=STATUS_PASSAGEIROS, retry_on_timeout=True),
    }

    def __init__(
        self,
        *,
        sleep_time: float = 0.5,
        token: str | None = None,
        politica: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> None:
        """Cria o raspador; com ``token=``, valida-o por :meth:`auth`.

        Args:
            sleep_time: Intervalo mínimo, em segundos, entre os pedidos de um
                processo e os do seguinte, e entre os de um documento e os do
                seguinte (o documento sem arquivo não faz pedido nem espera).
            token: JWT do SSO da PDPJ. ``None`` carrega a credencial de
                ``PDPJ_JWT``, de ``JUSBR_JWT`` ou do cache de :meth:`auth_govbr`;
                sem nenhuma, exige :meth:`auth` antes das consultas.
            politica: Ajustes por campo dos perfis ``"listagem"`` e
                ``"documento"``, como ``{"documento": {"timeout": 10}}``. Ver
                ``RequestPolicy`` em ``juscraper.core.http``.

        Raises:
            ValueError: Quando ``token`` é inválido ou está expirado, ou quando
                ``politica`` cita perfil ou campo desconhecido ou traz valor
                inválido (``max_retries`` que não é inteiro >= 1,
                ``base_backoff``, ``max_backoff`` ou ``max_retry_after`` que
                não é número positivo e finito, ``expect_json`` que não é
                ``bool``, ``timeout`` que não é ``None``, número positivo e
                finito nem o par ``(conexão, leitura)``).
        """
        super().__init__("jusbr", sleep_time=sleep_time, politica=politica)
        self.token: str | None = None
        if token is not None:
            self.auth(token)
        else:
            self._carregar_credencial_padrao()

    def _configure_session(self, session: requests.Session) -> None:
        # PDPJ rejeita User-Agent não-browser; sobrescreve o default do
        # HTTPScraper (``juscraper/<version>``) por uma string Chrome/Edg.
        session.headers.update({'user-agent': USER_AGENT})

    def auth(self, token: str, **kwargs: Any) -> bool:
        """Define o token JWT para autenticação e o decodifica para verificação.

        A decodificação não confere a assinatura: só o formato e a validade.
        Um token recusado não muda o estado: o token anterior, se havia, continua
        em ``token`` e no header.

        Args:
            token: JWT da PDPJ, como o que ``auth_govbr()`` obtém ou o copiado
                do devtools do navegador logado no PJe.
            **kwargs: Nenhum parâmetro adicional é aceito.

        Returns:
            Sempre ``True``; token recusado levanta ``ValueError``.

        Raises:
            TypeError: Quando um kwarg desconhecido é passado (schema
                :class:`InputAuthJusBR`, ``extra="forbid"``).
            ValueError: Quando o token é inválido ou está expirado (ver
                :func:`juscraper.core.auth.validar_jwt`).

        Examples: Exemplo
            >>> import juscraper as jus
            >>> jusbr = jus.scraper("jusbr")
            >>> jusbr.auth("eyJhbGciOi...")
        """
        inp = validar_entrada(self.INPUT_AUTH, "JusbrScraper.auth()", {"token": token, **kwargs})
        token = inp.token
        claims = validar_jwt(token)
        # Só depois da validação: um ``auth()`` que falha mantém o token anterior.
        self._instalar_credencial(CredencialPdpj(token), salvar_renovacao=False)
        logger.info("Token JWT definido e decodificado com sucesso!")
        logger.debug("  Token decodificado com %d claims.", len(claims))
        return True

    def cpopg(self, id_cnj: str | Iterable[str], **kwargs: Any) -> pd.DataFrame:
        """Consulta processos pelo número CNJ (ou lista de números CNJ) via API nacional.

        Uma consulta que falha não interrompe o lote: a linha sai com
        ``status_consulta`` igual a ``STATUS_CONSULTA_FALHA`` (de
        ``juscraper.core.failures``) e o motivo na coluna
        ``motivo_falha`` (``http_<status>``, ``retry_esgotado_<status>``,
        ``timeout``, ``conexao`` ou ``json_invalido``). O CNJ que a listagem
        diz não existir (404 com "Processo informado não existe no ambiente
        consultado.") sai "Nao encontrado na lista inicial", com
        ``motivo_falha`` ``nao_encontrado``; o 404 sem essa mensagem e o dos
        detalhes são falha (``http_404``), que a ``retomada`` pede de novo.
        O item da listagem sem número sai ``resposta_inesperada``.
        O número inválido da coleção (sem 20 dígitos, com letras, a célula
        vazia) sai ``entrada_invalida``, sem pedido.

        O 403 na listagem sai ``http_403``, e o motivo não diz a causa. Em
        campo, ele apareceu junto de processo ausente do data lake da PDPJ,
        mas também pode ser negativa real de acesso. Este raspador não
        consulta a PDPJ para separar os dois casos; quem precisa separar cruza
        o resultado com :class:`~juscraper.aggregators.pdpj.client.PdpjScraper`,
        que marca o processo ausente com ``nao_encontrado``.

        Args:
            id_cnj: Número CNJ, com ou sem máscara, ou uma coleção deles
                (lista, tupla, a coluna de um DataFrame).
            **kwargs: [Filtros](../filtros.md#InputCPOPGJusBR) de
                :class:`InputCPOPGJusBR`. Com ``retomada``, cada CNJ vai para a
                pasta assim que consultado, e repetir a chamada com os mesmos
                CNJs e a mesma pasta consulta só o que falta ou falhou por
                motivo passageiro; a tabela devolvida é a da pasta.

        Returns:
            Uma linha por processo encontrado (ou por CNJ, quando a consulta
                falha ou não acha o processo), com ``processo_pesquisado`` na
                primeira coluna, ``status_consulta``, ``motivo_falha`` e os
                detalhes do processo. ``processo`` é o número pedido, no formato
                CNJ, e sai ``None`` na linha
                ``entrada_invalida`` da célula vazia. Sem nenhuma linha, um
                DataFrame vazio com ``processo`` e ``motivo_falha``, as colunas
                que toda linha traz.

        Raises:
            TypeError: Quando um kwarg desconhecido é passado (schema
                :class:`InputCPOPGJusBR`, ``extra="forbid"``).
            ValidationError: Quando ``id_cnj`` é um número solto inválido (sem
                20 dígitos, com letras, em branco).
            TypeError: Quando ``id_cnj`` não é número nem coleção (a tabela
                inteira, um dicionário).
            RuntimeError: Quando ``auth(token)`` não foi chamado antes.
            requests.HTTPError: Quando a API responde 401 (token ausente,
                expirado ou inválido). As linhas já obtidas se perdem, e as
                falhas anteriores vão numa nota do próprio erro (``__notes__``).
            ErroSsoPdpj: Quando o SSO do PJe recusa ou não consegue renovar o
                token no meio do lote. Propaga como o 401, com as falhas
                anteriores numa nota do erro. Com ``retomada``, o SSO fora do ar
                (``SsoPdpjIndisponivelError``) depois de um processo gravado sai
                como ``ColetaParcialError``, com a pasta em ``.resultado``.

        Avisos:
            ``UserWarning``: Quando pelo menos uma consulta falhou ou não achou o
            processo; um aviso por chamada, com a contagem e alguns exemplos.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> jusbr = jus.scraper("jusbr")
            >>> jusbr.auth_govbr()
            >>> df = jusbr.cpopg("0000000-00.0000.0.00.0000")
        """
        inp = validar_entrada(self.INPUT_CPOPG, "JusbrScraper.cpopg()", {"id_cnj": id_cnj, **kwargs})
        self._check_auth()

        falhas: list[str] = []
        with anotando_falhas_anteriores(falhas, _DESCRICAO_FALHAS_CPOPG):
            df = coletar_linhas_por_item(
                inp.id_cnj,
                ColetaPorItem(
                    LoteDeItens(
                        lambda cnj: LinhasDoItem.das_linhas(self._consultar_cnj(cnj, falhas)),
                        # O CNJ válido vai limpo, como em _consultar_cnj; o inválido (entrada_invalida), como veio.
                        lambda cnj, motivo: LinhasDoItem(
                            [linha_cpopg(cnj_da_entrada(cnj), STATUS_CONSULTA_FALHA, motivo)], motivo
                        ),
                        sleep_time=0,  # o intervalo é por CNJ, em _consultar_cnj
                        valido=numero_de_processo_valido,
                        # A consulta refeita sem nenhum detalhe não apaga os detalhes gravados do CNJ.
                        sem_dados=sem_detalhes,
                    ),
                    tabela_cpopg,
                    chamada=Chamada("JusBR", "cpopg"),
                    ordenar=tabela_cpopg_da_pasta,
                    # O CNJ sem pedido entra no aviso sem a pasta e na nota do 401, como a pasta o escreve.
                    anotar=lambda linhas: falhas.extend(falhas_de_processos(linhas, "processo")),
                ),
                inp=inp,
            )
        if inp.retomada is not None:
            falhas = falhas_de_processos(df, "processo")
        avisar_falhas(
            falhas, "JusbrScraper.cpopg", _DESCRICAO_FALHAS_CPOPG,
            sinal_nao_encontrado=_SINAL_PROCESSO_NAO_ENCONTRADO,
        )
        return df

    def _consultar_cnj(self, cnj_input: str, falhas: list[str]) -> list[dict[str, Any]]:
        """Consulta um CNJ: listagem e, para cada processo listado, os detalhes.

        Toda linha sai com ``motivo_falha``: ``None`` quando os detalhes vieram,
        ``nao_encontrado`` no CNJ que a listagem diz não existir ("Nao encontrado na lista inicial"),
        e o motivo quando a requisição falhou, com ``status_consulta`` igual a
        ``STATUS_CONSULTA_FALHA``. O 401 propaga. O número inválido da coleção
        não chega aqui: o laço comum o recusa (``valido=``).
        """
        cnj_cleaned = clean_cnj(cnj_input)

        logger.info("Consultando processo CNJ: %s", cnj_cleaned)
        # A listagem e os detalhes de um CNJ juntos, a ``sleep_time`` ou mais dos pedidos do CNJ anterior.
        with self.intervalo_entre_pedidos.pedido(self.sleep_time):
            return self._linhas_do_cnj(cnj_cleaned, falhas)

    def _linhas_do_cnj(self, cnj_cleaned: str, falhas: list[str]) -> list[dict[str, Any]]:
        """As linhas de :meth:`_consultar_cnj` para o CNJ válido: a listagem e os detalhes de cada processo dela."""
        raw_list_data, motivo = _tentar(
            partial(fetch_process_list, self._request_with_retry, cnj_cleaned, self.BASE_API_URL_V2),
            f"processo {cnj_formatado(cnj_cleaned)}, listagem", falhas,
        )
        if motivo is not None:
            return [linha_cpopg(cnj_cleaned, STATUS_CONSULTA_FALHA, motivo)]

        processos_content = parse_process_list_response(raw_list_data)
        if not processos_content:
            falhas.append(falha_de_processo(cnj_formatado(cnj_cleaned), MOTIVO_NAO_ENCONTRADO))
            return [linha_nao_encontrada(cnj_cleaned)]

        linhas: list[dict[str, Any]] = []
        for processo_item in processos_content:
            numero_processo_oficial = processo_item.get('numeroProcesso')
            if not numero_processo_oficial:
                logger.warning(
                    "Item de processo sem 'numeroProcesso' para CNJ %s. Item: %s",
                    cnj_cleaned, processo_item
                )
                falhas.append(falha_de_processo(cnj_formatado(cnj_cleaned), MOTIVO_RESPOSTA_INESPERADA))
                linhas.append(linha_cpopg(cnj_cleaned, STATUS_CONSULTA_FALHA, MOTIVO_RESPOSTA_INESPERADA))
                continue
            raw_details_data, motivo = _tentar(
                partial(
                    fetch_process_details, self._request_with_retry, numero_processo_oficial, self.BASE_API_URL_V2
                ),
                f"processo {cnj_formatado(numero_processo_oficial)}, detalhes", falhas,
            )
            if motivo is not None:
                linhas.append(linha_cpopg(
                    cnj_cleaned, STATUS_CONSULTA_FALHA, motivo, numeroProcessoOficial=numero_processo_oficial,
                ))
                continue
            parsed_details = parse_process_details_response(raw_details_data, cnj_cleaned)
            linhas.append({**parsed_details, COLUNA_MOTIVO_FALHA: None})
        return linhas

    def _baixar_conteudo(
        self, conteudo: Literal['texto', 'binario'], numero_processo: str, href: object, falhas: list[str],
    ) -> tuple[Any, str | None]:
        """Baixa o ``conteudo`` (``"texto"`` ou ``"binario"``) do uuid do ``href``; sem uuid, ``(None, None)``.

        Na falha, ``(None, motivo)``, e o motivo entra em ``falhas`` (:func:`_tentar`).
        """
        uuid = uuid_do_href(href)
        if not uuid:
            return None, None
        fetch, base_url = (
            (fetch_document_text, self.BASE_API_URL_V1_DOCS) if conteudo == 'texto'
            else (fetch_document_binary, self.BASE_API_URL_V2)
        )
        baixado, motivo = _tentar(
            partial(fetch, self._request_with_retry, clean_cnj(numero_processo), uuid, base_url),
            f"{rotulo_do_documento(cnj_formatado(numero_processo), uuid)}, {conteudo}", falhas,
            motivo_do_documento,
        )
        if baixado == '':
            logger.warning("Texto vazio no doc UUID %s (processo %s).", uuid, numero_processo)
        return baixado, motivo

    def _process_single_document(
        self,
        document_metadata: dict[str, Any],
        numero_processo: str,
        falhas: list[str],
        *,
        com_binario: bool,
    ) -> dict[str, Any]:
        """A linha de um documento com uuid (``documentos_da_linha``), com o texto e, a pedido, o binário baixados.

        O texto e o binário são pedidos de forma independente, e o motivo é o de
        ``motivo_de_varios_pedidos``. As duas falhas entram em ``falhas``, e o
        ``None`` de cada conteúdo diz qual faltou.
        """
        if not document_metadata.get('arquivo'):
            # A API omite ``arquivo`` na peça sem conteúdo no data lake e
            # responde 404 ao pedido de texto dela: o metadado já diz que não
            # há o que baixar, e a requisição só produziria uma falha falsa.
            logger.debug("Documento sem arquivo no processo %s; sem download.", numero_processo)
            return linha_documento(document_metadata, numero_processo)
        # O texto e o binário juntos, a ``sleep_time`` ou mais dos pedidos do documento anterior.
        with self.intervalo_entre_pedidos.pedido(self.sleep_time):
            raw_text, motivo_texto = self._baixar_conteudo(
                'texto', numero_processo, document_metadata.get('hrefTexto'), falhas,
            )
            raw_binary, motivo_binario = self._baixar_conteudo(
                'binario', numero_processo, document_metadata.get('hrefBinario'), falhas,
            ) if com_binario else (None, None)
        return linha_documento(
            document_metadata, numero_processo, raw_text=raw_text, raw_binary=raw_binary,
            motivo=motivo_de_varios_pedidos(motivo_texto, motivo_binario),
        )

    def download_documents(
        self,
        base_df: pd.DataFrame,
        max_docs_per_process: int | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Baixa e limpa os documentos dos processos de um DataFrame.

        Vêm os documentos de todas as tramitações do processo (o 1º grau, o recurso), com a sigla do
        grau na coluna ``grau`` (``"G1"``, ``"G2"``). Os da tramitação atual, em geral a do grau mais alto, vêm
        primeiro. Cada identificador sai uma vez, mas a peça do 1º grau que subiu com o recurso tem outro
        identificador no 2º e sai nos dois; para contar peças, filtre um ``grau``.

        De cada documento vem o texto que a API extraiu dele. O arquivo original (em geral, o PDF)
        só vem com ``with_binary=True``, porque é um pedido a mais por documento; sem ele, a coluna
        ``_raw_binary_api`` sai ``None``, e a peça que só tem o arquivo (sem ``hrefTexto``) sai sem conteúdo.

        O limite é aplicado ao ``numeroProcesso`` em todo o DataFrame, inclusive
        quando o mesmo processo aparece em mais de uma linha, e soma as tramitações:
        com um limite baixo, podem vir só os documentos da atual.

        Um download que falha não interrompe o lote: o conteúdo sai ``None`` e a
        coluna ``motivo_falha`` traz o motivo, o do texto quando o texto falha,
        senão o do binário pedido. O ``UserWarning`` agregado cita as duas falhas.

        O documento que a API diz não existir (404 com "Não foram encontrados
        registros") sai ``nao_encontrado``, e o de id fora do formato (400 com
        "Filtro Id do Documento inválido"), ``entrada_invalida``: a ``retomada``
        não pede nenhum dos dois de novo. Qualquer outro 404 ou 400 sai
        ``http_404`` ou ``http_400``. Se só um dos dois conteúdos sai com motivo
        definitivo e o outro falha por motivo passageiro, a coluna traz
        o passageiro, para a ``retomada`` pedir o processo de novo.

        A peça sem ``arquivo`` no metadado não tem conteúdo no data lake, e a
        API responde 404 ao pedido de texto dela. Ela sai com os metadados,
        ``texto`` e respostas brutas ``None`` e ``motivo_falha`` ``None``, sem
        requisição e fora do aviso: o metadado já diz por que não há texto.

        Args:
            base_df: Processos com as colunas ``numeroProcesso``
                e ``detalhes``, como retornados por :meth:`cpopg`.
            max_docs_per_process: Limite de documentos por processo.
                ``None`` baixa todos; ``0`` não faz downloads. Default ``None``.
            **kwargs: [Filtros](../filtros.md#InputDownloadDocumentsJusBR) de
                :class:`InputDownloadDocumentsJusBR`. Com ``retomada``, cada
                processo, com os documentos dele, vai para a pasta assim que
                baixado, e repetir a chamada com a mesma tabela e a mesma pasta
                baixa só o que falta ou falhou por motivo passageiro; a tabela
                devolvida é a da pasta. Outra tabela, ou a dos mesmos processos
                com outros documentos, levanta ``PastaRecusadaError``, como a
                pasta da 0.7.0, que só tem os documentos da tramitação atual.

        Raises:
            TypeError: Quando um kwarg desconhecido é passado (schema
                :class:`InputDownloadDocumentsJusBR`, ``extra="forbid"``).
            ValidationError: Quando ``base_df`` não é um DataFrame ou
                ``max_docs_per_process`` é negativo.
            RuntimeError: Quando ``auth(token)`` não foi chamado antes.
            requests.HTTPError: Quando a API responde 401 (token ausente,
                expirado ou inválido). As linhas já baixadas se perdem, e as
                falhas anteriores vão numa nota do próprio erro (``__notes__``).
            ErroSsoPdpj: Quando o SSO do PJe recusa ou não consegue renovar o
                token no meio do lote. Propaga como o 401, com as falhas
                anteriores numa nota do erro. Com ``retomada``, o SSO fora do ar
                (``SsoPdpjIndisponivelError``) depois de um processo gravado sai
                como ``ColetaParcialError``, com a pasta em ``.resultado``.

        Avisos:
            ``UserWarning``: Quando pelo menos um download falhou; um aviso por
            chamada, emitido quando a coleta termina. Outro, antes do primeiro
            pedido, quando ``base_df`` tem linhas sem ``numeroProcesso`` ou sem
            ``detalhes`` (o processo não encontrado ou que falhou no :meth:`cpopg`),
            que são puladas.

        Returns:
            Uma linha por documento, com ``processo``, o ``numeroProcesso``
                da linha de ``base_df`` no formato CNJ, que a liga ao processo, ``grau``, metadados
                (id, tipo, data, URL), texto limpo, respostas brutas disponíveis e ``motivo_falha``. Sem
                documento a baixar, sai vazio com as colunas fixas da saída.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> jusbr = jus.scraper("jusbr")
            >>> jusbr.auth_govbr()
            >>> processos = jusbr.cpopg("0000000-00.0000.0.00.0000")
            >>> docs = jusbr.download_documents(processos, max_docs_per_process=5)
            >>> com_pdf = jusbr.download_documents(processos, with_binary=True)
        """
        inp = validar_entrada(
            self.INPUT_DOWNLOAD_DOCUMENTS,
            "JusbrScraper.download_documents()",
            {"base_df": base_df, "max_docs_per_process": max_docs_per_process, **kwargs},
        )
        base_df = inp.base_df
        max_docs_per_process = inp.max_docs_per_process
        self._check_auth()

        avisar_linhas_puladas(base_df, coluna_que_falta, "JusbrScraper.download_documents")
        logger.info("Iniciando download de documentos para %d processos...", len(base_df))

        falhas: list[str] = []

        def baixar(item: DocumentosDoProcesso) -> LinhasDoItem:
            return LinhasDoItem.das_linhas([
                self._process_single_document(metadado, numero_processo, falhas, com_binario=inp.with_binary)
                for numero_processo, metadado in item
            ])

        itens = documentos_por_processo(base_df, max_docs_per_process)
        with anotando_falhas_anteriores(falhas, _DESCRICAO_FALHAS_DOCUMENTOS):
            df = coletar_linhas_por_item(
                itens,
                ColetaPorItem(
                    LoteDeItens(
                        baixar,
                        lambda item, motivo: LinhasDoItem(documentos_sem_pedido(item, motivo), motivo),
                        sleep_time=0,  # o intervalo é por documento, em _process_single_document
                    ),
                    tabela_documentos,
                    chamada=Chamada("JusBR", "download_documents"),
                    identidade={
                        "processos": impressao_das_linhas(base_df, ("processo", "numeroProcesso")),
                        "documentos": impressao_dos_itens(
                            (clean_cnj(numero_processo), uuid_do_documento(metadado))
                            for item in itens for numero_processo, metadado in item
                        ),
                    },
                    ordenar=tabela_documentos,
                    anotar=lambda linhas: falhas.extend(falhas_do_download(linhas)),
                ),
                inp=inp,
            )
        if inp.retomada is not None:
            falhas = falhas_do_download(df)
        avisar_falhas(
            falhas, "JusbrScraper.download_documents", _DESCRICAO_FALHAS_DOCUMENTOS,
            sinal_nao_encontrado=_SINAL_DOCUMENTO_NAO_ENCONTRADO,
        )
        return df
