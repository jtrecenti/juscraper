"""Testes dos helpers de deprecação de parâmetros (``juscraper.utils.deprecacao``)."""
import inspect
import warnings
from typing import Any, cast

import numpy as np
import pytest
import responses

import juscraper as jus
from juscraper.utils import deprecacao
from juscraper.utils.deprecacao import pop_deprecated_alias, resolve_deprecated_alias, resolve_deprecated_value
from tests._helpers import classe_da_sigla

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
        assert str(w[0].message) == "O parâmetro 'magistrado' está deprecado. Use 'relator' em vez disso."

    def test_collision_raises(self):
        kwargs = {"magistrado": "Fulano"}
        with warnings.catch_warnings():
            warnings.simplefilter("always")
            with pytest.raises(ValueError, match=r"relator.*magistrado"):
                resolve_deprecated_alias(kwargs, "magistrado", "relator", "Beltrana")

    def test_custom_nao_setado_empty_string(self):
        """Para clients que usam ``str = ""`` como default (TJPB/TJRN/TJRO)."""
        kwargs = {"nr_processo": "0000000-00.2024.8.15.0001"}
        with warnings.catch_warnings(record=True):
            warnings.simplefilter("always")
            result = resolve_deprecated_alias(
                kwargs, "nr_processo", "numero_processo", "", nao_setado=""
            )
        assert result == "0000000-00.2024.8.15.0001"

    def test_custom_nao_setado_collision(self):
        kwargs = {"nr_processo": "A"}
        with warnings.catch_warnings():
            warnings.simplefilter("always")
            with pytest.raises(ValueError, match=r"numero_processo.*nr_processo"):
                resolve_deprecated_alias(
                    kwargs, "nr_processo", "numero_processo", "B", nao_setado=""
                )

    def test_custom_nao_setado_empty_current_not_collision(self):
        """``current_value=""`` com nao_setado=="" nao colide — trata como nao setado."""
        kwargs = {"nr_processo": "X"}
        with warnings.catch_warnings(record=True):
            warnings.simplefilter("always")
            result = resolve_deprecated_alias(
                kwargs, "nr_processo", "numero_processo", "", nao_setado=""
            )
        assert result == "X"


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

    def test_aviso_do_valor_deprecado_aponta_para_quem_chamou(self):
        with pytest.warns(DeprecationWarning, match="esta deprecado") as avisos:
            resolve_deprecated_value(2, _SUBSTITUTOS, _MENSAGEM)
        assert avisos[0].filename == __file__


# --- posicionais_deprecados ---

@pytest.fixture
def busca() -> type:
    """A classe decorada nasce no teste, para o decorador rodar nele e não na importação do módulo."""

    class _Busca:
        """Método com dois parâmetros que passaram a só nomeados, como os ``cjsg`` decorados."""

        @deprecacao.posicionais_deprecados
        def cjsg(self, pesquisa, paginas=None, *, exato=False, ordem="desc", **kwargs):
            return {"pesquisa": pesquisa, "paginas": paginas, "exato": exato, "ordem": ordem, **kwargs}

    return _Busca


class TestPosicionaisDeprecados:
    """A posição deprecada passa por objetos ``Any``: o mypy já recusa a chamada."""

    def test_por_nome_sem_aviso(self, busca):
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            assert busca().cjsg("dano", 1, exato=True) == {
                "pesquisa": "dano", "paginas": 1, "exato": True, "ordem": "desc",
            }

    def test_por_posicao_vira_nome_com_aviso(self, busca):
        with pytest.warns(DeprecationWarning, match=r"exato, ordem por posição a _Busca\.cjsg\(\)") as w:
            resultado = cast(Any, busca()).cjsg("dano", 1, True, "asc", extra=2)  # noqa: FBT003 - posição deprecada
        assert resultado == busca().cjsg("dano", 1, exato=True, ordem="asc", extra=2)
        assert "Passe por nome" in str(w[0].message)

    def test_aviso_da_posicao_deprecada_aponta_para_quem_chamou(self, busca):
        with pytest.warns(DeprecationWarning, match="por posição") as w:
            cast(Any, busca()).cjsg("dano", 1, True)  # noqa: FBT003 - posição deprecada
        assert w[0].filename == __file__

    def test_posicionais_demais(self, busca):
        with pytest.raises(TypeError, match=r"no máximo 4 argumentos posicionais, mas recebeu 5"):
            cast(Any, busca()).cjsg("dano", 1, True, "asc", "x")  # noqa: FBT003 - posição deprecada

    def test_mesmo_parametro_por_posicao_e_por_nome(self, busca):
        with pytest.raises(TypeError, match="mais de um valor para 'exato'"):
            cast(Any, busca()).cjsg("dano", 1, True, exato=False)  # noqa: FBT003 - posição deprecada

    def test_assinatura_publicada_e_a_so_nomeada(self, busca):
        parametros = inspect.signature(busca.cjsg).parameters
        assert parametros["exato"].kind is inspect.Parameter.KEYWORD_ONLY


# --- filtros só nomeados nos raspadores ---

#: Métodos públicos cujos filtros depois dos primeiros parâmetros só vão por nome desde a 0.7.0.
_METODOS_SO_NOMEADOS = [
    ("TJAP", "cjsg"),
    ("TJAP", "cjsg_download"),
    ("TJBA", "cjsg"),
    ("TJBA", "cjsg_download"),
    ("TJDFT", "cjsg_download"),
    ("TJES", "cjsg"),
    ("TJES", "cjsg_download"),
    ("TJMT", "cjsg"),
    ("TJMT", "cjsg_download"),
    ("TJPB", "cjsg"),
    ("TJPB", "cjsg_download"),
    ("TJPE", "cpopg"),
    ("TJRJ", "cjsg_download"),
    ("TJRO", "cjsg"),
    ("TJRO", "cjsg_download"),
    ("TJTO", "cjsg"),
    ("TJTO", "cjsg_download"),
    ("TJTO", "cjpg"),
    ("TJTO", "cjpg_download"),
    ("TRF1", "cpopg"),
    ("TRF5", "cpopg"),
]

_POSICIONAIS = (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)


@pytest.mark.parametrize(("sigla", "metodo"), _METODOS_SO_NOMEADOS)
@responses.activate  # sem stub: uma requisição falharia com ConnectionError, não TypeError
def test_filtro_so_nomeado_por_posicao_levanta_typeerror(sigla, metodo):
    """Um argumento posicional além dos que o método aceita levanta ``TypeError`` nativo, sem requisição.

    A contagem vem da assinatura, e o parâmetro seguinte aos posicionais tem de
    ser só nomeado: sem isso, o teste passaria por um ``*args`` que engolisse a
    posição a mais.
    """
    parametros = list(inspect.signature(getattr(classe_da_sigla(sigla.lower()), metodo)).parameters.values())[1:]
    posicionais = [parametro for parametro in parametros if parametro.kind in _POSICIONAIS]
    assert parametros[len(posicionais)].kind is inspect.Parameter.KEYWORD_ONLY

    with pytest.raises(TypeError, match="positional argument"):
        getattr(jus.scraper(sigla.lower()), metodo)(*[None] * (len(posicionais) + 1))
    assert not responses.calls


def test_resolver_checkpoint_deprecado_troca_os_nomes_antigos_por_retomada(tmp_path):
    kwargs: dict[str, Any] = {"checkpoint_dir": tmp_path, "resume": True, "base": "acordaos"}
    with pytest.warns(DeprecationWarning, match="está deprecado") as avisos:
        deprecacao.resolver_checkpoint_deprecado(kwargs)
    assert kwargs == {"retomada": tmp_path, "base": "acordaos"}
    assert [str(aviso.message).split(" está")[0] for aviso in avisos] == [
        "O parâmetro 'checkpoint_dir'", "O parâmetro 'resume'",
    ]


def test_resolver_checkpoint_deprecado_sem_nomes_antigos_nao_avisa(tmp_path):
    kwargs: dict[str, Any] = {"retomada": tmp_path}
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        deprecacao.resolver_checkpoint_deprecado(kwargs)
    assert kwargs == {"retomada": tmp_path}
