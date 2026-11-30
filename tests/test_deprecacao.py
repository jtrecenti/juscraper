"""Testes dos helpers de parâmetros deprecados ou sem suporte (``juscraper.utils.deprecacao``)."""
import inspect
import warnings
from typing import Any, cast

import numpy as np
import pytest

from juscraper.courts.tjap.client import TJAPScraper
from juscraper.courts.tjba.client import TJBAScraper
from juscraper.courts.tjdft.client import TJDFTScraper
from juscraper.courts.tjes.client import TJESScraper
from juscraper.courts.tjmt.client import TJMTScraper
from juscraper.courts.tjpb.client import TJPBScraper
from juscraper.courts.tjpe.client import TJPEScraper
from juscraper.courts.tjrj.client import TJRJScraper
from juscraper.courts.tjro.client import TJROScraper
from juscraper.courts.tjto.client import TJTOScraper
from juscraper.courts.trf1.client import TRF1Scraper
from juscraper.courts.trf5.client import TRF5Scraper
from juscraper.utils import deprecacao, params
from juscraper.utils.deprecacao import (
    buscar_em_de_inteiro_teor,
    pop_deprecated_alias,
    resolve_buscar_em,
    resolve_deprecated_alias,
    resolve_deprecated_value,
    warn_unsupported,
)

# --- warn_unsupported ---

class TestWarnUnsupported:

    def test_emits_warning(self):
        """Deprecada: o ``DeprecationWarning`` da função vem antes do ``UserWarning`` de sempre."""
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            warn_unsupported("data_julgamento_inicio", "TJDFT")
        assert len(w) == 2
        assert w[0].category is DeprecationWarning
        assert "warn_unsupported está deprecada" in str(w[0].message)
        assert issubclass(w[1].category, UserWarning)
        assert "TJDFT" in str(w[1].message)
        assert "data_julgamento_inicio" in str(w[1].message)
        assert {aviso.filename for aviso in w} == {__file__}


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
    """``juscraper.utils.params`` segue expondo, no ``__all__``, os helpers que foram para ``deprecacao``."""
    assert getattr(params, nome) is getattr(deprecacao, nome)
    assert nome in params.__all__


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


# --- posicionais_deprecados ---

class _Busca:
    """Método com dois parâmetros que passaram a só nomeados, como os ``cjsg`` decorados."""

    @deprecacao.posicionais_deprecados
    def cjsg(self, pesquisa, paginas=None, *, exato=False, ordem="desc", **kwargs):
        return {"pesquisa": pesquisa, "paginas": paginas, "exato": exato, "ordem": ordem, **kwargs}


class TestPosicionaisDeprecados:
    """A posição deprecada passa por objetos ``Any``: o mypy já recusa a chamada."""

    def test_por_nome_sem_aviso(self):
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            assert _Busca().cjsg("dano", 1, exato=True) == {
                "pesquisa": "dano", "paginas": 1, "exato": True, "ordem": "desc",
            }

    def test_por_posicao_vira_nome_com_aviso(self):
        with pytest.warns(DeprecationWarning, match=r"exato, ordem por posição a _Busca\.cjsg\(\)") as w:
            resultado = cast(Any, _Busca()).cjsg("dano", 1, True, "asc", extra=2)  # noqa: FBT003 - posição deprecada
        assert resultado == _Busca().cjsg("dano", 1, exato=True, ordem="asc", extra=2)
        assert "0.7.0" in str(w[0].message)
        assert w[0].filename == __file__

    def test_posicionais_demais(self):
        with pytest.raises(TypeError, match=r"no máximo 4 argumentos posicionais, mas recebeu 5"):
            cast(Any, _Busca()).cjsg("dano", 1, True, "asc", "x")  # noqa: FBT003 - posição deprecada

    def test_mesmo_parametro_por_posicao_e_por_nome(self):
        with pytest.raises(TypeError, match="mais de um valor para 'exato'"):
            cast(Any, _Busca()).cjsg("dano", 1, True, exato=False)  # noqa: FBT003 - posição deprecada

    def test_assinatura_publicada_e_a_so_nomeada(self):
        parametros = inspect.signature(_Busca.cjsg).parameters
        assert parametros["exato"].kind is inspect.Parameter.KEYWORD_ONLY

    def test_metodo_de_tribunal_monta_o_mesmo_pedido(self, mocker):
        """``termo_exato`` do TJRO por posição chega ao download como por nome."""
        baixar = mocker.patch("juscraper.courts.tjro.client.cjsg_download_manager", return_value=[])
        scraper: Any = TJROScraper()
        scraper.cjsg_download("dano", 1, None, None, None, None, None, None, None, termo_exato=True)
        canonico = baixar.call_args
        posicionais = ("dano", 1, None, None, None, None, None, None, None, True)
        with pytest.warns(DeprecationWarning, match="termo_exato por posição a TJROScraper.cjsg_download"):
            scraper.cjsg_download(*posicionais)
        assert baixar.call_args == canonico


#: Métodos públicos cujos booleanos passaram a só nomeados na 0.6.0 (ver ``CHANGELOG.md``).
_METODOS_COM_POSICAO_DEPRECADA = [
    (TJAPScraper, "cjsg"), (TJAPScraper, "cjsg_download"),
    (TJBAScraper, "cjsg"), (TJBAScraper, "cjsg_download"),
    (TJDFTScraper, "cjsg_download"),
    (TJESScraper, "cjsg"), (TJESScraper, "cjsg_download"),
    (TJMTScraper, "cjsg"), (TJMTScraper, "cjsg_download"),
    (TJPBScraper, "cjsg"), (TJPBScraper, "cjsg_download"),
    (TJPEScraper, "cpopg"),
    (TJRJScraper, "cjsg_download"),
    (TJROScraper, "cjsg"), (TJROScraper, "cjsg_download"),
    (TJTOScraper, "cjsg"), (TJTOScraper, "cjsg_download"), (TJTOScraper, "cjpg"), (TJTOScraper, "cjpg_download"),
    (TRF1Scraper, "cpopg"), (TRF5Scraper, "cpopg"),
]


@pytest.mark.parametrize(("classe", "nome"), _METODOS_COM_POSICAO_DEPRECADA)
def test_metodo_publico_aceita_a_posicao_deprecada(classe: type, nome: str) -> None:
    """Sem o decorador, quem ainda passa o booleano por posição levaria ``TypeError`` sem aviso."""
    metodo = getattr(classe, nome)
    camadas = [metodo.__code__.co_qualname]  # A base também embrulha os métodos públicos (``core/base.py``).
    while hasattr(metodo, "__wrapped__"):
        metodo = metodo.__wrapped__
        camadas.append(metodo.__code__.co_qualname)
    assert "posicionais_deprecados.<locals>.envoltorio" in camadas
    assinatura = inspect.signature(metodo).parameters.values()
    primeiro_so_nomeado = next(p for p in assinatura if p.kind is inspect.Parameter.KEYWORD_ONLY)
    assert primeiro_so_nomeado.annotation in (bool, "bool")
