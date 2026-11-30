"""Tests for the parameter normalization utilities."""
import itertools
import warnings

import numpy as np
import pandas as pd
import pytest

from juscraper.core.exceptions import ColetaParcialError
from juscraper.utils.deprecacao import (
    buscar_em_de_inteiro_teor,
    pop_deprecated_alias,
    resolve_buscar_em,
    resolve_deprecated_alias,
    resolve_deprecated_value,
    warn_unsupported,
)
from juscraper.utils.params import (
    iter_date_windows,
    normalize_datas,
    normalize_paginas,
    normalize_pesquisa,
    run_chunked_search,
    validate_intervalo_datas,
)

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

    def test_from_query_deprecated(self):
        kwargs = {"query": "teste"}
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            result = normalize_pesquisa(**kwargs)
        assert result == "teste"
        assert len(w) == 1
        assert issubclass(w[0].category, DeprecationWarning)
        assert "query" in str(w[0].message)

    def test_from_termo_deprecated(self):
        kwargs = {"termo": "teste"}
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            result = normalize_pesquisa(**kwargs)
        assert result == "teste"
        assert len(w) == 1
        assert issubclass(w[0].category, DeprecationWarning)
        assert "termo" in str(w[0].message)

    def test_conflict_pesquisa_and_query(self):
        with pytest.raises(ValueError, match=r"pesquisa.*query"):
            normalize_pesquisa(pesquisa="a", query="b")

    def test_conflict_pesquisa_and_termo(self):
        with pytest.raises(ValueError, match=r"pesquisa.*termo"):
            normalize_pesquisa(pesquisa="a", termo="b")

    def test_missing(self):
        with pytest.raises(TypeError, match="pesquisa"):
            normalize_pesquisa()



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

    def test_canonical_none_does_not_conflict_with_deprecated_alias(self):
        with pytest.warns(DeprecationWarning, match="'data_julgamento_de'"):
            result = normalize_datas(
                data_julgamento_inicio=None,
                data_julgamento_de="01/01/2023",
            )

        assert result == {
            "data_julgamento_inicio": "01/01/2023",
            "data_julgamento_fim": None,
            "data_publicacao_inicio": None,
            "data_publicacao_fim": None,
        }

    def test_deprecated_de_ate(self):
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            result = normalize_datas(
                data_julgamento_de="01/01/2023",
                data_julgamento_ate="31/12/2023",
            )
        assert result["data_julgamento_inicio"] == "01/01/2023"
        assert result["data_julgamento_fim"] == "31/12/2023"
        assert len(w) == 2
        assert all(issubclass(x.category, DeprecationWarning) for x in w)

    def test_generic_alias(self):
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            result = normalize_datas(
                data_inicio="01/01/2023",
                data_fim="31/12/2023",
            )
        assert result["data_julgamento_inicio"] == "01/01/2023"
        assert result["data_julgamento_fim"] == "31/12/2023"
        assert len(w) == 2

    def test_conflict_generic_and_specific(self):
        with pytest.raises(ValueError, match=r"data_inicio.*data_julgamento_inicio"):
            normalize_datas(
                data_inicio="01/01/2023",
                data_julgamento_inicio="01/01/2023",
            )

    def test_conflict_deprecated_and_canonical(self):
        with pytest.raises(ValueError, match=r"data_julgamento_de.*data_julgamento_inicio"):
            normalize_datas(
                data_julgamento_de="01/01/2023",
                data_julgamento_inicio="01/01/2023",
            )

    def test_conflict_two_aliases_same_canonical_inicio(self):
        # Reprodução literal da issue #193: usuário passou só aliases (não
        # passou o canônico). A mensagem deve citar os dois aliases que ele
        # de fato escreveu, e o canônico só aparece como sugestão.
        # Adicionalmente trava: nenhum DeprecationWarning é emitido antes
        # do raise. A colisão é erro do chamador, não evento de migração;
        # emitir warning + raise no mesmo fluxo confunde o tracebacks.
        with warnings.catch_warnings(record=True) as captured:
            warnings.simplefilter("always")
            with pytest.raises(ValueError) as excinfo:
                normalize_datas(
                    data_julgamento_de="02/01/2023",
                    data_inicio="01/01/2023",
                )
        assert not any(
            issubclass(w.category, DeprecationWarning) for w in captured
        ), "colisão alias+alias não deve emitir DeprecationWarning antes do raise"
        msg = str(excinfo.value)
        assert "'data_julgamento_de'" in msg
        assert "'data_inicio'" in msg
        # canônico aparece apenas no trecho "Use apenas 'X'"; antes desse
        # trecho a mensagem só pode citar o que o usuário escreveu.
        antes_use_apenas, _, depois = msg.partition("Use apenas")
        assert "'data_julgamento_inicio'" not in antes_use_apenas
        assert "'data_julgamento_inicio'" in depois

    def test_conflict_two_aliases_same_canonical_fim(self):
        with pytest.raises(ValueError) as excinfo:
            normalize_datas(
                data_julgamento_ate="31/12/2023",
                data_fim="30/12/2023",
            )
        msg = str(excinfo.value)
        assert "'data_julgamento_ate'" in msg
        assert "'data_fim'" in msg
        antes_use_apenas, _, _ = msg.partition("Use apenas")
        assert "'data_julgamento_fim'" not in antes_use_apenas

    def test_conflict_three_sources_same_canonical(self):
        # Canônico + alias _de + alias genérico → mensagem cita os três.
        with pytest.raises(ValueError) as excinfo:
            normalize_datas(
                data_julgamento_inicio="01/01/2023",
                data_julgamento_de="02/01/2023",
                data_inicio="03/01/2023",
            )
        assert str(excinfo.value) == (
            "Não é possível passar 'data_julgamento_inicio', "
            "'data_julgamento_de' e 'data_inicio' ao mesmo tempo. "
            "Use apenas 'data_julgamento_inicio'."
        )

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
        validate_intervalo_datas(inicio, fim, max_anos=1)

    @pytest.mark.parametrize(
        ("inicio", "fim"),
        # 365 dias sem 29/02 (o eSAJ responde 404) e 366 dias: os dois alcançam o aniversário.
        [("01/01/2013", "01/01/2014"), ("01/01/2013", "02/01/2014"), ("29/02/2016", "28/02/2017")],
    )
    def test_max_anos_rejeita_fim_no_aniversario(self, inicio, fim):
        with pytest.raises(ValueError, match="no máximo 1 ano"):
            validate_intervalo_datas(inicio, fim, max_anos=1)

    def test_max_anos_dica_de_auto_chunk_so_em_julgamento(self):
        # O auto-chunk só divide julgamento: sugeri-lo em publicação não ajudaria.
        # A dica aponta para cjsg()/cjpg(), que é onde há auto-chunk; *_download não divide.
        with pytest.raises(ValueError, match=r"use cjsg\(\)/cjpg\(\) com auto_chunk=True"):
            validate_intervalo_datas("01/01/2013", "01/01/2014", max_anos=1, rotulo="data_julgamento")
        with pytest.raises(ValueError) as exc_info:
            validate_intervalo_datas("01/01/2013", "01/01/2014", max_anos=1, rotulo="data_publicacao")
        assert "auto_chunk" not in str(exc_info.value)

    def test_rotulo_in_message(self):
        with pytest.raises(ValueError, match="data_julgamento_inicio"):
            validate_intervalo_datas(
                "01/01/2020",
                "31/12/2021",
                rotulo="data_julgamento",
            )

    def test_inicio_after_fim_raises(self):
        with pytest.raises(ValueError, match="posterior"):
            validate_intervalo_datas("31/12/2023", "01/01/2023")

    def test_invalid_format_raises(self):
        with pytest.raises(ValueError, match="Formato esperado"):
            validate_intervalo_datas("2020-01-01", "31/12/2020")

    def test_invalid_fim_format_raises(self):
        with pytest.raises(ValueError, match="data_fim"):
            validate_intervalo_datas("01/01/2020", "2020-12-31", rotulo="data")

    def test_custom_max_dias(self):
        # 31 days allowed, 32 not.
        validate_intervalo_datas(
            "01/01/2023", "01/02/2023", max_dias=31
        )
        with pytest.raises(ValueError, match="no máximo 31 dias"):
            validate_intervalo_datas(
                "01/01/2023", "02/02/2023", max_dias=31
            )

    def test_default_origem_esaj(self):
        with pytest.raises(ValueError, match="O eSAJ aceita no máximo"):
            validate_intervalo_datas("01/01/2020", "31/12/2021")

    def test_custom_origem(self):
        with pytest.raises(ValueError, match="O TJRS aceita no máximo"):
            validate_intervalo_datas(
                "01/01/2020", "31/12/2021", origem="O TJRS"
            )


# --- warn_unsupported ---

class TestWarnUnsupported:

    def test_emits_warning(self):
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            warn_unsupported("data_julgamento_inicio", "TJDFT")
        assert len(w) == 1
        assert issubclass(w[0].category, UserWarning)
        assert "TJDFT" in str(w[0].message)
        assert "data_julgamento_inicio" in str(w[0].message)


# --- pop_deprecated_alias ---

class TestPopDeprecatedAlias:

    def test_absent_returns_none(self):
        kwargs = {"outro": "x"}
        assert pop_deprecated_alias(kwargs, "magistrado", "relator") is None
        assert kwargs == {"outro": "x"}

    def test_present_pops_and_warns(self):
        kwargs = {"magistrado": "Fulano"}
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            result = pop_deprecated_alias(kwargs, "magistrado", "relator")
        assert result == "Fulano"
        assert "magistrado" not in kwargs
        assert len(w) == 1
        assert issubclass(w[0].category, DeprecationWarning)
        assert "magistrado" in str(w[0].message)
        assert "relator" in str(w[0].message)


# --- resolve_deprecated_alias ---

class TestResolveDeprecatedAlias:

    def test_alias_absent_returns_current(self):
        kwargs: dict = {}
        result = resolve_deprecated_alias(kwargs, "magistrado", "relator", "Beltrana")
        assert result == "Beltrana"

    def test_alias_absent_with_none_current(self):
        kwargs: dict = {}
        result = resolve_deprecated_alias(kwargs, "magistrado", "relator", None)
        assert result is None

    def test_alias_present_canonical_unset_returns_alias(self):
        kwargs = {"magistrado": "Fulano"}
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            result = resolve_deprecated_alias(kwargs, "magistrado", "relator", None)
        assert result == "Fulano"
        assert "magistrado" not in kwargs
        assert len(w) == 1
        assert issubclass(w[0].category, DeprecationWarning)

    def test_collision_raises(self):
        kwargs = {"magistrado": "Fulano"}
        with warnings.catch_warnings():
            warnings.simplefilter("always")
            with pytest.raises(ValueError, match=r"relator.*magistrado"):
                resolve_deprecated_alias(kwargs, "magistrado", "relator", "Beltrana")

    def test_custom_sentinel_empty_string(self):
        """Para clients que usam ``str = ""`` como default (TJPB/TJRN/TJRO)."""
        kwargs = {"nr_processo": "0000000-00.2024.8.15.0001"}
        with warnings.catch_warnings(record=True):
            warnings.simplefilter("always")
            result = resolve_deprecated_alias(
                kwargs, "nr_processo", "numero_processo", "", sentinel=""
            )
        assert result == "0000000-00.2024.8.15.0001"

    def test_custom_sentinel_collision(self):
        kwargs = {"nr_processo": "A"}
        with warnings.catch_warnings():
            warnings.simplefilter("always")
            with pytest.raises(ValueError, match=r"numero_processo.*nr_processo"):
                resolve_deprecated_alias(
                    kwargs, "nr_processo", "numero_processo", "B", sentinel=""
                )

    def test_custom_sentinel_empty_current_not_collision(self):
        """``current_value=""`` com sentinel=="" nao colide — trata como nao setado."""
        kwargs = {"nr_processo": "X"}
        with warnings.catch_warnings(record=True):
            warnings.simplefilter("always")
            result = resolve_deprecated_alias(
                kwargs, "nr_processo", "numero_processo", "", sentinel=""
            )
        assert result == "X"


@pytest.mark.parametrize("nome", ["pop_deprecated_alias", "resolve_deprecated_alias", "warn_unsupported"])
def test_params_reexporta_helpers_de_deprecacao(nome: str) -> None:
    """``juscraper.utils.params`` segue expondo os helpers que foram para ``deprecacao``."""
    from juscraper.utils import deprecacao, params

    assert getattr(params, nome) is getattr(deprecacao, nome)


# --- resolve_deprecated_value ---

_SUBSTITUTOS = {"2": 151}
_MENSAGEM = "x={antigo!r} esta deprecado; use x={novo}."


class TestResolveDeprecatedValue:

    @pytest.mark.parametrize("valor", [0, "151", None, [2], 2.0, True])
    def test_valor_fora_do_mapa_volta_sem_aviso(self, valor):
        """A busca e por ``str(valor)``: ``2.0`` e ``[2]`` nao casam com ``"2"``."""
        assert resolve_deprecated_value(valor, _SUBSTITUTOS, _MENSAGEM) is valor

    @pytest.mark.parametrize("valor", [2, "2", np.int64(2)])
    def test_valor_deprecado_vira_o_novo_com_aviso(self, valor):
        with pytest.warns(DeprecationWarning, match="esta deprecado") as avisos:
            resultado = resolve_deprecated_value(valor, _SUBSTITUTOS, _MENSAGEM)
        assert resultado == 151
        assert len(avisos) == 1
        assert str(avisos[0].message) == f"x={valor!r} esta deprecado; use x=151."
        assert avisos[0].filename == __file__


# --- resolve_buscar_em ---

_E_I = {"E": "ementa", "I": "inteiro_teor"}


class TestResolveBuscarEm:

    @pytest.mark.parametrize(
        ("kwargs", "buscar_em", "valores"),
        [({}, None, None), ({"x": 1}, None, _E_I), ({"buscar_em": "ementa"}, None, _E_I), ({}, "ementa", _E_I)],
    )
    def test_sem_alias_nem_valor_antigo_nao_avisa(self, recwarn, kwargs, buscar_em, valores):
        esperado = dict(kwargs) | ({"buscar_em": buscar_em} if buscar_em else {})
        resolve_buscar_em(kwargs, "campo", buscar_em, valores)
        assert kwargs == esperado
        assert not recwarn.list

    @pytest.mark.parametrize(
        ("antigo", "novo"),
        [(True, "inteiro_teor"), (False, "ementa"), (1, "inteiro_teor"), ("true", "inteiro_teor"), ("no", "ementa")],
    )
    def test_alias_converte_o_valor_com_aviso(self, antigo, novo):
        """``inteiro_teor`` e lido como o ``bool`` do schema antigo."""
        kwargs = {"inteiro_teor": antigo, "outro": 1}
        with pytest.warns(DeprecationWarning, match="inteiro_teor") as avisos:
            resolve_buscar_em(kwargs, "inteiro_teor", valores=buscar_em_de_inteiro_teor)
        assert kwargs == {"buscar_em": novo, "outro": 1}
        assert len(avisos) == 1
        assert str(avisos[0].message) == (
            f"O parâmetro 'inteiro_teor' está deprecado. Use buscar_em={novo!r} em vez de inteiro_teor={antigo!r}."
        )
        assert avisos[0].filename == __file__

    @pytest.mark.parametrize(("valor", "valores"), [("X", _E_I), ([1], _E_I), ("sim", buscar_em_de_inteiro_teor)])
    def test_alias_com_valor_desconhecido_segue_igual_e_aviso_nao_sugere_valor(self, valor, valores):
        """O schema recusa o valor; o aviso nao aponta um ``buscar_em`` que tambem seria recusado."""
        kwargs = {"campo": valor}
        with pytest.warns(DeprecationWarning, match=r"'campo' está deprecado. Use 'buscar_em'.$"):
            resolve_buscar_em(kwargs, "campo", valores=valores)
        assert kwargs == {"buscar_em": valor}

    def test_alias_sem_valores_mantem_o_valor(self):
        kwargs = {"campo": "numero"}
        with pytest.warns(DeprecationWarning, match="'campo' está deprecado. Use 'buscar_em', com o mesmo valor."):
            resolve_buscar_em(kwargs, "campo")
        assert kwargs == {"buscar_em": "numero"}

    @pytest.mark.parametrize(
        ("buscar_em", "valores", "novo"),
        [("I", _E_I, "inteiro_teor"), (True, buscar_em_de_inteiro_teor, "inteiro_teor")],
    )
    def test_valor_antigo_em_buscar_em_e_convertido_com_aviso(self, buscar_em, valores, novo):
        """O parametro antigo passado por posicao chega em ``buscar_em``."""
        kwargs: dict = {}
        with pytest.warns(DeprecationWarning, match=f"buscar_em={buscar_em!r} é valor do parâmetro deprecado"):
            resolve_buscar_em(kwargs, "campo", buscar_em, valores)
        assert kwargs == {"buscar_em": novo}

    @pytest.mark.parametrize(
        ("kwargs", "buscar_em", "valores"),
        [({"buscar_em": "I"}, None, _E_I), ({}, "1", buscar_em_de_inteiro_teor), ({}, "y", buscar_em_de_inteiro_teor)],
    )
    def test_valor_antigo_so_e_convertido_no_argumento_e_bool_so_como_bool(self, recwarn, kwargs, buscar_em, valores):
        """Em ``kwargs`` o nome antigo nunca foi posicional; ``"1"`` nao e o ``bool`` antigo."""
        valor = buscar_em or kwargs["buscar_em"]
        resolve_buscar_em(kwargs, "campo", buscar_em, valores)
        assert kwargs == {"buscar_em": valor}
        assert not recwarn.list

    @pytest.mark.parametrize("no_argumento", [True, False])
    def test_alias_e_buscar_em_juntos_levanta_sem_aviso(self, recwarn, no_argumento):
        kwargs = {"campo": "E"} if no_argumento else {"campo": "E", "buscar_em": "ementa"}
        with pytest.raises(ValueError, match="'buscar_em' e 'campo' ao mesmo tempo"):
            resolve_buscar_em(kwargs, "campo", "ementa" if no_argumento else None, _E_I)
        assert not recwarn.list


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
        from datetime import datetime
        for prev, nxt in itertools.pairwise(windows):
            assert prev[1] is not None and nxt[0] is not None
            prev_fim = datetime.strptime(prev[1], "%d/%m/%Y")
            nxt_ini = datetime.strptime(nxt[0], "%d/%m/%Y")
            assert (nxt_ini - prev_fim).days == 1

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
        from datetime import datetime, timedelta
        fmt = "%d/%m/%Y"
        windows = list(iter_date_windows(inicio, "31/12/2026", max_anos=1))
        datas = [(datetime.strptime(str(i), fmt), datetime.strptime(str(f), fmt)) for i, f in windows]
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
        def fetch(i, f):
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
        def fetch(i, f):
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

    def test_janela_sem_resultado_nao_muda_tipo_nem_ordem_das_colunas(self):
        """A busca vazia traz as colunas da busca com resultados, todas ``object``; fora da junção."""
        cheia = pd.DataFrame({"cd_acordao": ["a"], "n": [1], "data": pd.to_datetime(["2023-01-01"])})

        def fetch(i, f):
            return cheia if i == "01/01/2023" else pd.DataFrame(columns=["data", "n", "cd_acordao"])

        df = run_chunked_search(
            fetch, data_inicio="01/01/2022", data_fim="31/12/2024", dedup_key="cd_acordao", max_anos=1,
        )
        pd.testing.assert_frame_equal(df, cheia)

    def test_todas_as_janelas_sem_resultado_trazem_as_colunas_da_busca_vazia(self):
        def fetch(i, f):
            return pd.DataFrame(columns=["cd_acordao", "ementa"])

        df = run_chunked_search(
            fetch, data_inicio="01/01/2022", data_fim="31/12/2024", dedup_key="cd_acordao", max_anos=1,
        )
        assert df.empty
        assert list(df.columns) == ["cd_acordao", "ementa"]

    def test_multi_window_partial_failure_raises_with_partial(self):
        def fetch(i, f):
            if i == "01/01/2023":
                raise RuntimeError("boom")
            return pd.DataFrame({"cd_acordao": [f"a-{i}"]})

        with pytest.raises(ColetaParcialError, match="1 de 3 janela") as exc_info:
            run_chunked_search(
                fetch,
                data_inicio="01/01/2022",
                data_fim="31/12/2024",
                dedup_key="cd_acordao",
                max_anos=1,
            )
        erro = exc_info.value
        # As janelas que passaram chegam no erro, e a que falhou fica nomeada.
        assert list(erro.resultado["cd_acordao"]) == ["a-01/01/2022", "a-01/01/2024"]
        assert [(i, f) for i, f, _ in erro.falhas] == [("01/01/2023", "31/12/2023")]
        assert isinstance(erro.__cause__, RuntimeError)

    def test_janela_com_coleta_parcial_entra_no_resultado_com_o_que_leu(self):
        """Janela que leu parte das páginas (cjpg do TJSP, #460) é falha, mas o lido não se perde."""
        def fetch(i, f):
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
                max_anos=1,
            )
        erro = exc_info.value
        assert list(erro.resultado["cd_acordao"]) == ["a-01/01/2022", "lida-2023", "a-01/01/2024"]
        assert [(i, f) for i, f, _ in erro.falhas] == [("01/01/2023", "31/12/2023")]

    def test_coleta_parcial_sobrevive_a_pickle_e_copy(self):
        import copy
        import pickle
        falhas: list[tuple[str | None, str | None, Exception]] = [("01/01/2013", "31/12/2013", RuntimeError("boom"))]
        erro = ColetaParcialError("x", resultado=pd.DataFrame({"cd_acordao": ["a"]}), falhas=falhas)
        for clone in (pickle.loads(pickle.dumps(erro)), copy.copy(erro)):
            assert str(clone) == "x"
            assert list(clone.resultado["cd_acordao"]) == ["a"]
            assert [(i, f, repr(exc)) for i, f, exc in clone.falhas] == [(i, f, repr(exc)) for i, f, exc in falhas]

    def test_coleta_parcial_com_retry_esgotado_sobrevive_a_pickle(self):
        # RetryExhaustedError é a falha mais comum de janela (5xx até o fim dos retries).
        import pickle

        from juscraper.core.exceptions import RetryExhaustedError
        falhas: list[tuple[str | None, str | None, Exception]] = [
            ("01/01/2013", "31/12/2013", RetryExhaustedError(503, 5)),
        ]
        clone = pickle.loads(pickle.dumps(ColetaParcialError("x", resultado=pd.DataFrame(), falhas=falhas)))
        exc = clone.falhas[0][2]
        assert isinstance(exc, RetryExhaustedError)
        assert (exc.status_code, exc.attempts, str(exc)) == (503, 5, str(falhas[0][2]))

    def test_all_windows_fail_raises_with_empty_partial(self):
        def fetch(i, f):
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

    def test_multi_window_with_paginas_raises(self):
        def fetch(i, f):
            return pd.DataFrame({"cd_acordao": ["a"]})

        with pytest.raises(ValueError, match=r"auto_chunk.*paginas"):
            run_chunked_search(
                fetch,
                data_inicio="01/01/2022",
                data_fim="31/12/2024",
                dedup_key="cd_acordao",
                paginas=range(1, 3),
            )

    def test_single_window_with_paginas_ok(self):
        # Janela curta: paginas pode coexistir (orquestrador é noop).
        def fetch(i, f):
            return pd.DataFrame({"cd_acordao": ["a"]})

        df = run_chunked_search(
            fetch,
            data_inicio="01/01/2024",
            data_fim="31/12/2024",
            dedup_key="cd_acordao",
            paginas=range(1, 3),
        )
        assert len(df) == 1

    def test_dedup_key_missing_skips_dedup(self):
        # Coluna ausente: parser não emitiu o key (e.g. tipo_decisao=monocratica).
        # Concatenação ocorre mas dedup é pulado.
        def fetch(i, f):
            return pd.DataFrame({"outra": [f"v-{i}"]})

        df = run_chunked_search(
            fetch,
            data_inicio="01/01/2022",
            data_fim="31/12/2024",
            dedup_key="cd_acordao",
        )
        assert len(df) == 3  # 3 janelas, 1 linha cada
