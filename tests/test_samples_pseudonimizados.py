"""Guarda dos dados pessoais nos samples: nenhum nome real de pessoa física volta.

O helper que pseudonimiza é ``tests/fixtures/capture/_pseudonimizar.py``.
Os samples das famílias (consulta processual, API do PDPJ e jurisprudência)
passam por ele de novo sem mudar nada; o sample fora delas está em
``SEM_PESSOAS``, com o motivo; o CPF completo e o PDF de processo não voltam a
nenhum sample.
"""

from __future__ import annotations

import base64
import json
import re
import time
from pathlib import Path

import pytest

from juscraper.courts.tse.download import extrair_pdf
from tests._samples import ler_sample, samples_em
from tests._tooling import exigir_sem_sobra
from tests.fixtures.capture._pseudonimizar import (
    FAMILIAS,
    MARCA_DO_PDF_FICTICIO,
    NOMES_FREQUENTES,
    Pseudonimizador,
    casa_com,
    familias_de,
    fica_no_sample,
    hash_do_nome,
    ler,
    neutro_json,
    nomes_antes_do_cpf,
    nomes_antes_do_registro,
    nomes_pelo_hash,
    nomes_pje_html,
    nomes_por_rotulo,
    nomes_reais,
    padrao_do_nome,
    pdf_de_processo,
    pdf_ficticio,
    preparar_jurisprudencia,
    pseudonimizar_lote,
    separar_base64,
    trocar_pdf,
    zerar_documentos,
    zerar_oab_sem_rotulo,
)

TESTS = Path(__file__).parent
SAMPLES = samples_em(TESTS, "*/samples/**/*")
COBERTOS = [caminho for caminho in SAMPLES if familias_de(caminho)]
PDFS = [caminho for caminho in SAMPLES if pdf_de_processo(caminho)]
SOLTOS = [caminho for caminho in SAMPLES if not familias_de(caminho) and not pdf_de_processo(caminho)]

# CPF completo (11 dígitos), fora as máscaras e os já zerados.
CPF_COMPLETO = re.compile(rb"(?<!\d)\d{3}\.\d{3}\.\d{3}-\d{2}(?!\d)")
_TEM_CPF_COMPLETO = re.compile(rb"\.\d{3}-\d{2}")

# Samples fora das famílias, que não citam pessoa física (ou só magistrados, que ficam).
SEM_PESSOAS = {
    "tests/datajud/samples/listar_processos/*.json": "o DataJud não publica as partes",
    "tests/stf/samples/collection/*.json": "só contagens",
    "tests/stf/samples/baixar_peca/*.html": "aviso de documento restrito",
    "tests/stf/samples/contar_decisoes/*.json": "só contagens",
    "tests/stf/samples/listar_facetas/*.json": "só contagens",
    "tests/stf/samples/listar_pecas/*.html": "títulos das peças e relator da ADI 3220, sem as partes",
    "tests/*/samples/*/README.md": "descrição dos samples",
    "tests/stm/samples/inteiro_teor/*.html": "página de documento não encontrado",
    "tests/stm/samples/modais/*.html": "notas, legislação e tesauro: magistrados e autores de doutrina",
    "tests/stm/samples/pautas/*.json": "processos da pauta, sem partes",
    "tests/stm/samples/sessoes/*": "sessões, com os ministros do quórum",
    "tests/tj[a-z][a-z]/samples/documentos/redirecionamentos.json": "endereços da pasta digital",
    "tests/tjrj/samples/inteiro_teor/*.html": "páginas de erro do gedcacheweb",
    "tests/tjmg/samples/*/*.png": "imagem do captcha",
    "tests/tjmg/samples/*/dwr_*.txt": "resposta do captcha e nomes das varas de uma comarca",
    "tests/tj[a-z][a-z]/samples/arvore/*.html": "árvores de classes, assuntos e varas",
    "tests/tj[a-z][a-z]/samples/pessoas/*.html": "listas de relatores e juízes do eSAJ, agentes públicos",
    "tests/tjgo/samples/inteiro_teor/*.html": "páginas de recusa e de erro do Projudi, sem dados de processo",
    "tests/tjgo/samples/cjsg/consulta_jurisprudencia.js": "script do formulário do Projudi, sem dados de processo",
    "tests/tse/samples/catalogos*/*.json": "catálogos de classes, normas e relatores",
    "tests/tse/samples/inteiro_teor/*.txt": "mensagens de erro do serviço",
}

NOME_REAL = "Joana Exemplar Teixeira"


def _id(caminho: Path) -> str:
    return caminho.relative_to(TESTS).as_posix()


@pytest.mark.parametrize("familia", FAMILIAS, ids=lambda familia: familia.nome)
def test_cada_familia_cobre_samples(familia) -> None:
    """O padrão de caminho de uma família que não casa com nada deixaria os samples dela sem guarda."""
    assert any(familia.cobre(caminho) for caminho in SAMPLES)


def test_todo_sample_tem_familia_ou_motivo() -> None:
    """Sample novo fora das famílias, dos PDFs de processo e de ``SEM_PESSOAS`` reprova: não teria guarda."""
    sem_guarda = [_id(caminho) for caminho in SOLTOS if not casa_com(caminho, SEM_PESSOAS)]
    assert sem_guarda == []


def test_cada_padrao_sem_pessoas_guarda_algum_sample() -> None:
    """O padrão que só casa com samples já cobertos por uma família ou pelos PDFs de processo sai da lista."""
    guardam = {padrao for padrao in SEM_PESSOAS for caminho in SOLTOS if casa_com(caminho, [padrao])}
    exigir_sem_sobra("SEM_PESSOAS", SEM_PESSOAS, guardam)


@pytest.mark.parametrize("caminho", COBERTOS, ids=_id)
def test_sample_das_familias_esta_pseudonimizado(caminho: Path) -> None:
    conteudo = ler_sample(caminho)
    # Passar de novo pelo helper não muda nada (o lote reprova o nome real que o extrator acha).
    assert pseudonimizar_lote({caminho: conteudo})[caminho] == conteudo, (
        f"rode: python -m tests.fixtures.capture._pseudonimizar {_id(caminho)}"
        " (se ele estiver com gzip, abra antes: python -m tests._samples --abrir)"
    )


def test_nenhum_sample_traz_cpf_completo() -> None:
    com_cpf = set()
    for caminho in SAMPLES:
        conteudo = ler_sample(caminho)
        if _TEM_CPF_COMPLETO.search(conteudo) is None:
            continue
        cpfs = {cpf for cpf in CPF_COMPLETO.findall(conteudo) if set(cpf) - set(b"09.-")}
        if cpfs:
            com_cpf.add(_id(caminho))
    assert sorted(com_cpf) == []


@pytest.mark.parametrize("caminho", PDFS, ids=_id)
def test_pdf_de_processo_e_o_ficticio(caminho: Path) -> None:
    conteudo = ler_sample(caminho)
    assert MARCA_DO_PDF_FICTICIO in conteudo
    # O inteiro teor do TSE vem dentro de um envelope multipart.
    assert extrair_pdf(conteudo) is not None


GRAVAM_DIRETO: dict[str, str] = {
    "_pseudonimizar.py": "é o próprio helper: o dump pseudonimiza e grava o arquivo",
}
"""Scripts de captura que gravam o arquivo sem passar pelo ``dump`` -> motivo."""
ESCRITA_DIRETA = re.compile(r"\.write_(?:bytes|text)\(|\bopen\([^)]*['\"][wa]b?['\"]")


def test_scripts_de_captura_gravam_pelo_dump() -> None:
    """Sample gravado fora do ``dump`` não passa pelo helper."""
    capture = TESTS / "fixtures" / "capture"
    escritas = {
        script.name: numeros
        for script in sorted(capture.glob("*.py"))
        if (numeros := [
            numero
            for numero, linha in enumerate(script.read_text(encoding="utf-8").splitlines(), start=1)
            if ESCRITA_DIRETA.search(linha)
        ])
    }
    diretos = [
        f"{nome}:{numero}" for nome, numeros in escritas.items() if nome not in GRAVAM_DIRETO for numero in numeros
    ]
    assert diretos == []
    exigir_sem_sobra("GRAVAM_DIRETO", GRAVAM_DIRETO, escritas)


# O nome já protegido que o nome real substitui na prova: o fictício e, nos samples do PDPJ,
# a marca que a fonte (ou a captura antiga do JusBR) pôs no campo do nome.
PROTEGIDOS = ("Parte Ficticia 1", "Advogado Ficticio 1", '"nome": "[REDIGIDO]"', '"nome":"REDACTED"')


def _sample_com_ficticio(familia) -> tuple[Path, bytes, str]:
    for caminho in COBERTOS:
        if familia.cobre(caminho):
            conteudo = ler_sample(caminho)
            for ficticio in PROTEGIDOS:
                if ficticio.encode() in conteudo:
                    return caminho, conteudo, ficticio
    pytest.fail(f"nenhum sample da família {familia.nome} traz um nome fictício")


@pytest.mark.parametrize("familia", FAMILIAS, ids=lambda familia: familia.nome)
def test_nome_real_de_volta_reprova(familia) -> None:
    """A guarda acima reprova o sample em que um nome real volta ao campo da parte."""
    caminho, conteudo, ficticio = _sample_com_ficticio(familia)
    real = re.sub(r"\[REDIGIDO\]|REDACTED|(?:Parte|Advogado) Ficticio?a? 1", NOME_REAL, ficticio)
    mutado = conteudo.replace(ficticio.encode(), real.encode())

    assert NOME_REAL in nomes_reais(caminho, mutado)
    assert pseudonimizar_lote({caminho: mutado})[caminho] != mutado


def test_nome_real_escondido_em_base64_reprova() -> None:
    """A guarda lê o HTML em Base64 das strings do JSON: o nome real que volta a ele também reprova."""
    caminho = TESTS / "tjrs" / "samples" / "cjsg" / "inteiro_teor_completo_acordao_eproc.json"
    separado = separar_base64(caminho, ler(ler_sample(caminho))[0])
    assert any(PROTEGIDOS[1] in embutido.texto for embutido in separado.embutidos)
    mutado = separado.juntar(
        embutido.recodificado(embutido.texto.replace(PROTEGIDOS[1], NOME_REAL)) for embutido in separado.embutidos
    ).encode()

    assert NOME_REAL.encode() not in mutado
    assert NOME_REAL in nomes_reais(caminho, mutado)
    pronto = pseudonimizar_lote({caminho: mutado})[caminho]
    assert pronto != mutado
    assert all(NOME_REAL not in embutido.texto for embutido in separar_base64(caminho, pronto.decode()).embutidos)


# Um sample de jurisprudência que não existe: a família vem do caminho.
_SAMPLE_COM_BASE64 = TESTS / "tjrs" / "samples" / "cjsg" / "base64_sintetico.json"


def _json_com_html(html: str, *, ementa: str, fim: str = "\r\n") -> bytes:
    documento = base64.b64encode(html.encode("latin-1")).decode("ascii") + fim
    dados = {"docs": [{"ementa": ementa, "documento_text": documento}]}
    return json.dumps(dados, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def test_html_em_base64_e_pseudonimizado_com_os_ficticios_do_json() -> None:
    """O nome no HTML em Base64 e no JSON vira o mesmo fictício; o HTML volta ao Base64 no encoding e com o fim."""
    html = (
        "<p>APELANTE: JOANA EXEMPLAR TEIXEIRA</p>"
        "<p>Ação de cobrança. Dr. Otavio Zanetti Quintela, OAB/RS 43.973</p>"
    )
    conteudo = _json_com_html(html, ementa="Recurso de Joana Exemplar Teixeira.")

    pronto = json.loads(pseudonimizar_lote({_SAMPLE_COM_BASE64: conteudo})[_SAMPLE_COM_BASE64])

    doc = pronto["docs"][0]
    assert doc["ementa"] == "Recurso de Parte Ficticia 1."
    assert doc["documento_text"].endswith("\r\n")
    assert base64.b64decode(doc["documento_text"]).decode("latin-1") == (
        "<p>APELANTE: Parte Ficticia 1</p><p>Ação de cobrança. Dr. Advogado Ficticio 1, OAB/RS 00.000</p>"
    )


@pytest.mark.parametrize(
    "documento",
    [
        pytest.param("Vistos.\r\nIntimem-se.", id="texto_puro"),
        pytest.param("Veranexo", id="base64_curto"),
        pytest.param(base64.b64encode(bytes(range(60))).decode(), id="base64_que_nao_da_html"),
        pytest.param(base64.b64encode(b"<\x01\x02" * 20).decode(), id="base64_binario_que_comeca_por_menor_que"),
        pytest.param(base64.b64encode(b"<p>APELANTE: JOANA EXEMPLAR</p>").decode()[:30] + "...", id="base64_cortado"),
    ],
)
def test_valor_que_nao_e_html_em_base64_fica_no_json(documento: str) -> None:
    texto = json.dumps({"documento_text": documento})

    assert separar_base64(_SAMPLE_COM_BASE64, texto).textos == [texto]


def test_html_em_base64_de_qualquer_campo_e_familia_e_lido() -> None:
    """O HTML em Base64 vale em qualquer string do JSON, também dentro de lista e em outra família."""
    html = "<p>Ação de cobrança. Dr. Otavio Zanetti Quintela, OAB/RS 43.973</p>"
    dados = {"itens": [{"anexos": [base64.b64encode(html.encode()).decode()]}]}
    caminho = TESTS / "pdpj" / "samples" / "documentos" / "base64_sintetico.json"
    conteudo = json.dumps(dados).encode()

    assert "Otavio Zanetti Quintela" in nomes_reais(caminho, conteudo)
    pronto = json.loads(pseudonimizar_lote({caminho: conteudo})[caminho])
    assert base64.b64decode(pronto["itens"][0]["anexos"][0]).decode() == (
        "<p>Ação de cobrança. Dr. Advogado Ficticio 1, OAB/RS 00.000</p>"
    )


@pytest.mark.parametrize(
    "documento",
    [
        pytest.param(base64.b64encode(b"<b>Ana Lima</b>").decode(), id="curto"),
        pytest.param(
            base64.b64encode(b"<p>" + b"Vistos. " * 40 + b"Ana Lima\x0bfim</p>").decode(), id="controle_no_meio"
        ),
        pytest.param(base64.b64encode(b"<p>Ana Lima</p>").decode().replace("=", "\\u003d"), id="igual_escapado"),
        pytest.param(base64.b64encode(b"<p>Ana Lima Exemplar</p>???").decode().replace("/", "\\/"), id="barra"),
    ],
)
def test_html_em_base64_em_outra_grafia_e_lido(documento: str) -> None:
    r"""O HTML curto, com um controle no meio e com os escapes do JSON (``\u003d``, ``\/``) também é decodificado."""
    texto = '\ufeff{"documento_text": "' + documento + '"}'

    (embutido,) = separar_base64(_SAMPLE_COM_BASE64, texto).embutidos
    assert "Ana Lima" in embutido.texto


def test_preparar_que_apaga_a_string_leva_o_html_embora() -> None:
    """O ``preparar`` que troca a string inteira (o ``texto`` das comunicações) leva junto a marca do HTML."""
    html = base64.b64encode(b"<p>Intimado Dr. Otavio Zanetti Quintela, OAB/RS 43.973</p>").decode()
    caminho = TESTS / "comunica_cnj" / "samples" / "comunicacoes" / "base64_sintetico.json"
    conteudo = json.dumps({"items": [{"texto": html, "outro": html}]}).encode()

    pronto = json.loads(pseudonimizar_lote({caminho: conteudo})[caminho])

    assert pronto["items"][0]["texto"].startswith("[texto omitido")
    assert base64.b64decode(pronto["items"][0]["outro"]).decode() == (
        "<p>Intimado Dr. Advogado Ficticio 1, OAB/RS 00.000</p>"
    )


def test_html_em_base64_sem_troca_volta_byte_a_byte() -> None:
    """Sem nome a trocar, o valor fica como estava, com as quebras de linha do Base64."""
    documento = base64.encodebytes(("<p>" + "Ação de cobrança. " * 20 + "</p>").encode("latin-1")).decode("ascii")
    texto = json.dumps({"documento_text": documento})

    separado = separar_base64(_SAMPLE_COM_BASE64, texto)

    (embutido,) = separado.embutidos
    assert embutido.encoding == "latin-1"
    assert json.loads(separado.moldura)  # os extratores e o texto neutro leem o JSON sem o Base64
    assert separado.juntar([embutido.recodificado(embutido.texto)]) == texto
    conteudo = texto.encode()
    assert pseudonimizar_lote({_SAMPLE_COM_BASE64: conteudo})[_SAMPLE_COM_BASE64] == conteudo


def test_troca_o_nome_em_toda_grafia() -> None:
    trocar = Pseudonimizador(["José da Conceição"], ["Maria Antônia Souza"])
    texto = "JOS&Eacute; DA CONCEI&Ccedil;&Atilde;O; Jose da Conceicao; Maria Ant\\u00f4nia Souza (OAB 123456/SP)"

    assert trocar(texto) == "Parte Ficticia 1; Parte Ficticia 1; Advogado Ficticio 1 (OAB 000000/SP)"


def test_nome_nao_troca_o_fim_de_outro_nome() -> None:
    assert Pseudonimizador(["Ana Silva"])("Joana Silva e Ana Silva") == "Joana Silva e Parte Ficticia 1"


def test_numeracao_continua_depois_dos_ficticios_do_lote() -> None:
    """No sample já pseudonimizado, o nome novo não repete um fictício que já está lá."""
    trocar = Pseudonimizador()
    trocar.continuar_depois_de("Parte Ficticia 2 e Advogado Ficticio 6")
    trocar.adicionar(["Joana Exemplar Teixeira"], ["Otavio Zanetti Quintela"])

    assert trocar("Joana Exemplar Teixeira; Otavio Zanetti Quintela") == "Parte Ficticia 3; Advogado Ficticio 7"


@pytest.mark.parametrize(
    ("texto", "nomes"),
    [
        ("nomeio o Dr. Otavio Z. Quintela, OAB/RJ 43.973, para a defesa dativa", ([], ["Otavio Z. Quintela"])),
        ("PROCURADORA-GERAL DO MUNICÍPIO: JOANA EXEMPLAR (OAB/PA Nº 18.678-B) APELADA", ([], ["JOANA EXEMPLAR"])),
        ("APELANTE: Parte Ficticia 9 (ADVOGADO OTAVIO QUINTELA – OAB/PA Nº 12.387)", ([], ["OTAVIO QUINTELA"])),
        ("subscrito pela médica Joana Exemplar Teixeira, CRM/DF 31.520, atesta", (["Joana Exemplar Teixeira"], [])),
        ("RELATÓRIO MÉDICO Dr. Otavio Quintela CRM-SP 85020", (["Otavio Quintela"], [])),
        ("sua médica assistente, Dra. Joana Exemplar (CRM 165553), afirma", (["Joana Exemplar"], [])),
        ("nomeio o Dr Otavio Quintela, OAB/RJ 43.973", ([], ["Otavio Quintela"])),
        ("subscrito pela Médica Joana Exemplar, CRM/DF 31.520", (["Joana Exemplar"], [])),
        ("Procuradora do Estado Joana Exemplar, OAB/PA 1234", ([], ["Joana Exemplar"])),
        ("<p>Nome</p><p>Joana Exemplar OAB/PA 1234</p>", ([], ["Joana Exemplar"])),
        ("Clínica São Lucas, CRM/PE 1234", ([], [])),
        # Só o prenome não basta: a troca levaria toda "Joana" do lote.
        ("ADVOGADA JOANA (OAB/PA 12.345)", ([], [])),
        # Sem o número, o conselho não é registro de ninguém.
        ("APROVADO NO EXAME DA ORDEM (OAB) E NO CONSELHO REGIONAL DE MEDICINA (CRM)", ([], [])),
        ("Advogado Ficticio 3 (OAB/PA Nº 00.000)", ([], [])),
        # A OAB sem rótulo entre parênteses, na lista de advogados do PJe da Justiça do Trabalho, um por parágrafo.
        (
            (
                "<p>Advogado(a)(s):</p><p>JOANA EXEMPLAR TEIXEIRA (RJ - 123456)</p>"
                "<p>OTAVIO ZANETTI QUINTELA (SP - 654321)</p>"
            ),
            ([], ["JOANA EXEMPLAR TEIXEIRA", "OTAVIO ZANETTI QUINTELA"]),
        ),
        (
            (
                "Advogado ( a )  ( s )  :\n\n  1 .   JOANA EXEMPLAR TEIXEIRA  ( SP  -  123456 )\n\n"
                "  2 .   OTAVIO QUINTELA  ( SP  -  65432 )\n\n  Id abc1234 :  A reclamante"
            ),
            ([], ["JOANA EXEMPLAR TEIXEIRA", "OTAVIO QUINTELA"]),
        ),
        # O número do processo entre parênteses não é OAB.
        ("Recurso não conhecido. (RR-1000-00.2021.5.16.0020, 2ª Turma, Relatora Rui Preto)", ([], [])),
    ],
)
def test_nome_antes_do_registro_profissional(texto: str, nomes: tuple[list[str], list[str]]) -> None:
    assert nomes_antes_do_registro(texto) == nomes


def test_sobra_do_nome_trocado_aparece_na_conferencia() -> None:
    trocar = Pseudonimizador(["Otavio Zanetti Quintela"])
    trocado = trocar("Autor: Otavio Zanetti Quintela. Certidão: intimado o Sr. Quintela.")

    assert trocar.sobras(trocado) == ["Quintela"]
    assert trocar.sobras(trocado, ignorar=["Quintela"]) == []


def test_palavra_do_nome_so_e_neutra_dentro_do_trecho_neutro() -> None:
    """A cidade da comarca que repete o sobrenome passa no foro e conta fora dele."""
    trocar = Pseudonimizador(["Rui Preto Moreira"])
    foro = "Foro de São José do Rio Preto"

    assert trocar.sobras(trocar(f"{foro}. Réu: Rui Preto Moreira."), neutros=[foro]) == []
    assert trocar.sobras(trocar(f"{foro}. Intimado o Sr. Preto."), neutros=[foro]) == ["Preto"]
    assert trocar.sobras(trocar("Foro de S&atilde;o Jos&eacute; do Rio Preto"), neutros=[foro]) == []


def test_magistrado_das_agregacoes_do_tjdft_e_neutro() -> None:
    """A lista de magistrados que o TJDFT manda junto com a página não é sobra do nome da parte."""
    pagina = {
        "agregacoes": {
            "relator": [{"nome": "ISABEL PINTO", "total": 1}],
            "revisor": [{"nome": "SELMA SAUERBRONN", "total": 1}],
        },
        "registros": [{"ementa": "AGRAVANTE: ISABEL RODRIGUES SAUERBRONN AGRAVADO: DISTRITO FEDERAL"}],
    }
    trocar = Pseudonimizador(["ISABEL RODRIGUES SAUERBRONN"])
    trocado = trocar(json.dumps(pagina))

    assert "ISABEL RODRIGUES" not in trocado
    assert trocar.sobras(trocado, neutros=neutro_json(trocado)) == []


def test_trecho_neutro_curto_nao_apaga_pedaco_de_sobrenome() -> None:
    """O " da " entre tags da ajuda do eSAJ não tira o "da" de "Almeida" da conferência."""
    trocar = Pseudonimizador(["Otavio Almeida"])

    assert trocar.sobras(trocar("Intimado o Sr. Almeida."), neutros=[" da ", "Almeida Junior Ltda"]) == ["Almeida"]


def test_zera_cpf_e_oab_mas_nao_a_mascara_nem_a_oab_ficticia() -> None:
    texto = "CPF 123.456.789-09, CPF nº 12345678909, OAB/SP 123.456, máscara 999.999.999-99, OAB 000001"

    assert zerar_documentos(texto) == (
        "CPF 000.000.000-00, CPF nº 00000000000, OAB/SP 000.000, máscara 999.999.999-99, OAB 000001"
    )


@pytest.mark.parametrize(
    ("registro", "zerado"),
    [
        ("(OAB 123/SP)", "(OAB 000/SP)"),
        ("OAB GO11125-A", "OAB GO00000-A"),
        ("OAB/PE nº 43.210", "OAB/PE nº 00.000"),
        ("OAB: MG 12.345", "OAB: MG 00.000"),
        ("OAB-SP 123.456", "OAB-SP 000.000"),
        ("OAB SP-123456", "OAB SP-000000"),
        ("OAB n&ordm; RO10338A", "OAB n&ordm; RO00000A"),
        ("OAB/PA Nº 11.809", "OAB/PA Nº 00.000"),
        ("OAB/RR N.º 846", "OAB/RR N.º 000"),
        ("OAB/SP N&ordm; 180.953", "OAB/SP N&ordm; 000.000"),
        ("OAB/SP N&deg; 46.688", "OAB/SP N&deg; 00.000"),
        ("OAB/PA n&#186; 29.825", "OAB/PA n&#186; 00.000"),
        ("OAB/PA N\\u00ba 17.492", "OAB/PA N\\u00ba 00.000"),
        ("OAB/PA&nbsp;Nº&nbsp;3.210", "OAB/PA&nbsp;Nº&nbsp;0.000"),
        ("OAB&#160;nº&#160;5.273", "OAB&#160;nº&#160;0.000"),
        ("OAB\\u00a0PA\\u00a012.387", "OAB\\u00a0PA\\u00a000.000"),
        ("OAB/PA N\\u00BA 17.492", "OAB/PA N\\u00BA 00.000"),
        ("OAB/PA n&#xba;&#xA0;29.825", "OAB/PA n&#xba;&#xA0;00.000"),
        ("OAB/PA sob o nº 12.345", "OAB/PA sob o nº 00.000"),
        ("OAB/PA: 12.345", "OAB/PA: 00.000"),
        ("OAB\\/SP 12.345", "OAB\\/SP 00.000"),
        ("Otavio Quintela (RJ - 123456)", "Otavio Quintela (RJ - 000000)"),
        ("( SP  -  65432 )", "( SP  -  00000 )"),
        ("(RS &#8211; 12.345-B)", "(RS &#8211; 00.000-B)"),
        ('"numero_oab": "70472-B"', '"numero_oab": "00000-B"'),
        ("médica Parte Ficticia 3, CRM/DF 31.520", "médica Parte Ficticia 3, CRM/DF 00.000"),
        ("Dr. Advogado Ficticio 1 CRM-SP 85020", "Dr. Advogado Ficticio 1 CRM-SP 00000"),
        ("<td>CRMMG12345</td>", "<td>CRMMG00000</td>"),
        ("(CRM 165553)", "(CRM 000000)"),
        ("CRMV-MS nº 1234", "CRMV-MS nº 0000"),
        ("COREN/SP 123.456", "COREN/SP 000.000"),
    ],
)
def test_zera_o_registro_profissional_em_cada_formato(registro: str, zerado: str) -> None:
    assert zerar_documentos(registro) == zerado


@pytest.mark.parametrize(
    ("cpf", "zerado"),
    [
        ("CPF Nº 12345678909", "CPF Nº 00000000000"),
        ("CPF N.º 12345678909", "CPF N.º 00000000000"),
        ("CPF n&#186; 12345678909", "CPF n&#186; 00000000000"),
        ("CPF:&nbsp;12345678909", "CPF:&nbsp;00000000000"),
        ("CPF\\u00a0n\\u00ba 12345678909", "CPF\\u00a0n\\u00ba 00000000000"),
        ("CPF/MF nº 12345678909", "CPF/MF nº 00000000000"),
        ("CPF - 12345678909", "CPF - 00000000000"),
        ("CPF: n&ordm; 12345678909", "CPF: n&ordm; 00000000000"),
        ("cpf nº 12345678909", "cpf nº 00000000000"),
    ],
)
def test_zera_o_cpf_sem_pontuacao_em_cada_formato(cpf: str, zerado: str) -> None:
    assert zerar_documentos(cpf) == zerado


@pytest.mark.parametrize("espaco", ["&nbsp;", "\xa0", " ", "&#160;"])
def test_sequencia_de_espacos_sem_numero_nao_trava(espaco: str) -> None:
    # Duas alternativas para o mesmo espaço faziam cada sequência que não fecha o padrão custar 2^n tentativas.
    texto = f"OAB{espaco * 30}x CPF{espaco * 30}x Fulana{espaco * 30}X"
    inicio = time.perf_counter()
    zerar_documentos(texto)
    re.search(padrao_do_nome("Fulana de Tal"), texto, flags=re.I)
    assert time.perf_counter() - inicio < 1


@pytest.mark.parametrize(
    "texto",
    [
        "OAB/PA Nota 12.345",
        "OAB/PA No dia 12.03.2020",
        "OAB Nacional 2024",
        "CROSS 2024",
        "art. 5º da CRF/88",
        "(RR-1000-00.2021.5.16.0020, 2ª Turma)",
        "julgado em (DF - 10.03.2020)",
    ],
)
def test_nao_zera_o_numero_que_nao_vem_logo_depois_do_n(texto: str) -> None:
    assert zerar_documentos(texto) == texto


@pytest.mark.parametrize(
    "nome",
    [
        "Fazenda Pública do Estado de São Paulo",
        "Ministério Público do Estado de Minas Gerais",
        "Banco do Brasil S/A",
        "Parte Ficticia 3",
    ],
)
def test_ente_empresa_e_ficticio_ficam(nome: str) -> None:
    assert fica_no_sample(nome)


# A firma individual leva o nome do dono e sai como a pessoa; "Sa" sem ponto é sobrenome,
# "SA" só marca empresa no nome de duas palavras; e "Edes" não é uma sequência de papéis ("e", "des").
@pytest.mark.parametrize(
    "nome", ["Joana Exemplar Teixeira", "Joana Exemplar Teixeira ME", "JOAO DE SA", "Joana Teixeira Sa", "Edes Prado"]
)
def test_pessoa_fisica_e_firma_individual_saem(nome: str) -> None:
    assert not fica_no_sample(nome)


def test_pdf_ficticio_guarda_o_cabecalho_do_original() -> None:
    original = b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n1 0 obj\n<< /Nome (Joana Exemplar Teixeira) >>\nendobj\n"

    pdf = pdf_ficticio(original)

    assert pdf.startswith(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
    assert MARCA_DO_PDF_FICTICIO in pdf
    assert b"Joana" not in pdf


def test_pdf_ficticio_aceita_cabecalho_com_cr_e_sem_linha_binaria() -> None:
    assert pdf_ficticio(b"%PDF-1.4\r%\xe2\xe3\xcf\xd3\r1 0 obj").startswith(b"%PDF-1.4\r%\xe2\xe3\xcf\xd3\r1 0 obj\n<<")
    assert pdf_ficticio(b"%PDF-1.4\n1 0 obj\n(Joana)").startswith(b"%PDF-1.4\n1 0 obj\n<<")


@pytest.mark.parametrize(
    ("texto", "partes", "representantes"),
    [
        (
            ("APELANTE: JOANA EXEMPLAR TEIXEIRA ADVOGADO: OTAVIO ZANETTI QUINTELA, RUI PRETO MOREIRA E EDES PRADO "
            "RELATOR: DES. FULANO"),
            ["JOANA EXEMPLAR TEIXEIRA"],
            ["OTAVIO ZANETTI QUINTELA", "RUI PRETO MOREIRA", "EDES PRADO"],
        ),
        ("Requerente: Joana Exemplar Teixeira Requerido: Banco do Brasil S/A", ["Joana Exemplar Teixeira"], []),
        (
            "RECTE.(S) : JOANA EXEMPLAR TEIXEIRA\nADV.(A/S) : OTAVIO QUINTELA - SP123456",
            ["JOANA EXEMPLAR TEIXEIRA"],
            ["OTAVIO QUINTELA"],
        ),
        ("Advogado do(a) APELANTE: OTAVIO QUINTELA - GO11125-A", [], ["OTAVIO QUINTELA"]),
        ("nos autos da ação que lhe move JOANA EXEMPLAR TEIXEIRA (autora/agravada),", ["JOANA EXEMPLAR TEIXEIRA"], []),
        (
            "ação de cobrança proposta por Joana Exemplar Teixeira em face de Banco Exemplo S.A.",
            ["Joana Exemplar Teixeira"],
            [],
        ),
        # Rótulo colado no nome, como o TJPI manda.
        ("APELANTE: JOANA EXEMPLAR TEIXEIRAAPELADO: BANCO EXEMPLO S.A", ["JOANA EXEMPLAR TEIXEIRA"], []),
        # O cabeçalho do acórdão do TJDFT, todo colado, sem dois-pontos; o ente e o magistrado ficam.
        (
            (
                "CÍVEL 0712044-55.2025.8.07.0004RECORRENTE(S)JOANA EXEMPLAR TEIXEIRARECORRIDO(S)RUI PRETO MOREIRA e "
                "DISTRITO FEDERALRelatoraJuiza EDES PRADO"
            ),
            ["JOANA EXEMPLAR TEIXEIRA", "RUI PRETO MOREIRA"],
            [],
        ),
        # A ementa em maiúsculas depois do rótulo e a empresa não são nome.
        ("REQUERIDO: ALEGAÇÃO DE AUSÊNCIA DE RESPONSABILIDADE CIVIL", [], []),
        ("RECORRIDO: TELEFONICA BRASIL S/A, ITAU UNIBANCO S A", [], []),
        ("0003APELANTE(S)AVF S.A.APELADO(S)SAUDE BRB - CAIXA DE ASSISTENCIARelatorDesembargador EDES PRADO", [], []),
        ("RECORRIDO: QUANTUM INDENIZATÓRIO - TERMO INICIAL DOS JUROS", [], []),
        # Sobrenome com fim de palavra de texto ("-MENTO") continua nome.
        ("AUTOR: JOANA EXEMPLAR DO NASCIMENTO RÉU: BANCO EXEMPLO S.A.", ["JOANA EXEMPLAR DO NASCIMENTO"], []),
        ("AUTOR: JOANA EXEMPLAR FALCAO RÉU: BANCO EXEMPLO S.A.", ["JOANA EXEMPLAR FALCAO"], []),
        ("REQUERENTE: JOANA EXEMPLAR DA CONCEIÇÃO RÉU: BANCO EXEMPLO S.A.", ["JOANA EXEMPLAR DA CONCEIÇÃO"], []),
        ("RECORRIDO: RUI PRETO ASSUMPCAO JUNIOR RELATOR: DES. FULANO", ["RUI PRETO ASSUMPCAO JUNIOR"], []),
        # A abreviação no começo da linha, sem dois-pontos (cabeçalho do ``legado`` do TJES); a empresa não é nome.
        ("1ª VARA CRIMINAL\n RECTE JOANA EXEMPLAR TEIXEIRA \n  Advogado", ["JOANA EXEMPLAR TEIXEIRA"], []),
        ("\n APTE DEPARTAMENTO ESTADUAL DE TRANSITO DETRAN \n", [], []),
        # No meio da linha, sem dois-pontos, a abreviação não é rótulo.
        ("o apte JOANA EXEMPLAR TEIXEIRA alega", [], []),
        # O "Des." abreviado encerra o trecho da parte.
        ("APELANTE: JOANA EXEMPLAR TEIXEIRA Des. Rui Preto Moreira", ["JOANA EXEMPLAR TEIXEIRA"], []),
        # Vários nomes, um por linha, depois do mesmo rótulo.
        (
            "Agravado(s): JOANA EXEMPLAR TEIXEIRA\nRUI PRETO MOREIRA\nVistos. 1. Recurso",
            ["JOANA EXEMPLAR TEIXEIRA", "RUI PRETO MOREIRA"],
            [],
        ),
        # Letra que vira duas em minúsculas: as posições do rótulo continuam as do texto.
        ("Origem: İzmir\nAPELANTE: JOANA EXEMPLAR TEIXEIRA", ["JOANA EXEMPLAR TEIXEIRA"], []),
        # O "ı" sem ponto, que o re.I casa com "i" e o lower não troca, no rótulo.
        ("Requerıdo: Joana Exemplar Teixeira", ["Joana Exemplar Teixeira"], []),
        # Travessão no lugar dos dois-pontos, no começo da linha (o SAJ antigo do TJRN); a empresa e "outro" ficam.
        (
            (
                "Agravante - EMPRESA EXEMPLO LTDA.\nAdvogado - Otavio Zanetti Quintela e outro\n"
                "Agravado - Joana Exemplar Teixeira\n  Apelante – Rui Preto Moreira\nRelator - Juiz Edes Prado"
            ),
            ["Joana Exemplar Teixeira", "Rui Preto Moreira"],
            ["Otavio Zanetti Quintela"],
        ),
        # No meio da linha, o travessão separa os tópicos da ementa; sem espaço, é o hífen da palavra.
        ("APELAÇÃO - RECURSO DO AUTOR - CULPA EXCLUSIVA DO CONSUMIDOR", [], []),
        ("Autor-Joana Exemplar Teixeira", [], []),
        # O travessão no fim da linha, com o nome na de baixo (a quebra do ``<br />``).
        ("Agravado -\nJoana Exemplar Teixeira", ["Joana Exemplar Teixeira"], []),
        # O papel sem dois-pontos na prosa do acórdão (TST, TJPA, TJCE), com o artigo depois; o ente e a empresa ficam.
        (
            (
                "em que é RECORRENTE MUNICIPIO DE EXEMPLO e é RECORRIDO JOANA EXEMPLAR TEIXEIRA, e é CUSTOS LEGIS "
                "MINISTÉRIO PÚBLICO DO TRABALHO."
            ),
            ["JOANA EXEMPLAR TEIXEIRA"],
            [],
        ),
        (
            "em que é Agravante\n\n EMPRESA EXEMPLO S.A.\n\n e são Agravados \n\n OUTRA LTDA. e RUI PRETO MOREIRA",
            ["RUI PRETO MOREIRA"],
            [],
        ),
        (
            "em que figuram como apelante EMPRESA EXEMPLO S.A. e como apelada Joana Exemplar Teixeira. ACORDAM os",
            ["Joana Exemplar Teixeira"],
            [],
        ),
        ("em que é agravante o ESTADO DO PARÁ e agravado RUI PRETO MOREIRA. ACORDAM", ["RUI PRETO MOREIRA"], []),
        (
            "em que figuram como recorrentes/recorridos o Ministério Público e Joana Exemplar Teixeira.",
            ["Joana Exemplar Teixeira"],
            [],
        ),
        (
            "em que figuram como Apelante EMPRESA EXEMPLO S.A., e como parte Apelada Joana Exemplar Teixeira, os",
            ["Joana Exemplar Teixeira"],
            [],
        ),
        (
            "requerente o MINISTÉRIO PÚBLICO, na qualidade de substituto processual de JOANA EXEMPLAR TEIXEIRA, e",
            ["JOANA EXEMPLAR TEIXEIRA"],
            [],
        ),
        ("a parte que é recorrente nos autos alega", [], []),
        # A lista numerada, com a linha em branco entre os itens (PJe da Justiça do Trabalho).
        (
            (
                "Recorrente ( s )  :\n\n  1 .   JOANA EXEMPLAR TEIXEIRA\n\n  2 .   RUI PRETO MOREIRA\n\n"
                "Recorrido ( a )  ( s )  :\n\n  1 .   EMPRESA EXEMPLO LTDA  -  EPP\n\n  PRESSUPOSTOS EXTRÍNSECOS"
            ),
            ["JOANA EXEMPLAR TEIXEIRA", "RUI PRETO MOREIRA"],
            [],
        ),
        # Fora da lista numerada, a linha em branco encerra o trecho: o título depois dela não é nome.
        ("RECORRIDO: RUI PRETO MOREIRA\n\nPRESSUPOSTOS EXTRÍNSECOS", ["RUI PRETO MOREIRA"], []),
        # O " E " não parte o nome: o sobrenome de uma palavra é do nome de antes, e a razão social fica inteira.
        (
            "APELANTE(S) JOANA EXEMPLAR TEIXEIRA E SILVA APELADO(S) EMPRESA EXEMPLO S.A.",
            ["JOANA EXEMPLAR TEIXEIRA E SILVA"],
            [],
        ),
        ("Agravado: Rui Preto Moreira e Silva\nRelator: Des. Edes Prado", ["Rui Preto Moreira e Silva"], []),
        (
            "RECORRENTE: EXEMPLO DE SANTA TERESINHA AGRICULTURA E PECUARIA LTDA\nRECORRIDO: RUI PRETO MOREIRA",
            ["RUI PRETO MOREIRA"],
            [],
        ),
        # A empresa de uma palavra com a marca, depois do " E ", é outra parte.
        ("APELADO: JOANA EXEMPLAR TEIXEIRA E CLARO S.A.", ["JOANA EXEMPLAR TEIXEIRA"], []),
        # A empresa de uma palavra depois do " E " não se junta ao nome, que se perderia com ela.
        ("APELANTE: JOANA EXEMPLAR TEIXEIRA E UNIMED", ["JOANA EXEMPLAR TEIXEIRA"], []),
        # A inicial do meio não encerra a frase do "em que".
        (
            "em que é apelante JOANA M. TEIXEIRA e apelado o ESTADO DO PARÁ. ACORDAM os",
            ["JOANA M. TEIXEIRA"],
            [],
        ),
        # O número de item só sai no começo da linha.
        ("Agravado: JOANA EXEMPLAR TEIXEIRA 2) RUI PRETO MOREIRA", ["JOANA EXEMPLAR TEIXEIRA"], []),
        # A parte antes do verbo, na prosa.
        (
            "Vistos. JOANA EXEMPLAR TEIXEIRA e Rui Preto Moreira ajuizaram ação. Inconformado, o réu interpôs recurso.",
            ["JOANA EXEMPLAR TEIXEIRA", "Rui Preto Moreira"],
            [],
        ),
    ],
)
def test_nomes_por_rotulo(texto: str, partes: list[str], representantes: list[str]) -> None:
    assert nomes_por_rotulo(texto) == (partes, representantes)


def test_nomes_por_rotulo_nao_le_o_metadado_da_busca() -> None:
    """Os temas do Falcão e as facetas não citam parte: o rótulo no fim do campo de antes não toma "Horas Extras"."""
    resposta = {
        "documentos": [{"ementa": "Agravado(s):"}],
        "temasTopFive": [{"assuntos": [{"descricao": "Horas Extras Habituais"}]}],
        "facets": {"relatores": ["Joana Exemplar Teixeira"]},
    }

    assert nomes_por_rotulo(json.dumps(resposta)) == ([], [])


def test_nomes_por_rotulo_le_o_json_e_o_html() -> None:
    json_com_html = '{"ementa": "<p><b>APELANTE:</b> JOS\\u00c9 EXEMPLAR&nbsp;TEIXEIRA</p>"}'

    assert nomes_por_rotulo(json_com_html) == (["JOSÉ EXEMPLAR TEIXEIRA"], [])


def test_troca_o_nome_depois_da_quebra_escapada_no_json() -> None:
    assert Pseudonimizador(["Joana Teixeira"])('{"documento": "APELANTE:\\nJOANA TEIXEIRA"}') == (
        '{"documento": "APELANTE:\\nParte Ficticia 1"}'
    )


def test_troca_o_nome_partido_pelo_word_e_o_destacado_pela_busca() -> None:
    trocar = Pseudonimizador([], ["José Exemplar Teixeira", "Joana Exemplar Moreira"])

    assert trocar("<span>JOSÉ E</span><span class=\"x\">XEMPLAR TEIXEIRA</span>") == "<span>Advogado Ficticio 1</span>"
    assert trocar("por Joana <em>Exemplar</em> Moreira e") == "por Advogado Ficticio 2 e"


def test_descola_o_nome_grudado_na_palavra_vizinha() -> None:
    assert preparar_jurisprudencia("absolverJOANA EXEMPLAR TEIXEIRAda prática") == (
        "absolver JOANA EXEMPLAR TEIXEIRA da prática"
    )


@pytest.mark.parametrize(
    ("colado", "descolado"),
    [
        (
            "0004AGRAVANTE(S)JOANA TEIXEIRAAGRAVADO(S)RUI PRETORelatorDesembargador EDES",
            "0004 AGRAVANTE(S) JOANA TEIXEIRA AGRAVADO(S) RUI PRETO Relator Desembargador EDES",
        ),
        ("0001AUTOR(S)JOANA TEIXEIRARÉU(S)RUI PRETO", "0001 AUTOR(S) JOANA TEIXEIRA RÉU(S) RUI PRETO"),
        ("APELANTE(S)Joana TeixeiraAPELADO(S)AXA S.A.RelatoraDesembargadora EDES",
         "APELANTE(S) Joana Teixeira APELADO(S) AXA S.A. Relatora Desembargadora EDES"),
        # Palavra, e não nome colado no papel.
        ("DENÚNCIA CONTRA O CORRÉU(S) E O COAUTOR(S)", "DENÚNCIA CONTRA O CORRÉU(S) E O COAUTOR(S)"),
    ],
)
def test_descola_o_cabecalho_do_acordao_do_tjdft(colado: str, descolado: str) -> None:
    """O sample sai com os espaços, para a troca achar o nome inteiro."""
    assert preparar_jurisprudencia(colado) == descolado


# Uma resposta do Falcão que não existe: a família vem do caminho.
_SAMPLE_DO_FALCAO = TESTS / "falcao" / "samples" / "pesquisa" / "sintetico.json"


def test_lista_de_advogados_com_a_oab_entre_parenteses_e_pseudonimizada() -> None:
    """Os despachos do TRT4: todos os advogados da lista viram fictícios, e a OAB sem rótulo é zerada."""
    texto = (
        "<p>Recorrente(s):</p><p>EMPRESA EXEMPLO LTDA</p><p>Advogado(a)(s):</p>"
        "<p>JOANA EXEMPLAR TEIXEIRA (RJ - 123456)</p><p>OTAVIO ZANETTI QUINTELA (SP - 654321)</p>"
        "<p>Recorrido(a)(s):</p><p>RUI PRETO MOREIRA</p>"
    )
    conteudo = json.dumps({"documentos": [{"textoRecursoRevista": texto}]}).encode()

    pronto = json.loads(pseudonimizar_lote({_SAMPLE_DO_FALCAO: conteudo})[_SAMPLE_DO_FALCAO])

    assert pronto["documentos"][0]["textoRecursoRevista"] == (
        "<p>Recorrente(s):</p><p>EMPRESA EXEMPLO LTDA</p><p>Advogado(a)(s):</p>"
        "<p>Advogado Ficticio 1 (RJ - 000000)</p><p>Advogado Ficticio 2 (SP - 000000)</p>"
        "<p>Recorrido(a)(s):</p><p>Parte Ficticia 1</p>"
    )


def test_nome_com_e_no_meio_sai_inteiro() -> None:
    """O sobrenome depois do " E " sai junto, e a razão social com " E " no meio fica inteira."""
    caminho = TESTS / "tjdft" / "samples" / "cjsg" / "sintetico.json"
    texto = (
        "APELANTE(S) JOANA EXEMPLAR TEIXEIRA E SILVA APELADO(S) EXEMPLO AGRICULTURA E PECUARIA LTDA "
        "Relator Desembargador EDES PRADO"
    )

    pronto = json.loads(pseudonimizar_lote({caminho: json.dumps({"ementa": texto}).encode()})[caminho])

    assert pronto["ementa"] == (
        "APELANTE(S) Parte Ficticia 1 APELADO(S) EXEMPLO AGRICULTURA E PECUARIA LTDA Relator Desembargador EDES PRADO"
    )


def test_hash_do_nome_ignora_acento_caixa_e_espacos() -> None:
    assert hash_do_nome("José  da CONCEIÇÃO") == hash_do_nome("jose da conceicao")
    assert hash_do_nome("José da Conceição") != hash_do_nome("José da Conceição Filho")


def test_nome_passado_pelo_hash_e_achado_no_texto() -> None:
    """O script passa só o hash; a troca acha o nome entre as sequências de palavras do lote."""
    texto = '{"ementa": "Recurso de Joana Exemplar Teixeira contra Banco Exemplo S.A. Citada Beatriz Amostra Lins."}'
    hashes = [hash_do_nome("JOANA EXEMPLAR TEIXEIRA"), hash_do_nome("Rui Ausente Moreira")]

    assert nomes_pelo_hash(hashes, [texto]) == ["Joana Exemplar Teixeira"]
    pronto = pseudonimizar_lote(
        {_SAMPLE_DO_FALCAO: texto.encode()},
        partes_hash=hashes,
        representantes_hash=[hash_do_nome("Beatriz Amostra Lins")],
    )[_SAMPLE_DO_FALCAO]
    assert pronto == b'{"ementa": "Recurso de Parte Ficticia 1 contra Banco Exemplo S.A. Citada Advogado Ficticio 1."}'


@pytest.mark.parametrize(
    "texto",
    [
        '{"ementa": ["Recurso de Joana Exemplar Teixeira"]}',
        '{"facets": {"partes": "Joana Exemplar Teixeira"}}',
        "<p>Recurso de Joana Exemplar\nTeixeira</p>",
    ],
)
def test_hash_acha_o_nome_onde_o_extrator_nao_le(texto: str) -> None:
    """A string da lista, a do metadado e o nome quebrado em linhas, que o texto legível do extrator não junta."""
    assert nomes_pelo_hash([hash_do_nome("Joana Exemplar Teixeira")], [texto]) == ["Joana Exemplar Teixeira"]


def test_partes_hash_recusa_o_que_nao_e_hash() -> None:
    with pytest.raises(ValueError, match="sem a forma do hash_do_nome") as erro:
        pseudonimizar_lote({_SAMPLE_DO_FALCAO: b"{}"}, partes_hash=["JOANA EXEMPLAR TEIXEIRA"])
    assert "JOANA" not in str(erro.value)


# O nome passado à mão no script de captura: ``partes=("FULANA",)``, ``representantes = ["FULANA"]``.
NOME_NO_SCRIPT = re.compile(r"""\b(?:partes|representantes)\s*=\s*[(\[]?\s*["']""")


def test_scripts_de_captura_nao_guardam_nomes() -> None:
    """O script commitado passa o nome que o extrator não acha pelo hash (``partes_hash=``), nunca escrito."""
    capture = TESTS / "fixtures" / "capture"
    com_nome = [
        f"{script.name}:{texto.count(chr(10), 0, achado.start()) + 1}"
        for script in sorted(capture.glob("*.py"))
        for texto in [script.read_text(encoding="utf-8")]
        for achado in NOME_NO_SCRIPT.finditer(texto)
    ]
    assert com_nome == []


@pytest.mark.parametrize(
    "codigo",
    ['lote(\n    partes=(\n        "JOANA EXEMPLAR TEIXEIRA",\n    ),\n)', 'representantes = ["RUI PRETO MOREIRA"]'],
)
def test_gate_dos_scripts_acha_o_nome(codigo: str) -> None:
    assert NOME_NO_SCRIPT.search(codigo)


@pytest.mark.parametrize("codigo", ['partes_hash=("6dd7a644",)', "partes=partes"])
def test_gate_dos_scripts_deixa_o_hash_e_a_variavel(codigo: str) -> None:
    assert NOME_NO_SCRIPT.search(codigo) is None


def test_nome_antes_do_cpf_ignora_o_que_nao_e_nome() -> None:
    assert nomes_antes_do_cpf("DUPLICIDADE DE CPF. Joana Exemplar Teixeira, CPF 000.000.000-00") == [
        "Joana Exemplar Teixeira"
    ]


def test_zera_a_oab_sem_rotulo_depois_do_nome() -> None:
    assert (
        zerar_oab_sem_rotulo("OTAVIO QUINTELA - SP246553-A; RE 1280954 SP")
        == "OTAVIO QUINTELA - SP000000-A; RE 1280954 SP"
    )


def test_nome_frequente_sozinho_nao_e_sobra_na_pagina_com_muitas_pessoas() -> None:
    trocar = Pseudonimizador(["Joana Silva Quintela"])
    trocado = trocar("Apelante: Joana Silva Quintela. Relator: Des. Rui Silva. Citada a Sra. Quintela.")

    assert trocar.sobras(trocado, ignorar=NOMES_FREQUENTES) == ["Quintela"]


def test_pdf_do_envelope_multipart_vira_o_ficticio_dentro_do_envelope() -> None:
    envelope = b"--L\r\nContent-Type: application/pdf\r\n\r\n%PDF-1.7\n(Joana)\n%%EOF\n\r\n--L--\r\n"

    trocado = trocar_pdf(envelope)

    assert trocado.startswith(b"--L\r\nContent-Type: application/pdf\r\n\r\n%PDF-1.7\n")
    assert trocado.endswith(b"%%EOF\n\r\n--L--\r\n")
    assert MARCA_DO_PDF_FICTICIO in trocado
    assert b"Joana" not in trocado
    assert trocar_pdf(trocado) == trocado


def test_pdf_do_envelope_sem_eof_vira_o_ficticio_ate_a_fronteira() -> None:
    envelope = b"--L\r\nContent-Type: application/pdf\r\n\r\n%PDF-1.7\n(Joana)\r\n--L--\r\n"

    trocado = trocar_pdf(envelope)

    assert trocado.endswith(b"%%EOF\n\r\n--L--\r\n")
    assert b"Joana" not in trocado
    assert trocar_pdf(trocado) == trocado


def test_nomes_pje_le_a_tabela_de_outros_interessados() -> None:
    pagina = (
        '<table id="f:processoPartesPoloOutrosInteressadosResumidoList"><tbody><tr><td></td>'
        "<td><span>JOANA EXEMPLAR TEIXEIRA - CPF: 000.000.000-00 (TERCEIRO INTERESSADO)</span></td>"
        "<td>Ativo</td></tr></tbody></table>"
    )

    assert nomes_pje_html(pagina) == (["JOANA EXEMPLAR TEIXEIRA"], [])
