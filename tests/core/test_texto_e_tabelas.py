"""Testes da limpeza de texto (``juscraper.common.texto``) e das tabelas (``juscraper.core.tabelas``)."""
from __future__ import annotations

import datetime as dt

import pandas as pd
import pytest

from juscraper.common.texto import (
    campo_de_texto,
    clean_document_text,
    clean_html,
    desfazer_mojibake,
    html_para_texto,
    normalizar_texto,
    texto_em_linhas,
    traduzir_c1_cp1252,
    traduzir_c1_cp1252_utf8,
)
from juscraper.core.tabelas import (
    coerce_iso_date_columns,
    colunas_na_ordem,
    juntar_tabelas,
    limpar_textos,
    tabela,
)


class TestCleanHtml:
    def test_remove_tags(self):
        assert clean_html("<p>texto</p>") == "texto"

    def test_decode_named_entities(self):
        assert clean_html("&Aacute;gua &amp; fogo") == "Água & fogo"

    def test_decode_numeric_entities(self):
        assert clean_html("&#193;gua &#x41;") == "Água A"

    def test_no_entities_flag(self):
        assert clean_html("&amp; texto", decode_entities=False) == "&amp; texto"

    def test_no_entities_flag_with_tags(self):
        assert clean_html("<p>&amp; texto</p>", decode_entities=False) == "&amp; texto"

    def test_none_passthrough(self):
        assert clean_html(None) is None

    def test_empty_string_passthrough(self):
        assert clean_html("") == ""

    def test_collapse_whitespace(self):
        assert clean_html("<p>a\n\n  b</p>") == "a b"

    def test_combined_tags_and_entities(self):
        result = clean_html("<b>R$&nbsp;1.000</b>")
        assert result == "R$ 1.000"

    def test_decode_extended_named_entities(self):
        # html.unescape cobre toda a tabela HTML5 — não só o subset
        # acute/grave/etc do _clean_html original do TJAP.
        assert clean_html("&copy; 2024 &hellip; &deg;C") == "© 2024 … °C"

    @pytest.mark.parametrize(
        ("entrada", "esperado"),
        [
            ("<b>DANOS</b>.", "DANOS."),
            ("(<i>ii</i>)", "(ii)"),
        ],
    )
    def test_tag_inline_some_sem_deixar_espaco(self, entrada, esperado):
        assert clean_html(entrada) == esperado

    def test_bloco_e_br_viram_espaco(self):
        assert clean_html("<p>Primeira</p><p>Segunda<br>Terceira</p>") == "Primeira Segunda Terceira"

    def test_remove_conteudo_de_style(self):
        assert clean_html("<style>p{text-align: justify;}</style><p>Ementa</p>") == "Ementa"

    def test_remove_comentario(self):
        assert clean_html("<!--[if gte mso 9]>Normal 0 21 false<![endif]-->Texto") == "Texto"

    def test_menor_que_solto_fica(self):
        assert clean_html("menor (<18 anos) e maior (>60 anos)") == "menor (<18 anos) e maior (>60 anos)"

    def test_sem_decodificar_ainda_normaliza(self):
        assert clean_html("a\xa0b&nbsp;c\u200b", decode_entities=False) == "a b&nbsp;c"


class TestCoerceIsoDateColumns:
    def test_empty_df_no_raise(self):
        df = pd.DataFrame()
        out = coerce_iso_date_columns(df, ["data_julgamento"])
        assert out.empty

    def test_iso_format(self):
        df = pd.DataFrame({"data_julgamento": ["2024-01-15", "2024-02-20"]})
        coerce_iso_date_columns(df, ["data_julgamento"])
        assert df["data_julgamento"].tolist() == [dt.date(2024, 1, 15), dt.date(2024, 2, 20)]

    def test_none_to_nat(self):
        df = pd.DataFrame({"data_julgamento": [None, "2024-01-15"]})
        coerce_iso_date_columns(df, ["data_julgamento"])
        assert pd.isna(df["data_julgamento"].iloc[0])
        assert df["data_julgamento"].iloc[1] == dt.date(2024, 1, 15)

    def test_missing_columns_silent_noop(self):
        df = pd.DataFrame({"foo": [1, 2]})
        out = coerce_iso_date_columns(df, ["data_julgamento", "data_publicacao"])
        assert list(out.columns) == ["foo"]
        assert out["foo"].tolist() == [1, 2]

    def test_returns_same_df(self):
        df = pd.DataFrame({"data_julgamento": ["2024-01-15"]})
        out = coerce_iso_date_columns(df, ["data_julgamento"])
        assert out is df

    def test_multiple_columns(self):
        df = pd.DataFrame({
            "data_julgamento": ["2024-01-15"],
            "data_publicacao": ["2024-01-20"],
            "outra": ["x"],
        })
        coerce_iso_date_columns(df, ["data_julgamento", "data_publicacao"])
        assert df["data_julgamento"].iloc[0] == dt.date(2024, 1, 15)
        assert df["data_publicacao"].iloc[0] == dt.date(2024, 1, 20)
        assert df["outra"].iloc[0] == "x"

    def test_ano_que_o_pandas_2_nao_representa(self):
        # O ``pd.to_datetime`` do pandas 2 esvaziava o ano 8201 (erro de digitação do portal).
        df = pd.DataFrame({"data_julgamento": ["8201-01-01T03:00:00Z"]})
        coerce_iso_date_columns(df, ["data_julgamento"], com_hora=True)
        assert df["data_julgamento"].iloc[0] == dt.date(8201, 1, 1)


class TestTraduzirC1Cp1252:
    def test_aspas_e_travessoes_do_windows_1252(self):
        bruto = "de \x93professor\x94 \x96 al\xedn. \x91D\x92 \x97 [\x85]"
        assert traduzir_c1_cp1252(bruto) == "de “professor” – alín. ‘D’ — […]"

    def test_codigo_sem_caractere_no_windows_1252_fica(self):
        assert traduzir_c1_cp1252("\x81\x8d\x8f\x90\x9d") == "\x81\x8d\x8f\x90\x9d"

    def test_texto_sem_controles_volta_igual(self):
        texto = "AÇÃO PENAL – “ementa”"
        assert traduzir_c1_cp1252(texto) == texto

    def test_utf8_equivale_a_str_em_todo_o_latin1_e_alem(self):
        amostras = [
            "AÇÃO PENAL – “ementa” § 1º",
            "".join(chr(c) for c in range(256)),
            "de \x93professor\x94 \x96 al\xedn. \x91D\x92 \x97 [\x85]\x81\x9d",
            "sem-byte-c2-ascii-puro",
        ]
        for texto in amostras:
            assert traduzir_c1_cp1252_utf8(texto.encode("utf-8")) == traduzir_c1_cp1252(texto).encode("utf-8")


class TestNormalizarTexto:
    def test_fins_de_linha_viram_quebra(self):
        assert normalizar_texto("a\r\nb\rc\nd") == "a\nb\nc\nd"

    def test_espaco_nao_separavel_vira_espaco_comum(self):
        assert normalizar_texto("art.\xa014,\xa0do\xa0CDC") == "art. 14, do CDC"

    @pytest.mark.parametrize("invisivel", list("\x7f\xad\u200b\u200c\u200d\u200e\u202c\u2060\ufeff"))
    def test_remove_invisiveis(self, invisivel):
        assert normalizar_texto(f"MANDADO{invisivel} {invisivel}DE") == "MANDADO DE"

    def test_preserva_espacos_tabs_e_paragrafos(self):
        texto = "  1.\tCinge-se  a\n\n controvérsia \n"
        assert normalizar_texto(texto) == texto

    @pytest.mark.parametrize("valor", [None, 1, 2.5, float("nan")], ids=["none", "int", "float", "nan"])
    def test_nao_str_volta_igual(self, valor):
        assert normalizar_texto(valor) is valor


class TestLimparTextos:
    def test_limpa_todo_texto_menos_o_das_colunas_cruas(self):
        partes = [{"nome": "a\xa0b", "nome_html": "a\xa0b"}]
        df = pd.DataFrame({
            "ementa": ["a\xa0\x96\r\nc", None], "conteudo_html": ["<p>a\r\n</p>", "x\xa0y"],
            "partes": [partes, []], "n": [1, 2],
        })
        recebida = df.copy(deep=True)

        limpa = limpar_textos(df)

        assert limpa["ementa"].dropna().tolist() == ["a –\nc"]
        assert limpa["conteudo_html"].tolist() == ["<p>a\r\n</p>", "x\xa0y"]
        assert limpa["partes"].tolist() == [[{"nome": "a b", "nome_html": "a\xa0b"}], []]
        pd.testing.assert_frame_equal(df, recebida)
        assert partes == [{"nome": "a\xa0b", "nome_html": "a\xa0b"}]

    def test_sem_nada_a_trocar_volta_a_mesma_tabela(self):
        df = pd.DataFrame({"ementa": ["a\nb", None], "partes": [[{"nome": "a"}], None]})
        assert limpar_textos(df) is df

    @pytest.mark.parametrize("coluna", ["file_path", "caminho_acordao", "pecas"])
    def test_caminho_no_disco_fica(self, coluna):
        df = pd.DataFrame({coluna: [["/Meus\xa0PDFs/a.pdf"]], "p": [[{"arquivo": "/x\u200d/a.pdf"}]]})
        assert limpar_textos(df) is df

    def test_colunas_de_mesmo_nome(self):
        df = pd.DataFrame([["a\xa0b", "c\xa0d"]], columns=["x", "x"])
        assert limpar_textos(df).iloc[0].tolist() == ["a b", "c d"]


class TestHtmlParaTexto:
    def test_paragrafos_e_br_viram_quebra(self):
        html = "<p>EMENTA: RECURSO.</p><h3>I. CASO</h3><ol><li>Um.</li><li>Dois<br/>tres</li></ol>"
        assert html_para_texto(html) == "EMENTA: RECURSO.\nI. CASO\nUm.\nDois\ntres"

    def test_tag_inline_some_sem_espaco(self):
        assert html_para_texto("<p><b>DANO</b>, <font><b>MORAL</b></font>.</p>") == "DANO, MORAL."

    def test_quebra_do_codigo_fonte_vale_espaco(self):
        assert html_para_texto("<p>Caracteriza\n   do\r\n dano.</p>\n\n<p>Fim.</p>") == "Caracteriza do dano.\nFim."

    def test_preservar_quebras_mantem_o_fim_de_linha_do_texto(self):
        texto = "TITULO <em>DANO</em>\r\nI. Caso<br/>Trata-se\n\n  de recurso\rFim&#10;do texto"
        esperado = "TITULO DANO\nI. Caso\nTrata-se\nde recurso\nFim do texto"
        assert html_para_texto(texto, preservar_quebras=True) == esperado

    def test_linhas_vazias_e_espacos_saem(self):
        html = "<p>&nbsp;</p><p>  a \t  b  </p><p><span>\xa0</span></p><div></div><p>c</p>"
        assert html_para_texto(html) == "a b\nc"

    def test_entidades_e_caracteres_invisiveis(self):
        html = "<p>art.&nbsp;14 &lt;CDC&gt; &amp; S&uacute;mula\u200b 7\xad</p>"
        assert html_para_texto(html) == "art. 14 <CDC> & Súmula 7"

    def test_remove_comentario_style_script_e_title(self):
        html = (
            "<html><head><title>Doc</title><style>p{text-align: justify;}</style></head>"
            "<body><!--[if gte mso 9]><xml>Normal 0 21 false</xml><![endif]-->"
            "<script>var x = 1;</script><p>Texto.</p></body></html>"
        )
        assert html_para_texto(html) == "Texto."

    @pytest.mark.parametrize(
        "html",
        ["<p>Texto.</p><style>p{x}", "<p>Texto.</p><!-- comentario", '<p>Texto.</p>   <p dir="ltr" s'],
        ids=["style", "comentario", "tag"],
    )
    def test_trecho_sem_fechamento_vai_ate_o_fim(self, html):
        assert html_para_texto(html) == "Texto."

    def test_tag_cortada_depois_de_imagem_em_data_uri(self):
        """A tag cortada no fim sai também depois de uma imagem ``data:`` de alguns MB, inteira ou cortada."""
        imagem = '<img src="data:image/png;base64,' + "iVBORw0KGgo" * 300_000
        assert html_para_texto(f"<p>Texto.</p>{imagem}\"><p>Fim.</p><p dir=\"ltr\" s") == "Texto.\nFim."
        assert html_para_texto(f"<p>Texto.</p>{imagem}") == "Texto."

    @pytest.mark.parametrize(
        "instrucao",
        [
            '<?xml version="1.0" encoding="ISO-8859-1"?>',
            '<?xml:namespace prefix = o ns = "urn:schemas-microsoft-com:office:office" />',
        ],
        ids=["declaracao_xml", "namespace_do_word"],
    )
    def test_instrucao_de_processamento_some(self, instrucao):
        """``<?...>`` não aparece no navegador: a declaração XML do eproc do TJRS e o namespace do Word."""
        html = f"{instrucao}<p>Poder{instrucao} Judiciário</p>"
        assert html_para_texto(html) == "Poder Judiciário"
        assert clean_html(html) == "Poder Judiciário"

    def test_instrucao_de_processamento_cortada_no_fim(self):
        assert html_para_texto('<p>Texto.</p><?xml versi') == "Texto."

    @pytest.mark.parametrize("texto", ["a <? b", "valor <?> 100 e x > y", "fim (<?"])
    def test_interrogacao_sem_letra_depois_fica(self, texto):
        assert html_para_texto(f"<p>{texto}</p>") == texto
        assert clean_html(texto) == texto

    def test_celulas_separadas_por_espaco(self):
        assert html_para_texto("<table><tr><td>a</td><td>b</td></tr><tr><td>c</td></tr></table>") == "a b\nc"

    @pytest.mark.parametrize("valor", [None, ""], ids=["none", "vazia"])
    def test_vazio_volta_igual(self, valor):
        assert html_para_texto(valor) is valor

    def test_html_sem_texto_vira_string_vazia(self):
        assert html_para_texto("<p>&nbsp;</p>") == ""


class TestTextoEmLinhas:
    def test_paragrafo_por_linha_sem_linhas_vazias(self):
        texto = "  EMENTA:   DANO\r\n \t \nMO\u200bRAL.\xad\rRecurso\xa0 provido.\n\n"
        assert texto_em_linhas(texto) == "EMENTA: DANO\nMORAL.\nRecurso provido."

    def test_o_que_parece_tag_ou_entidade_fica(self):
        texto = "Ver <https://www.tjdft.jus.br> e x<y e z>w\n&sect; 1 &amp; &lt;CDC&gt;"
        assert texto_em_linhas(texto) == texto

    def test_linha_unica(self):
        assert texto_em_linhas("  decisão   monocrática  ") == "decisão monocrática"

    @pytest.mark.parametrize("valor", [None, ""], ids=["none", "vazia"])
    def test_vazio_volta_igual(self, valor):
        assert texto_em_linhas(valor) is valor

    @pytest.mark.parametrize("valor", [" ", "\r\n \n\xa0\u200b"], ids=["espaco", "linhas-em-branco"])
    def test_so_espaco_vira_string_vazia(self, valor):
        assert texto_em_linhas(valor) == ""

    @pytest.mark.parametrize(
        "separador",
        ["\u2028", "\u2029", "\x0b", "\x0c", "\x1c", "\x1d", "\x1e"],
        ids=["linha-unicode", "paragrafo-unicode", "vt", "ff", "fs", "gs", "rs"],
    )
    def test_fim_de_linha_unicode_separa_paragrafos(self, separador):
        """Todo fim de linha do ``str.splitlines`` separa parágrafos; no ``str.split`` eles contariam como espaço."""
        assert texto_em_linhas(f"A.{separador}B.") == "A.\nB."
        assert texto_em_linhas(f"A. {separador} {separador} B.") == "A.\nB."

    def test_reticencias_do_windows_1252_nao_separam(self):
        r"""O ``\x85`` é "…" nos portais, embora o ``str.splitlines`` o tome por fim de linha."""
        assert texto_em_linhas("art. 1\x85 e 2") == "art. 1… e 2"

    def test_no_html_o_fim_de_linha_unicode_segue_espaco(self):
        """No HTML, o navegador mostra ``\u2028`` e ``\u2029`` como espaço, e ``html_para_texto`` também."""
        assert html_para_texto("<p>A.\u2029B.</p>") == "A. B."


CONTROLES = "".join(map(chr, range(0x20)))


class TestControles:
    r"""Os controles C0 que o Excel recusa saem de todo leitor de texto; ``\t``, ``\n`` e ``\r`` são espaço."""

    def test_quebra_de_pagina_e_de_linha_viram_linha_e_os_demais_saem(self):
        assert normalizar_texto("A\fB\x0bC\tD\nE\rF\r\nG\x00\x01\x08\x0e\x1a\x1f.") == "A\nB\nC\tD\nE\nF\nG."

    @pytest.mark.parametrize(
        ("ler", "esperado"),
        [
            (clean_document_text, "VOTO\nFIM\nx"),
            (texto_em_linhas, "VOTO\nFIM\nx"),
            (html_para_texto, "VOTO FIM x"),
            (clean_html, "VOTO FIM x"),
        ],
    )
    def test_leitores_de_texto(self, ler, esperado):
        assert ler("VO\x00\x02TO\fFIM\x0b\x13x\x15") == esperado

    @pytest.mark.parametrize(
        ("fonte", "esperado"),
        [("A <\x01abc texto > B", "A <abc texto > B"), ("A <\x00b> B", "A <b> B"), ('A <p x="a\x0bb', "A")],
        ids=["menor-solto", "menor-solto-nul", "tag-cortada"],
    )
    def test_controle_nao_muda_o_que_e_tag(self, fonte, esperado):
        assert html_para_texto(fonte) == esperado

    def test_excel_aceita_o_texto(self, tmp_path):
        bruto = pd.DataFrame({"texto": [f"a{CONTROLES}b"]})
        with pytest.raises(Exception, match="cannot be used in worksheets"):
            bruto.to_excel(tmp_path / "bruto.xlsx")

        limpo = limpar_textos(bruto)
        limpo.to_excel(tmp_path / "limpo.xlsx", index=False)

        assert pd.read_excel(tmp_path / "limpo.xlsx")["texto"].tolist() == limpo["texto"].tolist()


class TestCampoDeTexto:
    @pytest.mark.parametrize("valor", [None, "", "EMENTA"], ids=["ausente", "vazio", "texto"])
    def test_texto_ou_ausente_passa_calado(self, valor, recwarn):
        assert campo_de_texto({"ementa": valor}, "ementa", "0001") is valor
        assert not recwarn.list

    @pytest.mark.parametrize(
        ("valor", "tipo"), [(True, "bool"), (0, "int"), ({"texto": "x"}, "dict")], ids=["bool", "zero", "objeto"]
    )
    def test_o_que_nao_e_texto_sai_none_com_aviso(self, valor, tipo):
        with pytest.warns(UserWarning, match=rf"campo ementa do registro 0001 veio como {tipo}, e não como texto"):
            assert campo_de_texto({"ementa": valor}, "ementa", "0001") is None


class TestCleanDocumentText:
    def test_remove_caracteres_de_controle_e_normaliza_quebras(self):
        txt = "abc\x00def\x1aghi\r\njkl\u2028mno\u2029pqr\rstu\xa0vwx"
        assert clean_document_text(txt) == "abcdefghi\njkl\nmno\npqr\nstu vwx"

    def test_apara_as_pontas(self):
        assert clean_document_text("  \n texto \r\n") == "texto"

    @pytest.mark.parametrize("vazio", [None, "", "   ", "\n\t ", "\xa0\r\n", "\x00"])
    def test_sem_texto_aproveitavel_devolve_none(self, vazio):
        assert clean_document_text(vazio) is None


def test_coerce_iso_date_columns_le_o_ano_improvavel_e_esvazia_o_resto():
    """O ano 8201 sai como data em qualquer pandas; fora de ``AAAA-MM-DD`` estrito, ou dia que não existe, ``NaT``."""
    df = pd.DataFrame({"data": ["8201-05-09", "2024-02-29", None, "2023-02-29", "20240305", " 2024-03-05 "]})

    assert coerce_iso_date_columns(df, ["data", "ausente"]) is df

    assert df["data"].dtype == object
    assert df["data"].tolist()[:2] == [dt.date(8201, 5, 9), dt.date(2024, 2, 29)]
    assert all(valor is pd.NaT for valor in df["data"].iloc[2:5])
    assert df["data"].iloc[5] == dt.date(2024, 3, 5)


def test_tabela_sem_linha_traz_as_colunas_da_busca_vazia():
    vazia = tabela([], ("processo", "ementa"))

    assert vazia.empty
    assert list(vazia.columns) == ["processo", "ementa"]


def test_juntar_tabelas_renumera_o_indice():
    juntas = juntar_tabelas(
        [pd.DataFrame({"processo": ["a", "b"]}), pd.DataFrame({"processo": ["c"]})], pd.DataFrame()
    )

    assert juntas.index.tolist() == [0, 1, 2]
    assert juntas["processo"].tolist() == ["a", "b", "c"]


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        # Movimentações do STM: uma camada, texto misto e duas camadas (o segundo byte vira C1 cru).
        ("Mandado de IntimaÃ§Ã£o 71/15", "Mandado de Intimação 71/15"),
        ("alteração do Ã³rgÃ£o", "alteração do órgão"),
        ("PrecatÃ\x83Â³ria", "Precatória"),
        ("deliberaÃ\x83Â\x83Ã\x82Â§Ã\x83Â\x83Ã\x82Â£o", "deliberação"),
        ("Ã\xa0s 13h30min", "às 13h30min"),
        ("INQUIRIÃ\x87Ã\x83O", "INQUIRIÇÃO"),
        # Partes do STM: o segundo byte lido como caractere do windows-1252 e a caixa que a origem mudou depois.
        ("1Âº SGT. ROBSON ROGÃ©RIO", "1º SGT. ROBSON ROGéRIO"),
        ("MATHEUS GALVÃ\x83O", "MATHEUS GALVÃO"),
        ("COMUNICAÃ‡ÃƒO", "COMUNICAÇÃO"),
        # Texto sem mojibake fica como veio, inclusive o "Ã" legítimo; o C1 solto sai traduzido.
        ("SÃO PAULO", "SÃO PAULO"),
        ("IRMÃ DE CARIDADE", "IRMÃ DE CARIDADE"),
        ("ALÍNEA \x93C\x94", "ALÍNEA “C”"),
        # "Ã" legítimo no fim da palavra, antes de espaço sem quebra, aspas ou reticências; com letra depois, é o "Ô".
        ("IRMÃ\xa0DE", "IRMÃ\xa0DE"),
        ("“MAÇÔ", "“MAÇÔ"),
        ("«IRMÃ»", "«IRMÃ»"),
        ("IRMÃ…", "IRMÃ…"),
        ("ANTÃ”NIO", "ANTÔNIO"),
        ("", ""),
    ],
)
def test_desfazer_mojibake(texto, esperado):
    assert desfazer_mojibake(texto) == esperado


def test_colunas_na_ordem_poe_as_presentes_na_frente_e_no_fim():
    df = pd.DataFrame([{"extra": 1, "motivo": None, "b": 2, "a": 3, "outra": 4}])

    ordenada = colunas_na_ordem(df, ["a", "ausente", "b", "motivo"], ["motivo", "tambem_ausente"])

    assert list(ordenada.columns) == ["a", "b", "extra", "outra", "motivo"]
    assert ordenada.iloc[0].to_dict() == df.iloc[0].to_dict()
