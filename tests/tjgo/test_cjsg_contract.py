"""Contratos offline do ``cjsg`` do TJGO, com os samples reais de ``tests/tjgo/samples/cjsg``.

O Chrome que gera os tokens do Turnstile sai pelo fixture ``tokens``: o
gerador falso devolve ``token-1``, ``token-2``... A primeira página de cada
busca leva um token novo em ``g-recaptcha-response``; a seguinte vai sem
token, na mesma sessão. A recusa (``recusada.html``) traz o aviso "O sistema
de proteção identificou um comportamento incomum" e é tentada de novo com
outro token. O corpo vai em ISO-8859-1, a codificação da página.
"""
import re
from datetime import date, datetime

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import BuscaRecusadaError, ColetaParcialError, PaginaInesperadaError
from juscraper.core.token_no_navegador import TOKENS_POR_RECUSA, TokenDoCaptchaError
from juscraper.courts.tjgo.download import CODIFICACAO, TurnstileRecusadoError, _extract_total
from juscraper.courts.tjgo.exceptions import AcervoIncompletoWarning
from juscraper.courts.tjgo.parse import _split_blocks, cjsg_parse
from juscraper.courts.tjgo.schemas import OutputCJSGTJGO
from juscraper.courts.tjgo.turnstile import TURNSTILE_DO_TJGO, recusou
from juscraper.schemas import OutputCJSGBase
from tests._helpers import corpo_enviado, ler_html, load_sample_bytes, trocar, trocar_o_chrome_dos_tokens, trocar_todas
from tests.fixtures.capture.tjgo import PESQUISA_DE_UM_RESULTADO
from tests.tjgo._helpers import TAMANHO_DOS_SAMPLES, formularios, paginas_pedidas, responder, tokens_enviados

pytestmark = pytest.mark.usefixtures("pausas", "tokens")

CJSG_FIELDS = {
    "processo", "id_arquivo", "orgao_julgador", "instancia", "relator", "data_publicacao",
    "data_hora_publicacao", "texto", "ementa",
}
PAGINA_1 = "results_normal_page_01.html"
PAGINA_2 = "results_normal_page_02.html"
COM_PONTO = "processo_com_ponto.html"


def _sample(nome: str) -> str:
    return ler_html("tjgo", f"cjsg/{nome}", encoding=CODIFICACAO)


@responses.activate
def test_a_primeira_pagina_leva_o_token_e_a_seguinte_vai_sem_ele(tokens):
    responder(PAGINA_1, PAGINA_2)

    df = jus.scraper("tjgo").cjsg("dano moral", paginas=range(1, 3), tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert len(df) == 20
    assert set(df.columns) == CJSG_FIELDS
    assert tokens_enviados() == ["token-1", ""]
    assert paginas_pedidas() == [1, 2]
    # O formulário manda o token também em ``cf-turnstile-response``.
    assert [f["cf-turnstile-response"] for f in formularios()] == ["token-1", ""]
    assert tokens == [None]


def test_ementa_e_texto_trazem_a_mesma_ementa():
    df = cjsg_parse([_sample(PAGINA_1)])

    assert df["ementa"].str.len().min() > 0
    assert (df["ementa"] == df["texto"]).all()


@responses.activate
def test_a_busca_vai_em_iso_8859_1():
    """Em UTF-8, o Projudi leria "usucapião" como "usucapiÃ£o" e buscaria outro termo."""
    responder("single_page.html")

    df = jus.scraper("tjgo").cjsg(PESQUISA_DE_UM_RESULTADO, paginas=1, tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert len(df) == 1
    corpo = corpo_enviado(responses.calls[0].request)
    assert "usucapi%E3o+extraordin%E1ria" in corpo
    assert formularios()[0]["Texto"] == PESQUISA_DE_UM_RESULTADO


@responses.activate
def test_caractere_fora_do_iso_8859_1_vai_como_referencia_numerica():
    responder("no_results.html")

    jus.scraper("tjgo").cjsg("dano — moral", paginas=1, tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert formularios()[0]["Texto"] == "dano &#8212; moral"


@responses.activate
def test_busca_vazia_volta_vazia_sem_aviso():
    """A busca vazia não traz o aviso da recusa: volta o DataFrame vazio, com as colunas, sem ``UserWarning``."""
    responder("no_results.html")

    df = jus.scraper("tjgo").cjsg(
        "juscraper_probe_zero_hits_xyzqwe", tamanho_pagina=TAMANHO_DOS_SAMPLES
    )  # filterwarnings=error

    assert df.empty
    assert set(df.columns) == CJSG_FIELDS
    assert tokens_enviados() == ["token-1"]


@responses.activate
def test_aviso_do_portal_levanta_e_nao_vira_busca_vazia():
    """A busca que o Projudi não fez volta como a vazia, mas com o aviso em ``mensagemErro``: levanta."""
    aviso = "É necessário informar algum filtro da pesquisa."
    corpo = load_sample_bytes("tjgo", "cjsg/no_results.html").replace(
        b"mensagemErro = ''", f"mensagemErro = '{aviso}'".encode("iso-8859-1")
    )
    responder(corpo)

    with pytest.raises(BuscaRecusadaError, match=aviso) as erro:
        jus.scraper("tjgo").cjsg("dano moral", paginas=1, tamanho_pagina=TAMANHO_DOS_SAMPLES)
    assert erro.value.mensagem_do_portal == aviso


@pytest.mark.parametrize("pesquisa", ["", "   "])
def test_busca_sem_termo_nem_processo_e_recusada_antes_do_chrome(tokens, pesquisa):
    with pytest.raises(ValueError, match="informe ao menos um de: pesquisa, numero_processo"):
        jus.scraper("tjgo").cjsg(pesquisa, tamanho_pagina=TAMANHO_DOS_SAMPLES)
    assert tokens == []


@responses.activate
def test_o_numero_do_processo_basta_sem_termo():
    responder("single_page.html")

    jus.scraper("tjgo").cjsg(
        "", numero_processo="5031152-56.2026.8.09.0094", paginas=1, tamanho_pagina=TAMANHO_DOS_SAMPLES
    )

    assert formularios()[0]["Texto"] == ""
    assert formularios()[0]["ProcessoNumero"] == "5031152-56.2026.8.09.0094"


def test_a_recusa_se_distingue_da_busca_vazia():
    assert recusou(_sample("recusada.html"))
    assert not recusou(_sample("no_results.html"))
    assert not recusou(_sample(PAGINA_1))


@responses.activate
def test_a_recusa_e_tentada_de_novo_com_outro_token():
    responder("recusada.html", PAGINA_1)

    df = jus.scraper("tjgo").cjsg("dano moral", paginas=1, tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert len(df) == 10
    assert tokens_enviados() == ["token-1", "token-2"]


@responses.activate
def test_a_recusa_em_todas_as_tentativas_levanta():
    responder("recusada.html")

    with pytest.raises(TurnstileRecusadoError, match="recusou o token do Turnstile 3 vezes na página 1"):
        jus.scraper("tjgo").cjsg("dano moral", paginas=1, tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert tokens_enviados() == [f"token-{n}" for n in range(1, TOKENS_POR_RECUSA + 1)]


@responses.activate
def test_a_pagina_seguinte_recusada_e_pedida_de_novo_com_token():
    """A sessão que perdeu a autorização (a recusa a desautoriza) volta a ser aberta pela página pedida."""
    responder(PAGINA_1, "recusada.html", PAGINA_2)

    df = jus.scraper("tjgo").cjsg("dano moral", paginas=range(1, 3), tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert len(df) == 20
    assert tokens_enviados() == ["token-1", "", "token-2"]
    assert paginas_pedidas() == [1, 2, 2]


@responses.activate
def test_a_pagina_1_incompleta_nao_e_reprovada():
    """O Projudi entrega menos itens que o tamanho da página: "divórcio", 697 resultados, trouxe 8 na página 1."""
    responder("pagina_incompleta.html")

    df = jus.scraper("tjgo").cjsg("divórcio", paginas=1, tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert len(df) == 8


@responses.activate
def test_falha_do_chrome_levanta_antes_de_pedir_a_busca(mocker):
    """O Chrome que não dá o token (desafio, janela fechada, navegador ausente) para a coleta, sem POST."""

    def sem_token() -> str:
        raise TokenDoCaptchaError(TURNSTILE_DO_TJGO, "prazo esgotado")

    trocar_o_chrome_dos_tokens(mocker, sem_token)

    with pytest.raises(TokenDoCaptchaError, match="Turnstile do TJGO"):
        jus.scraper("tjgo").cjsg("dano moral", paginas=1, tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert formularios() == []


@responses.activate
def test_navegador_informado_vai_ao_gerador_de_tokens(tokens):
    responder(PAGINA_1)

    jus.scraper("tjgo", navegador="/opt/chrome").cjsg("dano moral", paginas=1, tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert tokens == ["/opt/chrome"]


@pytest.mark.parametrize(
    ("pagina_2", "mensagem"),
    [
        # A busca vazia dentro do total.
        ("no_results.html", "deveria trazer resultados"),
        # O portal ignorou ``PosicaoPaginaAtual`` e devolveu a página 1.
        (PAGINA_1, "repete os itens da página 1"),
    ],
)
@responses.activate
def test_pagina_2_reprovada_levanta(pagina_2, mensagem):
    responder(PAGINA_1, pagina_2)

    with pytest.raises(ColetaParcialError) as exc_info:
        jus.scraper("tjgo").cjsg_download("dano moral", paginas=range(1, 3), tamanho_pagina=TAMANHO_DOS_SAMPLES)

    causa = exc_info.value.__cause__
    assert isinstance(causa, PaginaInesperadaError)
    assert mensagem in str(causa)
    assert causa.pagina == 2


@pytest.mark.parametrize("pagina", [1, 2])
@responses.activate
def test_total_sem_nenhuma_decisao_listada_levanta_com_a_saida(pagina):
    """O Projudi conta 1.917 decisões de maio de 2021 e não lista nenhuma: o erro diz o que ainda dá para coletar."""
    responder(*([PAGINA_1] if pagina == 2 else []), "total_sem_lista.html")

    with pytest.raises((PaginaInesperadaError, ColetaParcialError)) as exc_info:
        jus.scraper("tjgo").cjsg("recurso", paginas=range(1, 3), tamanho_pagina=TAMANHO_DOS_SAMPLES)

    erro = exc_info.value.__cause__ if isinstance(exc_info.value, ColetaParcialError) else exc_info.value
    assert isinstance(erro, PaginaInesperadaError)
    assert f"conta 1917 resultados nesta busca, mas não listou nenhum na página {pagina}" in str(erro)
    assert "data_publicacao_fim até 21/03/2021" in str(erro)
    assert "data_publicacao_inicio a partir de 28/10/2022" in str(erro)
    assert erro.pagina == pagina


@pytest.mark.parametrize("pagina", [1, 2])
@responses.activate
def test_resposta_que_nao_e_a_pagina_da_busca_levanta(pagina):
    """Uma página de manutenção no lugar da busca levanta, em vez de virar busca vazia."""
    manutencao = b"<html><body><h1>Sistema em manuten\xe7\xe3o</h1></body></html>"
    responder(*([PAGINA_1] if pagina == 2 else []), manutencao)

    with pytest.raises((PaginaInesperadaError, ColetaParcialError)) as exc_info:
        jus.scraper("tjgo").cjsg_download("dano moral", paginas=range(1, 3), tamanho_pagina=TAMANHO_DOS_SAMPLES)

    # Depois da página 1 baixada, a falha vem dentro do ``ColetaParcialError``.
    erro = exc_info.value.__cause__ if isinstance(exc_info.value, ColetaParcialError) else exc_info.value
    assert isinstance(erro, PaginaInesperadaError)
    assert "não é a página da busca" in str(erro)
    assert erro.pagina == pagina


@responses.activate
def test_busca_vazia_avisa_que_o_portal_so_tem_uma_parte():
    responder("no_results.html")

    with pytest.warns(AcervoIncompletoWarning, match="não prova que não há decisão") as avisos:
        df = jus.scraper("tjgo").cjsg("dano moral")

    assert df.empty
    assert [aviso.filename for aviso in avisos] == [__file__]


# --- Leitura das páginas ---


def test_cjsg_parse_sem_paginas_traz_as_colunas():
    assert set(cjsg_parse([]).columns) == CJSG_FIELDS


def test_cjsg_colunas_sao_as_do_output():
    """As colunas são ``processo``, ``ementa`` e os campos próprios de ``OutputCJSGTJGO``."""
    proprios = set(OutputCJSGTJGO.model_fields) - set(OutputCJSGBase.model_fields)
    assert {"processo", "ementa"} | proprios == CJSG_FIELDS


def test_a_primeira_decisao_da_pagina():
    df = cjsg_parse([_sample(PAGINA_1)])

    assert len(df) == 10
    for col in CJSG_FIELDS:
        assert df[col].notna().all(), col
    primeira = df.iloc[0]
    assert primeira["processo"] == "5031152-56.2026.8.09.0094"
    # O id do inteiro teor (``abrirArquivo``), e não o ``data-id-arquivo`` da div (591273813).
    assert primeira["id_arquivo"] == "591273812"
    assert primeira["orgao_julgador"] == "2ª Turma Recursal dos Juizados Especiais"
    assert primeira["relator"] == "VITOR UMBELINO SOARES JUNIOR - (MAGISTRADO UPJ SEGUNDO GRAU)"
    # A página mostra a data e a hora, com o rótulo "Julgado em".
    assert primeira["data_publicacao"] == date(2026, 12, 23)
    assert primeira["data_hora_publicacao"] == datetime.fromisoformat("2026-12-23T17:02:23")
    assert primeira["texto"].startswith("EMENTA: JUIZADO ESPECIAL CÍVEL.")


def test_data_sem_a_hora_deixa_so_a_data_hora_vazia():
    html = _sample(PAGINA_1)

    linha = cjsg_parse([trocar(html, "23/12/2026 17:02:23", "23/12/2026")]).iloc[0]

    assert linha["data_publicacao"] == date(2026, 12, 23)
    assert linha["data_hora_publicacao"] is pd.NaT


def test_o_numero_com_ponto_no_lugar_do_hifen_sai_no_formato_cnj():
    """As decisões de maio de 2020 trazem ``5447441.46.2017.8.09.0051`` no título: ``processo`` saía ``None``."""
    html = _sample(COM_PONTO)
    no_portal = re.findall(r"<h4>\s*(\S+?)<", html)

    df = cjsg_parse([html])  # filterwarnings=error

    assert no_portal
    assert all(re.fullmatch(r"\d{7}\.\d{2}\.\d{4}\.8\.09\.\d{4}", numero) for numero in no_portal)
    assert list(df["processo"]) == [numero.replace(".", "-", 1) for numero in no_portal]


def test_o_processo_nao_sai_de_outro_citado_na_ementa():
    """Sem número reconhecível no título, a linha sai com ``None`` e aviso, e não com o processo que a ementa cita."""
    citacao = "Conflito com o 1234567-89.2020.8.09.0051. "
    sem_numero = trocar_todas(_sample("single_page.html"), "5634584-14.2022.8.09.0146", "S/N")
    sem_numero = trocar(sem_numero, 'text-align:justify">', f'text-align:justify">{citacao}')

    with pytest.warns(UserWarning, match=r"1 de 1 decisão\(ões\) sem número de processo reconhecível.*id_arquivo \d+"):
        df = cjsg_parse([sem_numero])

    assert list(df["processo"]) == [None]
    assert citacao in df["ementa"].iloc[0]


def test_o_bloco_comeca_depois_da_tag():
    """O ``>`` dentro de ``data-classe-acao`` não encerra a tag de abertura."""
    blocos = _split_blocks(_sample(PAGINA_1))
    assert len(blocos) == 10
    assert all("data-numero" not in b.split("<h4>")[0] for b in blocos)


@pytest.mark.parametrize("sample", [PAGINA_1, PAGINA_2, "pagina_incompleta.html", "single_page.html"])
def test_o_ultimo_bloco_termina_no_fim_dos_resultados(sample):
    """O último bloco para no ``</fieldset>`` dos resultados, sem o rodapé da página."""
    ultimo = _split_blocks(_sample(sample))[-1]
    assert "</fieldset>" not in ultimo
    assert "modalBusca" not in ultimo
    assert "conteudoTexto" in ultimo


@pytest.mark.parametrize(
    ("sample", "total"),
    [(PAGINA_1, 37442), ("pagina_incompleta.html", 697), ("single_page.html", 1), ("no_results.html", None),
     ("total_sem_lista.html", 1917)],
)
def test_a_contagem_vem_do_legend(sample, total):
    """A busca vazia, e a recusada, voltam sem o ``legend``."""
    assert _extract_total(_sample(sample)) == total


def test_o_total_aceita_o_ponto_de_milhar():
    html = '<legend class="formLocalizarLegenda">1.234 resultados encontrados para o filtro da pesquisa</legend>'
    assert _extract_total(html) == 1234


def test_sem_o_legend_o_total_nao_sai_do_html_bruto():
    """Sem ``legend.formLocalizarLegenda``, "N resultados" fora dele (numa ementa) não vira total."""
    html = '<div class="painel-resultados"><p>a diligência teve 456 resultados negativos</p></div>'
    assert _extract_total(html) is None
