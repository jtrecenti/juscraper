"""Tests for the parameter normalization utilities."""
import copy
import itertools
import pickle
import warnings
from datetime import timedelta

import numpy as np
import pandas as pd
import pytest

from juscraper.core.exceptions import BotChallengeBlockedError, ColetaParcialError, RetryExhaustedError
from juscraper.core.parse_utils import ler_data_br
from juscraper.utils import params
from juscraper.utils.params import (
    OpcoesDaDivisao,
    OpcoesDoIntervalo,
    iter_date_windows,
    normalize_datas,
    normalize_paginas,
    normalize_pesquisa,
    run_chunked_search,
    validate_intervalo_datas,
)
from tests._amostras_de_falha import parcial_aninhado
from tests._ast_do_pacote import arvores_do_pacote, nomes_publicos
from tests._helpers import com_nota

# --- __all__ ---


def test_all_de_params_lista_todo_nome_publico():
    """Nome público novo em ``params.py`` precisa entrar no ``__all__``."""
    assert nomes_publicos(arvores_do_pacote()["utils/params.py"]) - set(params.__all__) == set()


# --- normalize_paginas ---

class TestNormalizePaginas:

    def test_none(self):
        assert normalize_paginas(None) is None

    def test_int(self):
        result = normalize_paginas(3)
        assert result == range(1, 4)

    def test_range_passthrough(self):
        r = range(2, 5)
        assert normalize_paginas(r) is r

    def test_list_passthrough(self):
        lst = [1, 3, 5]
        assert normalize_paginas(lst) is lst

    def test_invalid_type(self):
        with pytest.raises(TypeError, match="paginas deve ser"):
            normalize_paginas("abc")

    @pytest.mark.parametrize("valor", [True, False, np.True_])
    def test_bool_recusado(self, valor):
        # ``bool`` herda de ``int``: sem a checagem, ``True`` virava a página 1.
        with pytest.raises(TypeError, match="não bool"):
            normalize_paginas(valor)

    @pytest.mark.parametrize(
        "valor",
        [np.array([1, 2]), pd.Series([1, 2]), (1, 2)],
        ids=["ndarray", "Series", "tuple"],
    )
    def test_colecao_fora_do_contrato_pede_list(self, valor):
        # O contrato é ``int | list | range | None`` (``PaginasMixin``); a
        # mensagem indica a conversão, que já é aceita.
        with pytest.raises(TypeError, match=r"não (ndarray|Series|tuple); converta com list\(paginas\)"):
            normalize_paginas(valor)
        assert normalize_paginas(list(valor)) == [1, 2]

    def test_texto_recusado_sem_sugerir_list(self):
        with pytest.raises(TypeError, match="paginas deve ser") as exc_info:
            normalize_paginas("12")
        assert "list(paginas)" not in str(exc_info.value)

    def test_inteiro_numpy_aceito(self):
        # Mesmo contrato de ``tamanho_pagina`` (``TamanhoPagina``), que aceita ``np.int64``.
        result = normalize_paginas(np.int64(3))
        assert result == range(1, 4)
        assert all(type(p) is int for p in result)


# --- normalize_pesquisa ---

class TestNormalizePesquisa:

    def test_standard(self):
        assert normalize_pesquisa("teste") == "teste"

    def test_missing(self):
        with pytest.raises(TypeError, match="pesquisa"):
            normalize_pesquisa()

    def test_string_vazia_vale_como_termo(self):
        assert normalize_pesquisa("") == ""


# --- normalize_datas ---

class TestNormalizeDatas:

    def test_standard_canonical(self):
        result = normalize_datas(
            data_julgamento_inicio="01/01/2023",
            data_julgamento_fim="31/12/2023",
        )
        assert result["data_julgamento_inicio"] == "01/01/2023"
        assert result["data_julgamento_fim"] == "31/12/2023"
        assert result["data_publicacao_inicio"] is None
        assert result["data_publicacao_fim"] is None

    def test_nomes_removidos_ficam_de_fora(self):
        """``data_inicio``, ``data_julgamento_de`` etc. não viram data canônica: o schema os recusa adiante."""
        result = normalize_datas(data_inicio="01/01/2023", data_julgamento_de="01/01/2023", data_fim="31/12/2023")
        assert all(v is None for v in result.values())

    def test_all_none(self):
        result = normalize_datas()
        assert all(v is None for v in result.values())

    def test_publicacao_dates(self):
        result = normalize_datas(
            data_publicacao_inicio="01/01/2023",
            data_publicacao_fim="31/12/2023",
        )
        assert result["data_publicacao_inicio"] == "01/01/2023"
        assert result["data_publicacao_fim"] == "31/12/2023"


# --- validate_intervalo_datas ---

class TestValidateIntervaloDatas:

    def test_both_none_skips(self):
        # No exception
        validate_intervalo_datas(None, None)

    def test_one_none_skips(self):
        validate_intervalo_datas("01/01/2023", None)
        validate_intervalo_datas(None, "31/12/2023")

    def test_one_year_exact_ok(self):
        # 365-day window passes with default max_dias=366.
        validate_intervalo_datas("01/01/2023", "01/01/2024")

    def test_one_year_across_leap_day_ok(self):
        # 2024 is a leap year — 01/01/2024 -> 01/01/2025 spans 366 days, still
        # a calendar year. Must not be rejected client-side.
        validate_intervalo_datas("01/01/2024", "01/01/2025")

    def test_same_day_ok(self):
        validate_intervalo_datas("15/06/2023", "15/06/2023")

    def test_over_one_year_raises(self):
        with pytest.raises(ValueError, match="no máximo 366 dias"):
            validate_intervalo_datas("01/01/2020", "31/12/2021")

    @pytest.mark.parametrize(
        ("inicio", "fim"),
        [("01/01/2013", "31/12/2013"), ("01/03/2015", "29/02/2016"), ("29/02/2016", "27/02/2017")],
    )
    def test_max_anos_aceita_fim_antes_do_aniversario(self, inicio, fim):
        validate_intervalo_datas(inicio, fim, OpcoesDoIntervalo(max_anos=1))

    @pytest.mark.parametrize(
        ("inicio", "fim"),
        # 365 dias sem 29/02 (o eSAJ responde 404) e 366 dias: os dois alcançam o aniversário.
        [("01/01/2013", "01/01/2014"), ("01/01/2013", "02/01/2014"), ("29/02/2016", "28/02/2017")],
    )
    def test_max_anos_rejeita_fim_no_aniversario(self, inicio, fim):
        with pytest.raises(ValueError, match="no máximo 1 ano"):
            validate_intervalo_datas(inicio, fim, OpcoesDoIntervalo(max_anos=1))

    def test_max_anos_dica_de_auto_chunk_so_em_julgamento(self):
        # O auto-chunk só divide julgamento: sugeri-lo em publicação não ajudaria.
        # A dica aponta para cjsg()/cjpg(), que é onde há auto-chunk; *_download não divide.
        with pytest.raises(ValueError, match=r"use cjsg\(\)/cjpg\(\) com auto_chunk=True"):
            validate_intervalo_datas(
                "01/01/2013", "01/01/2014", OpcoesDoIntervalo(max_anos=1, rotulo="data_julgamento")
            )
        with pytest.raises(ValueError, match="data_publicacao") as exc_info:
            validate_intervalo_datas(
                "01/01/2013", "01/01/2014", OpcoesDoIntervalo(max_anos=1, rotulo="data_publicacao")
            )
        assert "auto_chunk" not in str(exc_info.value)

    def test_rotulo_in_message(self):
        with pytest.raises(ValueError, match="data_julgamento_inicio"):
            validate_intervalo_datas(
                "01/01/2020",
                "31/12/2021",
                OpcoesDoIntervalo(rotulo="data_julgamento"),
            )

    def test_inicio_after_fim_raises(self):
        with pytest.raises(ValueError, match="posterior"):
            validate_intervalo_datas("31/12/2023", "01/01/2023")

    def test_invalid_format_raises(self):
        with pytest.raises(ValueError, match="Formato esperado"):
            validate_intervalo_datas("2020-01-01", "31/12/2020")

    def test_invalid_fim_format_raises(self):
        with pytest.raises(ValueError, match="data_fim"):
            validate_intervalo_datas("01/01/2020", "2020-12-31", OpcoesDoIntervalo(rotulo="data"))

    def test_custom_max_dias(self):
        # 31 days allowed, 32 not.
        validate_intervalo_datas(
            "01/01/2023", "01/02/2023", OpcoesDoIntervalo(max_dias=31)
        )
        with pytest.raises(ValueError, match="no máximo 31 dias"):
            validate_intervalo_datas(
                "01/01/2023", "02/02/2023", OpcoesDoIntervalo(max_dias=31)
            )

    def test_default_origem_esaj(self):
        with pytest.raises(ValueError, match="O eSAJ aceita no máximo"):
            validate_intervalo_datas("01/01/2020", "31/12/2021")

    def test_custom_origem(self):
        with pytest.raises(ValueError, match="O TJRS aceita no máximo"):
            validate_intervalo_datas(
                "01/01/2020", "31/12/2021", OpcoesDoIntervalo(origem="O TJRS")
            )


# --- iter_date_windows ---

class TestIterDateWindows:

    def test_none_inicio_passthrough(self):
        assert list(iter_date_windows(None, "31/12/2024")) == [(None, "31/12/2024")]

    def test_none_fim_passthrough(self):
        assert list(iter_date_windows("01/01/2024", None)) == [("01/01/2024", None)]

    def test_both_none(self):
        assert list(iter_date_windows(None, None)) == [(None, None)]

    def test_short_window_noop(self):
        # Janela cabe em 366 dias — emite o par original.
        assert list(iter_date_windows("01/01/2024", "31/12/2024")) == [
            ("01/01/2024", "31/12/2024")
        ]

    def test_same_day(self):
        assert list(iter_date_windows("15/06/2024", "15/06/2024")) == [
            ("15/06/2024", "15/06/2024")
        ]

    def test_three_year_split(self):
        windows = list(iter_date_windows("01/01/2022", "31/12/2024"))
        # 3 anos > 366 dias: divide em 3 janelas de até 366 dias, sem sobreposicao.
        assert len(windows) == 3
        # Primeira começa no inicio.
        assert windows[0][0] == "01/01/2022"
        # Última termina no fim.
        assert windows[-1][1] == "31/12/2024"
        # Janelas não-sobrepostas (cada início > fim anterior).
        for prev, nxt in itertools.pairwise(windows):
            prev_fim, nxt_ini = ler_data_br(prev[1]), ler_data_br(nxt[0])
            assert prev_fim is not None
            assert nxt_ini == prev_fim + timedelta(days=1)

    def test_custom_max_dias(self):
        # 32 dias > 31 → divide em duas janelas.
        windows = list(iter_date_windows("01/01/2024", "02/02/2024", max_dias=31))
        assert len(windows) == 2

    def test_boundary_exactly_max_dias_single_window(self):
        # Exatamente 366 dias (01/01/2024 → 01/01/2025) deve ser noop.
        windows = list(iter_date_windows("01/01/2024", "01/01/2025"))
        assert windows == [("01/01/2024", "01/01/2025")]

    def test_boundary_max_dias_plus_one_splits(self):
        # 367 dias (01/01/2024 → 02/01/2025) deve dividir em 2 janelas.
        windows = list(iter_date_windows("01/01/2024", "02/01/2025"))
        assert len(windows) == 2
        assert windows[0][0] == "01/01/2024"
        assert windows[-1][1] == "02/01/2025"

    def test_max_anos_um_ano_por_janela(self):
        windows = list(iter_date_windows("01/01/2010", "31/12/2016", max_anos=1))
        assert windows == [(f"01/01/{ano}", f"31/12/{ano}") for ano in range(2010, 2017)]

    def test_max_anos_noop_dentro_de_um_ano(self):
        # 365 dias com 29/02: ainda dentro de 1 ano de calendário.
        assert list(iter_date_windows("01/03/2015", "29/02/2016", max_anos=1)) == [
            ("01/03/2015", "29/02/2016")
        ]

    def test_max_anos_divide_no_aniversario(self):
        # 365 dias sem 29/02: o fim alcança o aniversário e precisa dividir.
        assert list(iter_date_windows("01/01/2013", "01/01/2014", max_anos=1)) == [
            ("01/01/2013", "31/12/2013"),
            ("01/01/2014", "01/01/2014"),
        ]

    def test_max_anos_inicio_em_29_de_fevereiro(self):
        windows = list(iter_date_windows("29/02/2016", "31/12/2018", max_anos=1))
        assert windows[0] == ("29/02/2016", "27/02/2017")
        assert windows[1][0] == "28/02/2017"

    @pytest.mark.parametrize("inicio", ["01/01/2010", "29/02/2012", "01/03/2015", "15/07/2019"])
    def test_max_anos_toda_janela_fica_antes_do_aniversario(self, inicio):
        windows = list(iter_date_windows(inicio, "31/12/2026", max_anos=1))
        lidas = [(ler_data_br(i), ler_data_br(f)) for i, f in windows]
        datas = [(dt_i, dt_f) for dt_i, dt_f in lidas if dt_i is not None and dt_f is not None]
        assert len(datas) == len(windows)
        for dt_i, dt_f in datas:
            # 29/02 conta como 28/02 no ano seguinte, o aniversário mais cedo possível.
            assert dt_f < dt_i.replace(year=dt_i.year + 1, day=28 if (dt_i.month, dt_i.day) == (2, 29) else dt_i.day)
        for (_, prev_fim), (nxt_ini, _) in itertools.pairwise(datas):
            assert nxt_ini - prev_fim == timedelta(days=1)

    @pytest.mark.parametrize("limite", [{"max_anos": 0}, {"max_anos": -1}, {"max_dias": -1}])
    def test_limite_invalido_levanta_em_vez_de_laco_infinito(self, limite):
        with pytest.raises(ValueError, match="max_anos deve ser >= 1"):
            next(iter_date_windows("01/01/2013", "31/12/2014", **limite))

    def test_invalid_format_raises(self):
        with pytest.raises(ValueError, match="'data_inicio' inválida"):
            list(iter_date_windows("2024-01-01", "31/12/2024"))

    def test_inicio_after_fim_raises(self):
        with pytest.raises(ValueError, match="posterior"):
            list(iter_date_windows("31/12/2024", "01/01/2024"))


# --- run_chunked_search ---

class TestRunChunkedSearch:

    def test_single_window_passthrough(self):
        # Janela curta: chama fetch_window uma única vez e retorna seu DataFrame
        # sem dedup nem warning.
        seen = []

        def fetch(i, f):
            seen.append((i, f))
            return pd.DataFrame({"cd_acordao": ["a", "b"]})

        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            df = run_chunked_search(
                fetch,
                data_inicio="01/01/2024",
                data_fim="31/12/2024",
                dedup_key="cd_acordao",
            )
        assert seen == [("01/01/2024", "31/12/2024")]
        assert list(df["cd_acordao"]) == ["a", "b"]
        assert len(w) == 0

    def test_open_ended_passthrough(self):
        def fetch(_i, _f):
            return pd.DataFrame({"cd_acordao": ["x"]})

        df = run_chunked_search(
            fetch,
            data_inicio=None,
            data_fim="31/12/2024",
            dedup_key="cd_acordao",
        )
        assert list(df["cd_acordao"]) == ["x"]

    def test_multi_window_concat_and_dedup(self):
        # 3 anos → 3 janelas. Entre elas há um cd_acordao duplicado: dedup mantém o primeiro.
        def fetch(i, _f):
            # Cada janela retorna 2 linhas; linha "shared" aparece em todas.
            return pd.DataFrame({"cd_acordao": [f"only-{i}", "shared"]})

        df = run_chunked_search(
            fetch,
            data_inicio="01/01/2022",
            data_fim="31/12/2024",
            dedup_key="cd_acordao",
        )
        # 3 únicos por janela + 1 "shared" = 4 linhas
        assert len(df) == 4
        assert (df["cd_acordao"] == "shared").sum() == 1

    def test_dedup_pela_chave_mantem_a_primeira_janela(self):
        """A mesma decisão volta em outra janela com outra coluna diferente; fica a da primeira."""
        def fetch(i, _f):
            return pd.DataFrame({"cd_acordao": ["shared"], "janela": [i]})

        df = run_chunked_search(
            fetch, data_inicio="01/01/2022", data_fim="31/12/2024", dedup_key="cd_acordao",
            opcoes=OpcoesDaDivisao(max_anos=1),
        )
        assert df.to_dict("records") == [{"cd_acordao": "shared", "janela": "01/01/2022"}]

    def test_janela_sem_resultado_nao_muda_tipo_nem_ordem_das_colunas(self):
        """A busca vazia traz as colunas da busca com resultados, todas ``object``; fora da junção."""
        cheia = pd.DataFrame({"cd_acordao": ["a"], "n": [1], "data": pd.to_datetime(["2023-01-01"])})

        def fetch(i, _f):
            return cheia if i == "01/01/2023" else pd.DataFrame(columns=["data", "n", "cd_acordao"])

        df = run_chunked_search(
            fetch, data_inicio="01/01/2022", data_fim="31/12/2024", dedup_key="cd_acordao",
            opcoes=OpcoesDaDivisao(max_anos=1),
        )
        pd.testing.assert_frame_equal(df, cheia)

    def test_todas_as_janelas_sem_resultado_trazem_as_colunas_da_busca_vazia(self):
        def fetch(_i, _f):
            return pd.DataFrame(columns=["cd_acordao", "ementa"])

        df = run_chunked_search(
            fetch, data_inicio="01/01/2022", data_fim="31/12/2024", dedup_key="cd_acordao",
            opcoes=OpcoesDaDivisao(max_anos=1),
        )
        assert df.empty
        assert list(df.columns) == ["cd_acordao", "ementa"]

    def test_multi_window_partial_failure_raises_with_partial(self):
        def fetch(i, _f):
            if i == "01/01/2023":
                raise RuntimeError("boom")
            return pd.DataFrame({"cd_acordao": [f"a-{i}"]})

        with pytest.raises(ColetaParcialError, match="1 de 3 janela") as exc_info:
            run_chunked_search(
                fetch,
                data_inicio="01/01/2022",
                data_fim="31/12/2024",
                dedup_key="cd_acordao",
                opcoes=OpcoesDaDivisao(max_anos=1),
            )
        erro = exc_info.value
        # As janelas que passaram chegam no erro, e a que falhou fica nomeada.
        assert list(erro.resultado["cd_acordao"]) == ["a-01/01/2022", "a-01/01/2024"]
        assert [(i, f) for i, f, _ in erro.falhas] == [("01/01/2023", "31/12/2023")]
        assert isinstance(erro.__cause__, RuntimeError)

    def test_nota_da_falha_da_janela_entra_no_resumo(self):
        def fetch(i, _f):
            if i == "01/01/2023":
                raise com_nota(RuntimeError("boom"), "Os arquivos baixados ficaram em /tmp/x.")
            return pd.DataFrame({"cd_acordao": [f"a-{i}"]})

        with pytest.raises(ColetaParcialError) as exc_info:
            run_chunked_search(
                fetch, data_inicio="01/01/2022", data_fim="31/12/2024", dedup_key="cd_acordao",
                opcoes=OpcoesDaDivisao(max_anos=1),
            )
        assert "01/01/2023 a 31/12/2023: RuntimeError('boom') Os arquivos baixados ficaram em /tmp/x." in str(
            exc_info.value
        )

    def test_falha_numa_janela_e_busca_vazia_na_outra_traz_as_colunas_da_vazia(self):
        """Só uma tabela chega à junção, e a vazia dela dá as colunas do resultado parcial."""
        def fetch(i, _f):
            if i == "01/01/2023":
                raise RuntimeError("boom")
            return pd.DataFrame(columns=["cd_acordao", "ementa"])

        with pytest.raises(ColetaParcialError, match="1 de 2 janela") as exc_info:
            run_chunked_search(
                fetch, data_inicio="01/01/2022", data_fim="31/12/2023", dedup_key="cd_acordao",
                opcoes=OpcoesDaDivisao(max_anos=1),
            )
        assert exc_info.value.resultado.empty
        assert list(exc_info.value.resultado.columns) == ["cd_acordao", "ementa"]

    def test_janela_com_coleta_parcial_entra_no_resultado_com_o_que_leu(self):
        """Janela que leu parte das páginas (cjpg do TJSP, #460) é falha, mas o lido não se perde."""
        def fetch(i, _f):
            if i == "01/01/2023":
                raise ColetaParcialError(
                    "1 página perdida", resultado=pd.DataFrame({"cd_acordao": ["lida-2023"]}), falhas=[],
                )
            return pd.DataFrame({"cd_acordao": [f"a-{i}"]})

        with pytest.raises(ColetaParcialError, match=r"1 de 3 janela.*As 2 janela\(s\) que passaram") as exc_info:
            run_chunked_search(
                fetch,
                data_inicio="01/01/2022",
                data_fim="31/12/2024",
                dedup_key="cd_acordao",
                opcoes=OpcoesDaDivisao(max_anos=1),
            )
        erro = exc_info.value
        assert list(erro.resultado["cd_acordao"]) == ["a-01/01/2022", "lida-2023", "a-01/01/2024"]
        assert [(i, f) for i, f, _ in erro.falhas] == [("01/01/2023", "31/12/2023")]

    def test_coleta_parcial_sobrevive_a_pickle_e_copy(self):
        falhas: list[tuple[str | None, str | None, Exception]] = [("01/01/2013", "31/12/2013", RuntimeError("boom"))]
        erro = ColetaParcialError("x", resultado=pd.DataFrame({"cd_acordao": ["a"]}), falhas=falhas)
        for clone in (pickle.loads(pickle.dumps(erro)), copy.copy(erro)):
            assert str(clone) == "x"
            assert list(clone.resultado["cd_acordao"]) == ["a"]
            assert [(i, f, repr(exc)) for i, f, exc in clone.falhas] == [(i, f, repr(exc)) for i, f, exc in falhas]

    def test_coleta_parcial_com_retry_esgotado_sobrevive_a_pickle(self):
        # RetryExhaustedError é a falha mais comum de janela (5xx até o fim dos retries).
        falhas: list[tuple[str | None, str | None, Exception]] = [
            ("01/01/2013", "31/12/2013", RetryExhaustedError(503, 5)),
        ]
        clone = pickle.loads(pickle.dumps(ColetaParcialError("x", resultado=pd.DataFrame(), falhas=falhas)))
        exc = clone.falhas[0][2]
        assert isinstance(exc, RetryExhaustedError)
        assert (exc.status_code, exc.attempts, str(exc)) == (503, 5, str(falhas[0][2]))

    def test_all_windows_fail_raises_with_empty_partial(self):
        def fetch(_i, _f):
            raise RuntimeError("always fails")

        with pytest.raises(ColetaParcialError, match="3 de 3 janela") as exc_info:
            run_chunked_search(
                fetch,
                data_inicio="01/01/2022",
                data_fim="31/12/2024",
                dedup_key="cd_acordao",
            )
        # O parcial vazio ainda carrega a coluna de dedup, evitando KeyError
        # em codigo a jusante que faca resultado["cd_acordao"].
        assert exc_info.value.resultado.empty
        assert "cd_acordao" in exc_info.value.resultado.columns

    @pytest.mark.parametrize("cadeia", ["direta", "aninhada", "sem_cause"])
    def test_bloqueio_dentro_da_coleta_parcial_da_janela_encerra_as_seguintes(self, cadeia):
        """A janela que levanta coleta parcial por bloqueio anti-bot guarda o que leu e não deixa pedir as outras.

        O bloqueio é achado em qualquer ponto da cadeia (``causa_original``): no
        ``__cause__``, abaixo de outro parcial (a coleta parcial de uma etapa
        que virou a de outra) ou, sem ``__cause__``, na primeira falha.
        """
        pedidas: list[tuple[str | None, str | None]] = []
        lida = pd.DataFrame({"cd_acordao": ["a"]})

        def fetch(inicio, fim):
            pedidas.append((inicio, fim))
            bloqueio = BotChallengeBlockedError("TJXX", "https://portal.exemplo/consulta")
            if cadeia == "sem_cause":
                raise ColetaParcialError("a página 2 falhou", resultado=lida, falhas=[(None, None, bloqueio)])
            if cadeia == "aninhada":
                raise parcial_aninhado(bloqueio, lida)
            raise ColetaParcialError("a página 2 falhou", resultado=lida, falhas=[]) from bloqueio

        with pytest.raises(ColetaParcialError, match="3 de 3 janela") as exc_info:
            run_chunked_search(fetch, data_inicio="01/01/2022", data_fim="31/12/2024", dedup_key="cd_acordao")
        assert len(pedidas) == 1
        assert exc_info.value.resultado["cd_acordao"].tolist() == ["a"]

    def test_multi_window_with_paginas_raises(self):
        def fetch(_i, _f):
            return pd.DataFrame({"cd_acordao": ["a"]})

        with pytest.raises(ValueError, match=r"auto_chunk.*paginas"):
            run_chunked_search(
                fetch,
                data_inicio="01/01/2022",
                data_fim="31/12/2024",
                dedup_key="cd_acordao",
                opcoes=OpcoesDaDivisao(paginas=range(1, 3)),
            )

    def test_single_window_with_paginas_ok(self):
        # Janela curta: paginas pode coexistir (orquestrador é noop).
        def fetch(_i, _f):
            return pd.DataFrame({"cd_acordao": ["a"]})

        df = run_chunked_search(
            fetch,
            data_inicio="01/01/2024",
            data_fim="31/12/2024",
            dedup_key="cd_acordao",
            opcoes=OpcoesDaDivisao(paginas=range(1, 3)),
        )
        assert len(df) == 1

    def test_dedup_key_missing_skips_dedup(self):
        # Coluna ausente: parser não emitiu o key (e.g. tipo_decisao=monocratica).
        # Concatenação ocorre mas dedup é pulado.
        def fetch(i, _f):
            return pd.DataFrame({"outra": [f"v-{i}"]})

        df = run_chunked_search(
            fetch,
            data_inicio="01/01/2022",
            data_fim="31/12/2024",
            dedup_key="cd_acordao",
        )
        assert len(df) == 3  # 3 janelas, 1 linha cada
