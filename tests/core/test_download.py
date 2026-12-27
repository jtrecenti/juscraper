"""Contratos do download de PDF comum (``juscraper.core.download``).

A checagem do cabeçalho roda sobre respostas reais dos três raspadores que
baixam PDF: o eSAJ (``getPDF.do`` do TJMS e a página de reCAPTCHA do TJAC), o
TSE (o PDF puro, o envelope ``multipart`` e as recusas em texto) e o STM (o
visualizador do eproc). As peças do TRF1 e do TRF3 entram como PDF real de
outro gerador.
"""
import ast
import functools
import pickle
from pathlib import Path
from typing import TypeGuard

import pytest
import requests

from juscraper.core.download import (
    INICIO_DO_PDF,
    MARCA_DO_CAS,
    MARCA_DO_RECAPTCHA,
    PAGINAS_NO_LUGAR_DO_PDF,
    RespostaSemPdfError,
    baixar_arquivo,
    baixar_com_extensao,
    gravar_arquivo,
    gravar_textos,
    mensagem_sem_pdf,
    pdf_ja_baixado,
    tem_cabecalho_pdf,
    temporario,
)
from juscraper.core.exceptions import TRECHO_DO_CORPO
from juscraper.core.failures import MOTIVO_ENTRADA_INVALIDA, MOTIVO_NAO_PDF, EntradaInvalidaError
from juscraper.courts._esaj import acordao as esaj_acordao
from juscraper.courts._esaj import pasta as esaj_pasta
from juscraper.courts._pje_api import download as pje_api
from juscraper.courts.stm import inteiro_teor as stm
from juscraper.courts.trf3.client import APLICACAO_1G
from juscraper.courts.tse import download as tse
from tests._ast_do_pacote import (
    achados_no_pacote,
    argumento_nomeado,
    arvores_do_pacote,
    nome_chamado,
    nome_de,
    nomes_em,
    nos_com_escopo,
    nos_da_arvore,
)
from tests._helpers import PDF_FALSO, load_sample_bytes, resposta_falsa
from tests._tooling import exigir_sem_sobra

PDFS_REAIS = [
    ("tjms", "sentenca/getpdf.pdf"),
    ("stj", "inteiro_teor/acordao.pdf"),
    ("stm", "inteiro_teor/pdf_eproc.pdf"),
    ("tse", "inteiro_teor/pdf_puro.bin"),
    ("trf1", "cpopg_pecas/documento.pdf"),
    ("trf3", "cpopg_pecas/documento.pdf"),
]
RESPOSTAS_SEM_PDF = [
    ("tjac", "acordao/getarquivo_recaptcha.html"),
    ("tjsp", "acordao/getarquivo_sem_caschecked.html"),
    ("tjms", "acordao/getarquivo_sem_caschecked.html"),
    ("stj", "inteiro_teor/nao_encontrado.txt"),
    ("stm", "inteiro_teor/documento_nao_encontrado.html"),
    ("tse", "inteiro_teor/codigo_inexistente.txt"),
    ("tse", "inteiro_teor/excesso_requisicoes.txt"),
]


@pytest.mark.parametrize(("sigla", "sample"), PDFS_REAIS)
def test_pdf_real_tem_o_cabecalho(sigla, sample):
    assert tem_cabecalho_pdf(load_sample_bytes(sigla, sample))


def test_pdf_real_dentro_do_envelope_do_tse_tem_o_cabecalho():
    envelope = load_sample_bytes("tse", "inteiro_teor/envelope_multipart.bin")

    assert not tem_cabecalho_pdf(envelope)
    assert tem_cabecalho_pdf(envelope, envelope.index(INICIO_DO_PDF))
    assert tse.extrair_pdf(envelope) is not None


@pytest.mark.parametrize(("sigla", "sample"), RESPOSTAS_SEM_PDF)
def test_resposta_real_sem_pdf_nao_tem_o_cabecalho(sigla, sample):
    assert not tem_cabecalho_pdf(load_sample_bytes(sigla, sample))


# As respostas reais de cada página de :data:`PAGINAS_NO_LUGAR_DO_PDF`, pela marca.
PAGINAS_CONHECIDAS = [
    (("tjsp", "acordao/getarquivo_sem_caschecked.html"), MARCA_DO_CAS),
    (("tjms", "acordao/getarquivo_sem_caschecked.html"), MARCA_DO_CAS),
    (("tjac", "acordao/getarquivo_recaptcha.html"), MARCA_DO_RECAPTCHA),
]


def _resposta(corpo: bytes, tipo: str = "text/html;charset=UTF-8") -> requests.Response:
    return resposta_falsa(corpo, headers={"Content-Type": tipo})


@pytest.mark.parametrize(
    ("sample", "marca"), PAGINAS_CONHECIDAS, ids=["/".join(sample) for sample, _ in PAGINAS_CONHECIDAS]
)
def test_mensagem_sem_pdf_diz_o_que_a_pagina_real_e(sample, marca):
    """A página do CAS não tem ``<title>`` e a do reCAPTCHA tem o título da busca: só a marca diz o que são."""
    assert mensagem_sem_pdf("getArquivo.do", _resposta(load_sample_bytes(*sample))) == (
        f"getArquivo.do respondeu 'text/html;charset=UTF-8' sem PDF: {PAGINAS_NO_LUGAR_DO_PDF[marca]}; "
        "nada foi gravado."
    )


def test_marca_de_pagina_conhecida_so_aparece_nela_entre_os_samples():
    """A marca está nas respostas reais da página e em nenhum outro sample (cabeçalho comum, página de processo).

    ``sajcas/verificarLogin.js``, que a página do CAS carrega, está no cabeçalho de
    toda página do eSAJ e não serve de marca.
    """
    raiz = Path(__file__).parents[1]
    achadas: set[tuple[tuple[str, str], bytes]] = set()
    for caminho in raiz.glob("*/samples/**/*"):
        if caminho.is_file():
            corpo = caminho.read_bytes()
            sigla, sample = caminho.relative_to(raiz).as_posix().split("/samples/", 1)
            achadas |= {((sigla, sample), marca) for marca in PAGINAS_NO_LUGAR_DO_PDF if marca in corpo}

    assert achadas == set(PAGINAS_CONHECIDAS)
    assert {marca for _, marca in PAGINAS_CONHECIDAS} == set(PAGINAS_NO_LUGAR_DO_PDF)


@pytest.mark.parametrize(
    ("corpo", "descricao"),
    [
        (b"<!-- Nodo 5 -->\n\n\n<html>\n<head>\n<meta charset=x>", "<html> <head> <meta charset=x>"),
        (b"<!-- a -->  <!-- b -->\n<html><body>Erro</body></html>", "<html><body>Erro</body></html>"),
        (b"<!-- Nodo 1 --><html><title>\n Arquivo  n\xc3\xa3o localizado </title>", "Arquivo não localizado"),
        (b"<title>Processo Judicial Eletr&ocirc;nico</title>", "Processo Judicial Eletrônico"),
        (
            b"<html><title> </title><body>Arquivo removido</body></html>",
            "<html><title> </title><body>Arquivo removido</body></html>",
        ),
        (b"Documento n\xe3o encontrado", "Documento não encontrado"),
        (b"x" * 500, "x" * TRECHO_DO_CORPO),
    ],
    ids=["comentario-sem-titulo", "dois-comentarios", "titulo", "entidade", "titulo-vazio", "latin1", "corte"],
)
def test_mensagem_sem_pdf_da_pagina_desconhecida_pula_os_comentarios_iniciais(corpo, descricao):
    assert mensagem_sem_pdf("getPDF.do", _resposta(corpo)) == (
        f"getPDF.do respondeu 'text/html;charset=UTF-8' sem PDF ({descricao!r}); nada foi gravado."
    )


@pytest.mark.parametrize("corpo", [b"", b"%PDF", b"%PD", b" %PDF-1.4", b"%pdf-1.4"])
def test_cabecalho_incompleto_ou_fora_do_inicio_nao_e_pdf(corpo):
    assert not tem_cabecalho_pdf(corpo)


def test_pdf_ja_baixado_le_so_o_cabecalho(tmp_path):
    destino = tmp_path / "a.pdf"
    assert not pdf_ja_baixado(destino)
    destino.write_bytes(PDF_FALSO)
    assert pdf_ja_baixado(destino)
    for quebrado in (b"", b"%PD", b"<html>erro</html>"):
        destino.write_bytes(quebrado)
        assert not pdf_ja_baixado(destino)
    assert not pdf_ja_baixado(tmp_path)


@pytest.mark.parametrize(("nome", "conteudo"), [("a.pdf", PDF_FALSO), ("a.html", b"<p>voto</p>")])
def test_baixar_arquivo_volta_o_do_destino_sem_pedir(tmp_path, nome, conteudo):
    destino = tmp_path / "inteiro_teor" / nome
    destino.parent.mkdir()
    destino.write_bytes(conteudo)

    def pedir():
        raise AssertionError("o arquivo já estava no destino")

    assert baixar_arquivo(destino, pedir) == str(destino)
    assert destino.read_bytes() == conteudo


@pytest.mark.parametrize(
    ("nome", "quebrado"),
    [("a.pdf", None), ("a.pdf", b""), ("a.pdf", b"<html>erro</html>"), ("a.html", None), ("a.html", b"")],
    ids=["pdf-ausente", "pdf-vazio", "pdf-html", "html-ausente", "html-vazio"],
)
def test_baixar_arquivo_pede_e_grava_quando_o_destino_nao_tem_o_arquivo(tmp_path, nome, quebrado):
    destino = tmp_path / "inteiro_teor" / nome
    if quebrado is not None:
        destino.parent.mkdir()
        destino.write_bytes(quebrado)
    pedidos = []

    def pedir():
        pedidos.append(destino)
        return PDF_FALSO

    assert baixar_arquivo(destino, pedir) == str(destino)
    assert pedidos == [destino]
    assert destino.read_bytes() == PDF_FALSO


@pytest.mark.parametrize("extensao", [".html", ".pdf"])
def test_baixar_com_extensao_acha_o_do_destino_sem_pedir(tmp_path, extensao):
    destino = tmp_path / f"1.2{extensao}"
    destino.write_bytes(PDF_FALSO)

    def pedir():
        raise AssertionError("o arquivo já estava no destino")

    assert baixar_com_extensao(tmp_path, "1.2", (".html", ".pdf"), pedir) == str(destino)


def test_baixar_com_extensao_grava_com_a_extensao_da_resposta(tmp_path):
    """O nome com pontos fica inteiro, e o arquivo quebrado de uma das extensões não conta como baixado."""
    pasta = tmp_path / "acordaos"
    pasta.mkdir()
    (pasta / "1.2.pdf").write_bytes(b"<html>erro</html>")

    caminho = baixar_com_extensao(pasta, "1.2", (".html", ".pdf"), lambda: (b"<p>voto</p>", ".html"))

    assert caminho == str(pasta / "1.2.html")
    assert (pasta / "1.2.html").read_bytes() == b"<p>voto</p>"


def test_gravar_arquivo_nao_deixa_temporario_quando_a_troca_falha(tmp_path, mocker):
    destino = tmp_path / "documentos" / "1.pdf"
    mocker.patch.object(Path, "replace", side_effect=OSError("disco cheio"))

    with pytest.raises(OSError, match="disco cheio"):
        gravar_arquivo(PDF_FALSO, destino)

    assert list(destino.parent.iterdir()) == []


@pytest.mark.parametrize(
    ("escrita", "gravar"),
    [
        ("write_bytes", lambda destino: gravar_arquivo(b"<html>", destino)),
        ("write_text", lambda destino: gravar_textos({destino: "<html>"})),
    ],
    ids=["gravar_arquivo", "gravar_textos"],
)
def test_interrupcao_no_meio_da_gravacao_apaga_o_temporario(tmp_path, mocker, escrita, gravar):
    """O Ctrl+C no meio da escrita não deixa o ``<nome>.tmp``, que a pasta da chamada do eSAJ contaria como página."""
    escrever = getattr(Path, escrita)

    def escrever_e_interromper(self, *args, **kwargs):
        escrever(self, *args, **kwargs)
        raise KeyboardInterrupt

    mocker.patch.object(Path, escrita, escrever_e_interromper)

    with pytest.raises(KeyboardInterrupt):
        gravar(tmp_path / "cjsg_00001.html")

    assert list(tmp_path.iterdir()) == []


def test_gravar_arquivo_substitui_o_destino(tmp_path):
    destino = tmp_path / "1.pdf"
    destino.write_bytes(b"velho")

    assert gravar_arquivo(PDF_FALSO, destino) == destino
    assert destino.read_bytes() == PDF_FALSO
    assert list(tmp_path.iterdir()) == [destino]


def test_temporario_acrescenta_ao_nome(tmp_path):
    """Destinos de mesmo radical têm temporários distintos; o nome com pontos (um CNJ) fica inteiro."""
    assert temporario(tmp_path / "a.parquet") != temporario(tmp_path / "a.json")
    assert temporario(tmp_path / "0001234-56.2024.8.26.0100").name == "0001234-56.2024.8.26.0100.tmp"


def test_gravar_textos_com_destinos_de_mesmo_radical(tmp_path):
    """Com a extensão trocada por ``.tmp``, os dois dividiam ``a.tmp``: um sumia, o outro ficava com o texto errado."""
    gravar_textos({tmp_path / "a.parquet": "tabela", tmp_path / "a.json": "registro"})

    assert (tmp_path / "a.parquet").read_text(encoding="utf-8") == "tabela"
    assert (tmp_path / "a.json").read_text(encoding="utf-8") == "registro"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.json", "a.parquet"]


#: Temporários fora de ``core/download.py`` que não são o do destino renomeado, com o motivo.
TEMPORARIOS_PROPRIOS = {
    "aggregators/_pdpj_sso/cache.py": "o token vai por mkstemp, que cria o temporário com permissão 0o600",
}


def test_temporario_so_pelo_helper():
    """Gravar por temporário renomeado passa por ``core.download.temporario`` (``gravar_arquivo``, ``gravar_textos``).

    O ``with_suffix(".tmp")`` à mão trocava a extensão: ``a.parquet`` e
    ``a.json`` dividiam o temporário, e o CNJ perdia o último segmento.
    Reprova o texto ``.tmp`` em qualquer outro módulo, salvo os de
    :data:`TEMPORARIOS_PROPRIOS`.
    """
    com_tmp = achados_no_pacote(lambda arvore: [
        no.lineno for no in nos_da_arvore(arvore)
        if isinstance(no, ast.Constant) and isinstance(no.value, str) and no.value.endswith(".tmp")
    ])
    com_tmp.pop("core/download.py", None)
    achados = [
        f"{rel}:{linha}" for rel, linhas in com_tmp.items() if rel not in TEMPORARIOS_PROPRIOS for linha in linhas
    ]
    assert achados == [], "use juscraper.core.download.gravar_arquivo / gravar_textos (ou temporario)"
    exigir_sem_sobra("TEMPORARIOS_PROPRIOS", TEMPORARIOS_PROPRIOS, com_tmp)


#: Gravações em disco fora de ``core/download.py`` que não passam pelo helper, por ``módulo::função``, com o motivo.
GRAVACOES_PROPRIAS = {
    "core/captcha.py::decifrar_captcha": "a imagem do captcha para o txtcaptcha, apagada depois; não é saída",
    "aggregators/_pdpj_sso/cache.py::salvar_credencial": "o token vai por mkstemp (0o600) e replace, atômico",
    "utils/cache_de_arquivos.py::_continuar": "o .parcial do download em pedaços, renomeado só depois de completo",
    "utils/pagination/pasta.py::travar_pasta": "a trava da pasta, aberta para o flock, em que nada se escreve",
}

#: ``modo`` de ``open`` que escreve: ``w`` (trunca), ``a`` (acrescenta), ``x`` (cria) e ``+`` (lê e escreve).
_LETRAS_DE_ESCRITA = frozenset("wax+")
_FLAGS_DE_ESCRITA = frozenset({"O_WRONLY", "O_RDWR", "O_CREAT", "O_APPEND", "O_TRUNC"})
#: Chamadas que sempre gravam: as do ``Path`` e o temporário com nome.
_GRAVAM_SEMPRE = frozenset({"write_text", "write_bytes", "NamedTemporaryFile"})
#: As do pandas, que gravam quando recebem o caminho (``to_csv()`` sem argumento devolve o texto).
_GRAVAM_COM_CAMINHO = frozenset({"to_csv", "to_parquet", "to_json", "to_excel", "to_pickle", "to_feather"})
#: As do ``shutil`` que copiam ou mudam arquivo; contam só como ``shutil.<nome>``, porque ``copy`` é também o do pandas.
_COPIAS_DO_SHUTIL = frozenset({"copy", "copy2", "copyfile", "copytree", "move"})


def _modo_de_open(chamada: ast.Call) -> ast.expr | None:
    """O modo de ``open(arq, modo)``, ``os.fdopen(fd, modo)`` ou ``Path.open(modo)``; ``None`` sem modo (leitura)."""
    if (modo := argumento_nomeado(chamada, "mode")) is not None:
        return modo
    posicao = 0 if isinstance(chamada.func, ast.Attribute) and chamada.func.attr == "open" else 1
    return chamada.args[posicao] if len(chamada.args) > posicao else None


def _escreve_em_disco(no: ast.AST) -> TypeGuard[ast.Call]:
    """Chamada que grava: de :data:`_GRAVAM_SEMPRE`, :data:`_GRAVAM_COM_CAMINHO` ou :data:`_COPIAS_DO_SHUTIL`.

    Ou ``open``/``fdopen``/``os.open`` com modo de escrita, ou com modo que a
    AST não lê; o ``os.open`` só é leitura com ``O_RDONLY`` escrito e sem
    flag de :data:`_FLAGS_DE_ESCRITA`.
    """
    if not isinstance(no, ast.Call):
        return False
    nome = nome_chamado(no)
    if nome in _GRAVAM_SEMPRE or (nome in _GRAVAM_COM_CAMINHO and (no.args or no.keywords)):
        return True
    modulo = nome_de(no.func.value) if isinstance(no.func, ast.Attribute) else None
    if modulo == "shutil":
        return nome in _COPIAS_DO_SHUTIL
    if modulo == "os" and nome == "open":
        flags = nomes_em(no.args[1]) if len(no.args) > 1 else set()
        return "O_RDONLY" not in flags or bool(flags & _FLAGS_DE_ESCRITA)
    modo = _modo_de_open(no) if nome in {"open", "fdopen"} else None
    if isinstance(modo, ast.Constant) and isinstance(modo.value, str):
        return bool(set(modo.value) & _LETRAS_DE_ESCRITA)
    return modo is not None


@functools.cache
def _gravacoes_do_pacote() -> dict[str, list[int]]:
    """``{"módulo::função": linhas}`` de cada chamada de :func:`_escreve_em_disco` no pacote."""
    gravacoes: dict[str, list[int]] = {}
    for rel, arvore in arvores_do_pacote().items():
        for escopo, no, _ in nos_com_escopo(arvore):
            if _escreve_em_disco(no):
                gravacoes.setdefault(f"{rel}::{escopo}", []).append(no.lineno)
    return gravacoes


def test_gravacao_em_disco_so_pelo_helper():
    """Todo arquivo que o pacote grava passa por ``gravar_arquivo`` ou ``gravar_textos`` (temporário renomeado).

    O ``write_text`` ou o ``open(..., "w")`` direto no destino deixa, numa
    queda no meio da escrita, o arquivo cortado com o nome final, que o
    parse lê como completo e a retomada toma por baixado (eram as páginas do
    ``cjsg`` e do ``cjpg`` do eSAJ, e o ``shutil.move`` entre discos dos PDFs
    do ``cpopg`` do TJSP). Reprova as chamadas de :func:`_escreve_em_disco`
    em qualquer função fora de ``core/download.py``, salvo as de
    :data:`GRAVACOES_PROPRIAS`.
    """
    achados = [
        f"{onde}:{linha}"
        for onde, linhas in _gravacoes_do_pacote().items()
        if not onde.startswith("core/download.py::") and onde not in GRAVACOES_PROPRIAS
        for linha in linhas
    ]
    assert achados == [], "grave por juscraper.core.download.gravar_arquivo / gravar_textos"


def test_gravacoes_proprias_ainda_gravam():
    """Cada exceção de :data:`GRAVACOES_PROPRIAS` ainda grava por conta própria; a que mudou sai da lista."""
    assert set(GRAVACOES_PROPRIAS) <= set(_gravacoes_do_pacote())


@pytest.mark.parametrize(
    ("trecho", "escreve"),
    [
        ('p.write_text("x")', True),
        ('p.write_bytes(b"x")', True),
        ('open(p, "w")', True),
        ('open(p, mode="ab")', True),
        ('p.open("x")', True),
        ('p.open("r+")', True),
        ("open(p, modo)", True),
        ('os.fdopen(fd, "w")', True),
        ("os.open(p, os.O_WRONLY | os.O_CREAT)", True),
        ("open(p)", False),
        ('open(p, "rb")', False),
        ('p.open(encoding="utf-8")', False),
        ("os.open(p, flags)", True),
        ("df.to_parquet(p)", True),
        ("shutil.move(a, b)", True),
        ('tempfile.NamedTemporaryFile(mode="wb")', True),
        ("os.open(p, os.O_RDONLY)", False),
        ("df.to_csv()", False),
        ("p.read_text()", False),
        ("tabela.copy()", False),
        ("copy.copy(self)", False),
        ("shutil.rmtree(p)", False),
    ],
)
def test_escreve_em_disco_le_o_modo(trecho, escreve):
    assert _escreve_em_disco(ast.parse(trecho, mode="eval").body) is escreve


@pytest.mark.parametrize(
    "erro",
    [
        esaj_pasta.DocumentoNaoPdfError("1", "x"),
        esaj_acordao.RespostaNaoPdfError("1", "x"),
        pje_api.PecaNaoPdfError("x"),
        stm.InteiroTeorIndisponivelError("https://x", "x"),
        tse.InteiroTeorIndisponivelError("1", "x"),
    ],
    ids=lambda erro: f"{type(erro).__module__.rsplit('.', 2)[-2]}.{type(erro).__name__}",
)
def test_resposta_sem_pdf_de_cada_raspador_tem_a_base_comum_e_o_mesmo_motivo(erro):
    with pytest.raises(type(erro)) as pelo_nome_antigo:
        raise erro
    with pytest.raises(RespostaSemPdfError):
        raise erro
    assert pelo_nome_antigo.value.motivo == MOTIVO_NAO_PDF


def test_limite_de_requisicoes_do_tse_fica_fora_da_base_sem_pdf():
    """A recusa passageira não é resposta sem PDF: ``except RespostaSemPdfError`` não a pega."""
    erro = tse.LimiteDeRequisicoesError("1", "x")
    assert not isinstance(erro, RespostaSemPdfError)
    assert not isinstance(erro, tse.InteiroTeorIndisponivelError)
    assert erro.motivo == "limite_de_requisicoes"
    copia = pickle.loads(pickle.dumps(erro))
    assert (type(copia), copia.codigo_decisao, str(copia)) == (type(erro), "1", "Decisão 1: x")


@pytest.mark.parametrize(
    "erro",
    [esaj_acordao.EntradaInvalidaError("x"), stm.EnderecoInvalidoError("x"), tse.CodigoInvalidoError("x")],
    ids=lambda erro: type(erro).__name__,
)
def test_entrada_invalida_de_cada_raspador_tem_a_base_comum_e_o_mesmo_motivo(erro):
    with pytest.raises(type(erro)) as pelo_nome_antigo:
        raise erro
    with pytest.raises(EntradaInvalidaError):
        raise erro
    assert isinstance(erro, ValueError)
    assert pelo_nome_antigo.value.motivo == MOTIVO_ENTRADA_INVALIDA


def test_tse_e_stm_levantam_a_base_comum_na_resposta_real_sem_pdf():
    resposta = _resposta(load_sample_bytes("stm", "inteiro_teor/documento_nao_encontrado.html"))
    with pytest.raises(RespostaSemPdfError, match="Documento não encontrado"):
        stm.pdf_da_resposta(resposta, "https://eproc2g.stm.jus.br/x")
    with pytest.raises(RespostaSemPdfError):
        tse.pdf_da_resposta(_resposta(load_sample_bytes("tse", "inteiro_teor/codigo_inexistente.txt")), "1")


@pytest.mark.parametrize(
    "rota",
    [
        lambda r: esaj_pasta.conteudo_pdf(r, "getPDF.do", functools.partial(esaj_pasta.DocumentoNaoPdfError, "1")),
        lambda r: stm.pdf_da_resposta(r, "https://eproc2g.stm.jus.br/x"),
        lambda r: tse.pdf_da_resposta(r, "1"),
        lambda r: pje_api.baixar_documento(lambda *_, **__: r, APLICACAO_1G, "123", "456"),
    ],
    ids=["esaj", "stm", "tse", "pje_api"],
)
def test_toda_rota_de_pdf_diz_o_que_a_pagina_conhecida_e(rota):
    """O diagnóstico de :data:`PAGINAS_NO_LUGAR_DO_PDF` vale para toda resposta sem PDF, não só a do eSAJ."""
    with pytest.raises(RespostaSemPdfError) as erro:
        rota(_resposta(load_sample_bytes("tjac", "acordao/getarquivo_recaptcha.html")))
    assert PAGINAS_NO_LUGAR_DO_PDF[MARCA_DO_RECAPTCHA] in str(erro.value)


def test_nenhum_raspador_confere_o_pdf_por_conta_propria():
    """Só ``tem_cabecalho_pdf`` lê o cabeçalho do PDF; uma constante ``b"%PDF..."`` em outro módulo é checagem própria.

    Sem a checagem única, cada raspador tinha o seu prefixo (``%PDF`` ou ``%PDF-``) e os seus erros.
    """
    achados = [
        f"{rel}:{no.lineno}"
        for rel, arvore in arvores_do_pacote().items()
        if rel != "core/download.py"
        for no in nos_da_arvore(arvore)
        if isinstance(no, ast.Constant) and isinstance(no.value, bytes) and no.value.startswith(b"%PDF")
    ]
    assert achados == [], "use juscraper.core.download.tem_cabecalho_pdf"


GRAVACOES_DE_ARQUIVO = {
    "core/download.py": "baixar_arquivo e baixar_com_extensao, que conferem o destino antes de pedir",
    "core/pecas.py": "baixar_pecas, que confere o destino (arquivo_ja_baixado) antes de pedir a peça",
    "courts/_esaj/acordao.py": (
        "baixar_acordao_por_processo, que confere o destino (pdf_ja_baixado) e só avisa do empate entre "
        "incidentes quando acabou de gravar"
    ),
    "aggregators/falcao/download.py": "as páginas JSON da coleta, conferidas pela retomada do Falcão",
    "courts/_esaj/download.py": "as páginas do cjsg, em pasta nova a cada chamada (pasta_da_chamada)",
    "courts/_esaj/cjpg_download.py": "o HTML de depuração da contagem que falha, na pasta do download",
    "courts/_esaj/cjpg_passadas.py": "as páginas de todas as passadas do cjpg, na pasta nova da chamada",
    "courts/_esaj/cpopg.py": "o PDF já baixado na pasta da chamada, levado para diretorio (_mover_documentos)",
    "courts/tjsp/eproc/coleta.py": "as respostas da busca do eproc, em pasta nova a cada chamada (pasta_da_chamada)",
    "courts/tjrr/download.py": (
        "o PDF da monocrática, com o sha256 no nome: o portal não dá código estável à decisão, e o token do PDF "
        "só sai na página da busca, por isso não há destino a conferir antes do pedido"
    ),
    "utils/processos_em_varios.py": "o registro dos lotes do repasse na pasta da retomada, e não um download",
}


def test_gravar_arquivo_so_onde_o_destino_e_conferido():
    """Quem chama ``gravar_arquivo`` confere antes se o destino já tem o arquivo, ou não grava download.

    O download que gravasse sem conferir pediria de novo, a cada chamada e a
    cada retomada, o que já está no disco (era o caso das peças do
    ``_pje_api`` e do ``_trf``). Documento novo passa por ``baixar_arquivo``,
    ``baixar_com_extensao`` ou ``core/pecas.py``; outro módulo entra em :data:`GRAVACOES_DE_ARQUIVO`
    com o motivo.
    """
    chamam = achados_no_pacote(lambda arvore: [
        no.lineno for no in nos_da_arvore(arvore) if isinstance(no, ast.Call) and nome_chamado(no) == "gravar_arquivo"
    ])
    achados = [
        f"{rel}:{linha}" for rel, linhas in chamam.items() if rel not in GRAVACOES_DE_ARQUIVO for linha in linhas
    ]
    assert achados == [], "use baixar_arquivo, baixar_com_extensao ou core.pecas.baixar_pecas"
    exigir_sem_sobra("GRAVACOES_DE_ARQUIVO", GRAVACOES_DE_ARQUIVO, chamam)
