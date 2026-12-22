"""Unit tests for the canonical input-validation pipeline (cjsg/cjpg)."""
from __future__ import annotations

import warnings
from datetime import date, datetime
from typing import ClassVar

import pytest
from pydantic import ConfigDict, ValidationError

from juscraper.schemas.cjsg import SearchBase
from juscraper.schemas.mixins import DataJulgamentoMixin, DataPublicacaoMixin, RetomadaMixin
from juscraper.utils.params import (
    OpcoesDoIntervalo,
    apply_input_pipeline_search,
    raise_on_extra_kwargs,
    validate_intervalo_datas,
)
from tests._helpers import ALIASES_REMOVIDOS, assert_unknown_kwarg_raises


class _SchemaSimples(SearchBase):
    """Schema minimo para testar o pipeline (sem filtros de data)."""

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)
    relator: str = ""


class _SchemaComJulgamento(SearchBase, DataJulgamentoMixin):
    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)


class _SchemaComAmbas(SearchBase, DataJulgamentoMixin, DataPublicacaoMixin):
    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)


class _SchemaIsoBackend(SearchBase, DataJulgamentoMixin):
    """Schema com BACKEND_DATE_FORMAT ISO (igual aos tribunais 1C-a)."""

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)
    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"


_ROTULO = "Test.cjsg()"


def _pipeline_simples(**kwargs):
    """Adapta o pipeline sobre ``_SchemaSimples`` a ``assert_unknown_kwarg_raises``."""
    apply_input_pipeline_search(
        _SchemaSimples, _ROTULO,
        pesquisa="x", paginas=1, kwargs=kwargs,
    )


def test_apply_input_pipeline_returns_validated_model():
    inp = apply_input_pipeline_search(
        _SchemaSimples,
        "Test.cjsg()",
        pesquisa="dano moral",
        paginas=2,
        kwargs={},
        relator="FULANO",
    )

    assert inp.pesquisa == "dano moral"
    assert inp.paginas == range(1, 3)
    assert inp.relator == "FULANO"


def test_apply_input_pipeline_int_paginas_normalized_to_range():
    inp = apply_input_pipeline_search(
        _SchemaSimples, "Test.cjsg()",
        pesquisa="x", paginas=5, kwargs={},
    )
    assert inp.paginas == range(1, 6)


def test_apply_input_pipeline_unknown_kwarg_raises_typeerror():
    assert_unknown_kwarg_raises(_pipeline_simples, "kwarg_inventado", rotulo=_ROTULO)


def test_apply_input_pipeline_multiple_unknown_kwargs_listed():
    assert_unknown_kwarg_raises(_pipeline_simples, ["foo", "bar"], rotulo=_ROTULO, sugestao=False)


def test_apply_input_pipeline_invalid_date_interval_raises_valueerror_when_max_dias_set():
    kwargs = {
        "data_julgamento_inicio": "01/01/2024",
        "data_julgamento_fim": "01/01/2026",  # > 366 dias
    }
    with pytest.raises(ValueError, match=r"aceita no máximo"):
        apply_input_pipeline_search(
            _SchemaComJulgamento, "Test.cjsg()",
            pesquisa="x", paginas=1, kwargs=kwargs,
            max_dias=366, origem_mensagem="O eSAJ",
        )


def test_apply_input_pipeline_inicio_after_fim_raises_valueerror():
    kwargs = {
        "data_julgamento_inicio": "31/12/2024",
        "data_julgamento_fim": "01/01/2024",
    }
    with pytest.raises(ValueError, match=r"posterior"):
        apply_input_pipeline_search(
            _SchemaComJulgamento, "Test.cjsg()",
            pesquisa="x", paginas=1, kwargs=kwargs,
        )


def test_apply_input_pipeline_data_filter_on_schema_without_mixin_raises_typeerror():
    """Schema sem mixin de data deve rejeitar kwargs de data como extra_forbidden.

    Auto-fill (refs bug TJSP cjpg) é gated por ``schema_cls.model_fields`` —
    schemas sem ``DataJulgamentoMixin`` não disparam fill nem warning, deixam
    o ``extra_forbidden`` virar ``TypeError`` direto.
    """
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        assert_unknown_kwarg_raises(
            _pipeline_simples, "data_julgamento_inicio",
            valor="01/01/2024", rotulo=_ROTULO,
        )

    assert not any(issubclass(warning.category, UserWarning) for warning in caught)


def test_apply_input_pipeline_kwargs_dict_is_consumed_in_place():
    kwargs = {"data_julgamento_inicio": "01/01/2024", "data_julgamento_fim": "31/01/2024"}
    inp = apply_input_pipeline_search(
        _SchemaComJulgamento, "Test.cjsg()",
        pesquisa="x", paginas=1, kwargs=kwargs,
    )
    # pop_datas_canonicas tira as datas do kwargs de quem chama
    assert inp.data_julgamento_inicio == "01/01/2024"
    assert "data_julgamento_inicio" not in kwargs
    assert "data_julgamento_fim" not in kwargs


def _pipeline_com_ambas(**kwargs):
    return apply_input_pipeline_search(
        _SchemaComAmbas, _ROTULO, pesquisa="x", paginas=1, kwargs=kwargs, conferir_pesquisa=True,
    )


def test_apply_input_pipeline_aliases_removidos_levantam_typeerror():
    """Os aliases de busca e de data saíram na 0.7.0: chegam ao schema e levantam ``TypeError``."""
    assert_unknown_kwarg_raises(_pipeline_com_ambas, ALIASES_REMOVIDOS, rotulo=_ROTULO)


def test_apply_input_pipeline_validates_julgamento_before_publicacao():
    kwargs = {
        "data_julgamento_inicio": "invalid-julgamento",
        "data_julgamento_fim": "also-invalid-julgamento",
        "data_publicacao_inicio": "invalid-publicacao",
        "data_publicacao_fim": "also-invalid-publicacao",
    }

    with pytest.raises(ValueError, match="'data_julgamento_inicio' inválida") as exc_info:
        apply_input_pipeline_search(
            _SchemaComAmbas,
            "Test.cjsg()",
            pesquisa="x",
            paginas=1,
            kwargs=kwargs,
        )

    assert "data_julgamento_inicio" in str(exc_info.value)
    assert "data_publicacao" not in str(exc_info.value)


def test_raise_on_extra_kwargs_passes_through_when_other_errors_present():
    """Quando o mix de erros nao e puro extra_forbidden, o helper nao levanta TypeError.

    Espera-se que o caller relevante o erro original.
    """

    class _S(SearchBase):
        model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)

    try:
        # Dispara extra_forbidden AND missing-required (pesquisa)
        _S.model_validate({"extra": "x"})
    except ValidationError as exc:
        # erro misto -> nao deve levantar
        raise_on_extra_kwargs(exc, "Test")
    else:
        pytest.fail("Schema should have raised ValidationError")


def test_raise_on_extra_kwargs_raises_typeerror_for_pure_extra_forbidden():
    class _S(SearchBase):
        model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)

    with pytest.raises(ValidationError) as erro:
        _S.model_validate({"pesquisa": "x", "extra": "y"})

    # Sem ``schema_cls``, nenhuma sugestão: a mensagem termina no nome.
    assert_unknown_kwarg_raises(
        lambda **_: raise_on_extra_kwargs(erro.value, "Test"), "extra", rotulo="Test", sugestao=False
    )


class _SchemaSoPublicacaoIso(SearchBase, DataPublicacaoMixin):
    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)
    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"


def test_pipeline_trata_o_par_de_publicacao_sem_o_de_julgamento_no_formato_do_backend():
    """Sem o par de julgamento no schema, o de publicação ainda é convertido e completado."""
    with pytest.warns(UserWarning, match=r"'data_publicacao_inicio' não foi informada -- assumindo '1990-01-01'"):
        modelo = apply_input_pipeline_search(
            _SchemaSoPublicacaoIso, "Test.cjsg()", pesquisa="x", paginas=1, kwargs={"data_publicacao_fim": "01/03/2024"}
        )

    assert (modelo.data_publicacao_inicio, modelo.data_publicacao_fim) == ("1990-01-01", "2024-03-01")


def test_pipeline_usa_o_fim_nominal_quando_o_inicio_nominal_e_none():
    with pytest.warns(UserWarning, match="'data_julgamento_inicio' não foi informada"):
        modelo = apply_input_pipeline_search(
            _SchemaComJulgamento, "Test.cjsg()", pesquisa="x", paginas=1, kwargs={},
            data_julgamento_inicio=None, data_julgamento_fim="31/12/2024",
        )

    assert modelo.data_julgamento_fim == "31/12/2024"


def test_pipeline_sugere_o_filtro_de_nome_parecido():
    """O nome digitado errado vem com o campo do schema mais parecido."""
    with pytest.raises(TypeError, match=r"'data_juglamento_inicio' \(você quis dizer 'data_julgamento_inicio'\?\)"):
        _pipeline_com_ambas(data_juglamento_inicio="01/01/2024")


class _SchemaComRetomada(SearchBase, RetomadaMixin):
    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)


def test_pipeline_aponta_retomada_para_diretorio():
    """``diretorio`` fora do eSAJ aponta ``retomada``, que grava a coleta numa pasta (#134)."""
    with pytest.raises(TypeError, match=r"'diretorio' \(para gravar a coleta numa pasta, use 'retomada'\)"):
        apply_input_pipeline_search(
            _SchemaComRetomada, _ROTULO, pesquisa="x", paginas=1, kwargs={"diretorio": "pasta"},
        )


def test_pipeline_sem_retomada_nao_sugere_retomada_para_diretorio():
    """Sem ``retomada`` no schema, ``diretorio`` sai como nome desconhecido comum."""
    with pytest.raises(TypeError, match=r"got unexpected keyword argument\(s\): 'diretorio'$"):
        _pipeline_simples(diretorio="pasta")


# --- Cobertura adicional pos-review do PR #135 ---------------------------


def test_apply_input_pipeline_pesquisa_vazia_aceita():
    """TJSP cjpg aceita pesquisa='' — o helper nao deve interferir."""
    inp = apply_input_pipeline_search(
        _SchemaSimples, "Test.cjpg()",
        pesquisa="", paginas=1, kwargs={},
    )
    assert inp.pesquisa == ""


def test_apply_input_pipeline_paginas_range_passthrough():
    inp = apply_input_pipeline_search(
        _SchemaSimples, "Test.cjsg()",
        pesquisa="x", paginas=range(1, 4), kwargs={},
    )
    assert inp.paginas == range(1, 4)


def test_apply_input_pipeline_paginas_list_passthrough():
    inp = apply_input_pipeline_search(
        _SchemaSimples, "Test.cjsg()",
        pesquisa="x", paginas=[1, 3, 5], kwargs={},
    )
    assert inp.paginas == [1, 3, 5]


def test_apply_input_pipeline_paginas_none_passthrough():
    inp = apply_input_pipeline_search(
        _SchemaSimples, "Test.cjsg()",
        pesquisa="x", paginas=None, kwargs={},
    )
    assert inp.paginas is None


def test_apply_input_pipeline_single_bound_data_autopreenche_fim():
    """Só ``_inicio`` passado: pipeline preenche ``_fim=hoje`` (refs bug TJSP cjpg).

    Antes o single-bound era no-op em ``validate_intervalo_datas`` e o
    backend recebia ``dtFim=`` vazio, levando o paginador a iterar sobre
    dezenas de milhares de páginas. Agora o auto-fill no pipeline preenche
    ``_fim`` com a data atual e emite ``UserWarning``.
    """
    hoje = date.today().strftime("%d/%m/%Y")  # noqa: DTZ011 - o pipeline preenche com a data local
    kwargs = {"data_julgamento_inicio": "01/01/2024"}
    with pytest.warns(UserWarning, match=r"data_julgamento_fim"):
        inp = apply_input_pipeline_search(
            _SchemaComJulgamento, "Test.cjsg()",
            pesquisa="x", paginas=1, kwargs=kwargs,
            # max_dias=None para o teste não esbarrar na janela de 366d
            # (auto-fill preenche com hoje, e a janela 2024→hoje pode passar de 366d)
        )
    assert inp.data_julgamento_inicio == "01/01/2024"
    assert inp.data_julgamento_fim == hoje


def test_apply_input_pipeline_single_bound_data_fim_autopreenche_inicio():
    """Só ``_fim`` passado: pipeline preenche ``_inicio="01/01/1990"``."""
    kwargs = {"data_julgamento_fim": "31/12/2024"}
    with pytest.warns(UserWarning, match=r"01/01/1990"):
        inp = apply_input_pipeline_search(
            _SchemaComJulgamento, "Test.cjsg()",
            pesquisa="x", paginas=1, kwargs=kwargs,
        )
    assert inp.data_julgamento_inicio == "01/01/1990"
    assert inp.data_julgamento_fim == "31/12/2024"


def test_apply_input_pipeline_max_dias_none_aceita_janela_grande():
    """max_dias=None (default) aceita janelas arbitrarias mas ainda valida ordem."""
    kwargs = {
        "data_julgamento_inicio": "01/01/2020",
        "data_julgamento_fim": "31/12/2024",  # ~5 anos
    }
    inp = apply_input_pipeline_search(
        _SchemaComJulgamento, "Test.cjsg()",
        pesquisa="x", paginas=1, kwargs=kwargs,
    )
    assert inp.data_julgamento_inicio == "01/01/2020"
    assert inp.data_julgamento_fim == "31/12/2024"


def test_apply_input_pipeline_max_dias_none_ainda_rejeita_inicio_apos_fim():
    """Mesmo sem teto, inicio > fim continua erro."""
    kwargs = {
        "data_julgamento_inicio": "31/12/2024",
        "data_julgamento_fim": "01/01/2024",
    }
    with pytest.raises(ValueError, match=r"posterior"):
        apply_input_pipeline_search(
            _SchemaComJulgamento, "Test.cjsg()",
            pesquisa="x", paginas=1, kwargs=kwargs,
        )


def test_apply_input_pipeline_origem_custom_aparece_na_mensagem():
    """O ``origem`` propaga para a mensagem de erro quando max_dias e excedido."""
    kwargs = {
        "data_julgamento_inicio": "01/01/2024",
        "data_julgamento_fim": "01/03/2024",  # 60 dias
    }
    with pytest.raises(ValueError, match=r"O TJRN aceita no máximo 30 dias"):
        apply_input_pipeline_search(
            _SchemaComJulgamento, "Test.cjsg()",
            pesquisa="x", paginas=1, kwargs=kwargs,
            max_dias=30, origem_mensagem="O TJRN",
        )


def test_apply_input_pipeline_canonical_x_kwargs_collision_raises_typeerror():
    """Colisao entre canonical_filters e kwargs vira TypeError.

    A mensagem e a exata que o Python emite em ``schema_cls(**a, **b)`` (sem merge silencioso).
    Caller precisa popar conflitos antes de invocar o helper.
    """
    with pytest.raises(TypeError) as exc_info:
        apply_input_pipeline_search(
            _SchemaSimples, "Test.cjsg()",
            pesquisa="x", paginas=1,
            kwargs={"relator": "FROM_KWARGS"},
            relator="FROM_CANONICAL",
        )
    prefixo = f"{_SchemaSimples.__module__}.{_SchemaSimples.__qualname__}()"
    assert str(exc_info.value) == (
        f"{prefixo} got multiple values for keyword argument 'relator'"
    )


# --- Cobertura de BACKEND_DATE_FORMAT (1C-a) -------------------------------


def test_apply_input_pipeline_backend_iso_accepts_iso_date():
    """Schema com BACKEND_DATE_FORMAT ISO aceita ``YYYY-MM-DD``."""
    kwargs = {
        "data_julgamento_inicio": "2024-01-01",
        "data_julgamento_fim": "2024-03-31",
    }
    inp = apply_input_pipeline_search(
        _SchemaIsoBackend, "Test.cjsg()",
        pesquisa="x", paginas=1, kwargs=kwargs,
    )
    assert inp.data_julgamento_inicio == "2024-01-01"
    assert inp.data_julgamento_fim == "2024-03-31"


def test_apply_input_pipeline_default_br_coerces_iso_date():
    """Schema sem BACKEND_DATE_FORMAT (default ``%d/%m/%Y``) aceita ISO via coerção (refs #173)."""
    kwargs = {
        "data_julgamento_inicio": "2024-01-01",   # ISO -> coage p/ BR
        "data_julgamento_fim": "2024-12-31",
    }
    inp = apply_input_pipeline_search(
        _SchemaComJulgamento, "Test.cjsg()",
        pesquisa="x", paginas=1, kwargs=kwargs,
    )
    assert inp.data_julgamento_inicio == "01/01/2024"
    assert inp.data_julgamento_fim == "31/12/2024"


def test_apply_input_pipeline_backend_iso_coerces_br_date():
    """Schema com BACKEND_DATE_FORMAT ISO aceita ``DD/MM/YYYY`` via coerção (refs #173)."""
    kwargs = {
        "data_julgamento_inicio": "01/01/2024",   # BR -> coage p/ ISO
        "data_julgamento_fim": "31/03/2024",
    }
    inp = apply_input_pipeline_search(
        _SchemaIsoBackend, "Test.cjsg()",
        pesquisa="x", paginas=1, kwargs=kwargs,
    )
    assert inp.data_julgamento_inicio == "2024-01-01"
    assert inp.data_julgamento_fim == "2024-03-31"


# --- Cobertura de coerção tolerante de formatos de data (refs #173) ---------


@pytest.mark.parametrize(("entrada", "esperado"), [
    ("01/03/2024", "01/03/2024"),    # BR canonical
    ("01-03-2024", "01/03/2024"),    # BR com hífen
    ("2024-03-01", "01/03/2024"),    # ISO
    ("2024/03/01", "01/03/2024"),    # ISO com barra
])
def test_apply_input_pipeline_br_backend_aceita_quatro_strings(entrada, esperado):
    """Backend BR (default ``%d/%m/%Y``) aceita as 4 variações de string."""
    inp = apply_input_pipeline_search(
        _SchemaComJulgamento, "Test.cjsg()",
        pesquisa="x", paginas=1,
        kwargs={"data_julgamento_inicio": entrada, "data_julgamento_fim": entrada},
    )
    assert inp.data_julgamento_inicio == esperado
    assert inp.data_julgamento_fim == esperado


@pytest.mark.parametrize(("entrada", "esperado"), [
    ("01/03/2024", "2024-03-01"),
    ("01-03-2024", "2024-03-01"),
    ("2024-03-01", "2024-03-01"),
    ("2024/03/01", "2024-03-01"),
])
def test_apply_input_pipeline_iso_backend_aceita_quatro_strings(entrada, esperado):
    """Backend ISO (``%Y-%m-%d``) aceita as 4 variações de string."""
    inp = apply_input_pipeline_search(
        _SchemaIsoBackend, "Test.cjsg()",
        pesquisa="x", paginas=1,
        kwargs={"data_julgamento_inicio": entrada, "data_julgamento_fim": entrada},
    )
    assert inp.data_julgamento_inicio == esperado
    assert inp.data_julgamento_fim == esperado


def test_apply_input_pipeline_aceita_datetime_date():
    """``datetime.date`` é coercido para o BACKEND_DATE_FORMAT do schema."""
    inp_br = apply_input_pipeline_search(
        _SchemaComJulgamento, "Test.cjsg()",
        pesquisa="x", paginas=1,
        kwargs={
            "data_julgamento_inicio": date(2024, 1, 15),
            "data_julgamento_fim": date(2024, 3, 31),
        },
    )
    assert inp_br.data_julgamento_inicio == "15/01/2024"
    assert inp_br.data_julgamento_fim == "31/03/2024"

    inp_iso = apply_input_pipeline_search(
        _SchemaIsoBackend, "Test.cjsg()",
        pesquisa="x", paginas=1,
        kwargs={
            "data_julgamento_inicio": date(2024, 1, 15),
            "data_julgamento_fim": date(2024, 3, 31),
        },
    )
    assert inp_iso.data_julgamento_inicio == "2024-01-15"
    assert inp_iso.data_julgamento_fim == "2024-03-31"


def test_apply_input_pipeline_aceita_datetime_datetime():
    """``datetime.datetime`` é coercido tratado como ``date`` (componente time descartado)."""
    inp = apply_input_pipeline_search(
        _SchemaIsoBackend, "Test.cjsg()",
        pesquisa="x", paginas=1,
        kwargs={
            "data_julgamento_inicio": datetime(2024, 1, 15, 10, 30, 0),  # noqa: DTZ001 - entrada ingênua de propósito, como o usuário passa
            "data_julgamento_fim": datetime(2024, 3, 31, 23, 59, 59),  # noqa: DTZ001 - entrada ingênua de propósito, como o usuário passa
        },
    )
    assert inp.data_julgamento_inicio == "2024-01-15"
    assert inp.data_julgamento_fim == "2024-03-31"


def test_apply_input_pipeline_formato_irreconhecivel_levanta_value_error():
    """Formato fora dos 4 aceitos (ex.: dotted) cai no validate_intervalo_datas."""
    with pytest.raises(ValueError, match="Formato esperado"):
        apply_input_pipeline_search(
            _SchemaIsoBackend, "Test.cjsg()",
            pesquisa="x", paginas=1,
            kwargs={
                "data_julgamento_inicio": "2024.01.15",
                "data_julgamento_fim": "2024.03.31",
            },
        )


def test_apply_input_pipeline_tipo_inesperado_levanta_value_error():
    """Tipo não suportado (ex.: int) levanta ``ValueError`` com a mensagem de formato.

    O tipo faz passthrough no coerce e o
    ``validate_intervalo_datas`` converte o ``TypeError`` cru do
    ``strptime`` na mensagem amigável de formato (refs #173).
    """
    with pytest.raises(ValueError, match="Formato esperado"):
        apply_input_pipeline_search(
            _SchemaIsoBackend, "Test.cjsg()",
            pesquisa="x", paginas=1,
            kwargs={
                "data_julgamento_inicio": 20240115,
                "data_julgamento_fim": 20240331,
            },
        )


def test_validate_intervalo_datas_aceita_typeerror_do_strptime():
    """Cobertura unitária da captura de ``TypeError`` em validate_intervalo_datas."""
    with pytest.raises(ValueError, match="Formato esperado"):
        validate_intervalo_datas(20240115, 20240331, OpcoesDoIntervalo(formato="%Y-%m-%d", max_dias=None))


# --- Cobertura dos parâmetros nominais de data (refs #174) -------------------


def test_apply_input_pipeline_aceita_datas_nominais():
    """Datas passadas como argumentos nominais chegam ao schema."""
    inp = apply_input_pipeline_search(
        _SchemaComAmbas, "Test.cjsg()",
        pesquisa="x", paginas=1, kwargs={},
        data_julgamento_inicio="01/01/2024",
        data_julgamento_fim="31/03/2024",
        data_publicacao_inicio="2024-02-01",
        data_publicacao_fim="2024-04-30",
    )
    assert inp.data_julgamento_inicio == "01/01/2024"
    assert inp.data_julgamento_fim == "31/03/2024"
    assert inp.data_publicacao_inicio == "01/02/2024"     # coercida para BR
    assert inp.data_publicacao_fim == "30/04/2024"


def test_apply_input_pipeline_data_nominal_e_kwargs_levanta_collision():
    """Mesma data nominal e via kwargs ao mesmo tempo é colisão (ValueError)."""
    with pytest.raises(ValueError, match="nominal e via kwargs"):
        apply_input_pipeline_search(
            _SchemaComJulgamento, "Test.cjsg()",
            pesquisa="x", paginas=1,
            kwargs={"data_julgamento_inicio": "01/01/2024"},
            data_julgamento_inicio="02/01/2024",
        )


def test_apply_input_pipeline_data_nominal_none_nao_re_injeta():
    """Data nominal com valor ``None`` não polui kwargs nem o schema."""
    inp = apply_input_pipeline_search(
        _SchemaComJulgamento, "Test.cjsg()",
        pesquisa="x", paginas=1, kwargs={},
        data_julgamento_inicio=None,
        data_julgamento_fim=None,
    )
    assert inp.data_julgamento_inicio is None
    assert inp.data_julgamento_fim is None


# --- Cobertura de conferir_pesquisa / nullable_pesquisa ---------------


def test_apply_input_pipeline_conferir_pesquisa_sem_termo_levanta():
    """Com ``conferir_pesquisa=True``, ``pesquisa=None`` levanta ``TypeError`` antes do schema."""
    with pytest.raises(TypeError, match="pesquisa"):
        apply_input_pipeline_search(
            _SchemaSimples, "Test.cjsg()", pesquisa=None, paginas=1, kwargs={}, conferir_pesquisa=True,
        )


def test_apply_input_pipeline_conferir_pesquisa_passthrough():
    """Com ``pesquisa`` definido, conferir_pesquisa é noop."""
    inp = apply_input_pipeline_search(
        _SchemaSimples, "Test.cjsg()",
        pesquisa="direito", paginas=1, kwargs={},
        conferir_pesquisa=True,
    )
    assert inp.pesquisa == "direito"


def test_apply_input_pipeline_nullable_pesquisa_aceita_string_vazia():
    """Com ``nullable_pesquisa=True``, ``pesquisa=""`` é aceito (caso TJSP cjpg)."""
    inp = apply_input_pipeline_search(
        _SchemaSimples, "Test.cjsg()",
        pesquisa="", paginas=1, kwargs={},
        conferir_pesquisa=True,
        nullable_pesquisa=True,
    )
    assert inp.pesquisa == ""


@pytest.mark.parametrize("campo", ["data_julgamento_inicio", "data_julgamento_fim"])
@pytest.mark.parametrize("valor", ["abc", "", "31/02/2024"])
def test_apply_input_pipeline_limite_ilegivel_sozinho_levanta_sem_preencher(campo, valor):
    """O limite ilegível sozinho levanta antes do preenchimento, sem o aviso de "assumindo" o outro lado."""
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        with pytest.raises(ValueError, match=f"'{campo}' inválida"):
            apply_input_pipeline_search(
                _SchemaIsoBackend, _ROTULO, pesquisa="x", paginas=1, kwargs={campo: valor},
            )


def test_apply_input_pipeline_nao_confere_par_que_o_schema_nao_declara():
    """O par ausente do schema sai como campo desconhecido (``TypeError``), não como data inválida."""
    with pytest.raises(TypeError, match="data_publicacao_inicio"):
        apply_input_pipeline_search(
            _SchemaComJulgamento, _ROTULO, pesquisa="x", paginas=1, kwargs={"data_publicacao_inicio": "abc"},
        )
