"""Coercao do tipo IdFiltro (refs #232).

Cobre a forma como o Annotated+BeforeValidator converte entradas
``int``/``str``/``list`` em ``str | None`` (CSV) — ou rejeita, no caso de id
vazio ou so de espacos.

O tipo e validado isolado por :class:`pydantic.TypeAdapter`, que aplica
o ``BeforeValidator`` como um campo de ``BaseModel`` aplicaria. A ligacao do
tipo aos campos dos schemas fica em :class:`TestWiringNosSchemas`.
"""
from __future__ import annotations

from itertools import product

import numpy as np
import pandas as pd
import pytest
from pydantic import TypeAdapter, ValidationError

import juscraper.schemas
from juscraper.courts._esaj.schemas import InputCJPGEsaj, InputCJSGEsajPuro
from juscraper.courts.tjba.schemas import InputCJSGTJBA
from juscraper.courts.tjpb.schemas import InputCJSGTJPB
from juscraper.courts.tjrs.schemas import InputCJSGTJRS
from juscraper.courts.tjsp.schemas import InputCJSGTJSP
from juscraper.schemas import IdFiltro

ID_FILTRO: TypeAdapter[str | None] = TypeAdapter(IdFiltro)


class TestIdFiltroCoercion:
    """``IdFiltro`` aceita int/str/list e coage para ``str | None`` (CSV)."""

    def test_int_vira_string(self):
        assert ID_FILTRO.validate_python(417) == "417"

    def test_str_passa_inalterado(self):
        assert ID_FILTRO.validate_python("417") == "417"

    def test_lista_de_int_vira_csv(self):
        assert ID_FILTRO.validate_python([3607, 5885, 6317]) == "3607,5885,6317"

    def test_lista_de_str_vira_csv(self):
        assert ID_FILTRO.validate_python(["3607", "5885"]) == "3607,5885"

    def test_lista_mista_int_str(self):
        assert ID_FILTRO.validate_python([3607, "5885", 6317]) == "3607,5885,6317"

    def test_csv_string_passa_inalterado(self):
        """Backend ja interpreta CSV; passar string CSV direto deve ser idempotente."""
        assert ID_FILTRO.validate_python("3607,5885,6317") == "3607,5885,6317"

    def test_none_continua_none(self):
        assert ID_FILTRO.validate_python(None) is None

    def test_lista_vazia_vira_none(self):
        """Lista vazia equivale a 'sem filtro' (==None), nao a CSV vazio."""
        assert ID_FILTRO.validate_python([]) is None

    def test_espacos_em_volta_de_cada_id_saem(self):
        assert ID_FILTRO.validate_python(" 94 , 1 ") == "94,1"
        assert ID_FILTRO.validate_python([" 94", "1 "]) == "94,1"

    def test_espacos_dentro_do_id_ficam(self):
        """So os espacos em volta saem; o id com espaco no meio passa inteiro."""
        assert ID_FILTRO.validate_python(["0-5", "1 2"]) == "0-5,1 2"

    @pytest.mark.parametrize("valor", ["", " ", "\t "])
    def test_texto_em_branco_e_sem_filtro(self, valor):
        """Texto solto em branco e "sem filtro", como ``None`` e ``[]``; ``" "`` era recusado."""
        assert ID_FILTRO.validate_python(valor) is None

    def test_int_numpy_vale_solto_e_na_lista(self):
        """``list(serie)`` de inteiros traz ``numpy.int64``; ``serie.iloc[0]`` tambem."""
        assert ID_FILTRO.validate_python([np.int64(3607), np.int32(5885)]) == "3607,5885"
        assert ID_FILTRO.validate_python(np.int64(3607)) == "3607"


class TestIdFiltroRejeitaIdVazio:
    """Id vazio ou so de espacos e recusado, em vez de virar busca com menos filtros.

    Os raspadores separam o CSV em itens (``_esaj/selecao.py:_itens``), e o
    item vazio era descartado: ``relator=["", ""]`` buscava sem filtro.
    """

    @pytest.mark.parametrize(
        "valor",
        [
            ["", "94"],
            ("94", " "),
            [94, None],
            [94, np.nan],
            [94, pd.NA],
            ["94,"],
            " , ",
            "94,,1",
        ],
    )
    def test_rejeita(self, valor):
        with pytest.raises(ValidationError, match=r"id vazio ou só de espaços \(recebeu .*passe None"):
            ID_FILTRO.validate_python(valor)


class TestIdFiltroRejeitaTipo:
    """Tipos fora de ``int``/``str``/``list`` sao recusados, soltos ou como item da lista.

    Inclui ``bool`` e o ``float`` de coluna com valor faltando (``[94.0, nan]``),
    que viravam ``"True"`` e ``"94.0"`` e iam ao portal como id.
    """

    @pytest.mark.parametrize("valor", [True, np.True_, 1.5, {"a": 1}, [1, np.False_], [94.0], [[14876, 12181]]])
    def test_rejeita(self, valor):
        with pytest.raises(ValidationError, match="o id aceita int ou str"):
            ID_FILTRO.validate_python(valor)


def test_id_filtro_unico_saiu_da_api():
    """``IdFiltroUnico`` saiu: nenhum campo o usava desde que ``comarca`` virou lista (#1135)."""
    assert not hasattr(juscraper.schemas, "IdFiltroUnico")
    assert "IdFiltroUnico" not in juscraper.schemas.__all__


class TestWiringNosSchemas:
    """Os campos de filtro do ``cjsg`` e do ``cjpg`` (TJSP) usam o tipo acima."""

    def test_cjsg_rejeita_relator_so_de_vazios(self):
        """O caso do relato: ``relator=["", ""]`` virava ``","`` e o eSAJ buscava sem relator."""
        with pytest.raises(ValidationError, match="id vazio"):
            InputCJSGTJSP.model_validate({"pesquisa": "x", "relator": ["", ""]})

    def test_cjsg_default_e_none(self):
        m = InputCJSGTJSP(pesquisa="x")
        assert m.classe is None
        assert m.assunto is None
        assert m.orgao_julgador is None

    def test_cjsg_filtros_aceitam_int_e_lista(self):
        m = InputCJSGTJSP.model_validate({"pesquisa": "x", "classe": 417, "assunto": [1, "2"], "orgao_julgador": "0-5"})
        assert (m.classe, m.assunto, m.orgao_julgador) == ("417", "1,2", "0-5")

    def test_cjsg_comarca_aceita_lista(self):
        """Uma comarca por item, como o formulário do eSAJ (seleção múltipla)."""
        m = InputCJSGTJSP.model_validate({"pesquisa": "x", "comarca": [94, "1"]})
        assert m.comarca == "94,1"

    def test_cjpg_classe_int(self):
        m = InputCJPGEsaj.model_validate({"classe": 12728})
        assert m.classe == "12728"

    def test_cjpg_assunto_lista(self):
        m = InputCJPGEsaj.model_validate({"assunto": [3607, 5885]})
        assert m.assunto == "3607,5885"

    def test_cjpg_vara_string_no_formato_arvore(self):
        m = InputCJPGEsaj(vara="1-1-1")
        assert m.vara == "1-1-1"

    def test_cjpg_vara_lista_string(self):
        m = InputCJPGEsaj.model_validate({"vara": ["1-1-1", "2-2-2"]})
        assert m.vara == "1-1-1,2-2-2"


class TestJsonSchemaIdFiltro:
    """O JSON schema de entrada lista as formas aceitas; o de saída, ``str | None``.

    ``IdFiltro`` é anotado com o tipo de saída e guarda o de entrada em
    ``json_schema_input_type``; sem ele, o schema de entrada anunciaria só
    ``string``/``null`` e esconderia ``int`` e ``list``.
    """

    def test_entrada_aceita_int_str_lista(self):
        assert ID_FILTRO.json_schema(mode="validation")["anyOf"] == [
            {"type": "integer"},
            {"type": "string"},
            {"type": "array", "items": {"anyOf": [{"type": "integer"}, {"type": "string"}]}},
            {"type": "null"},
        ]

    def test_saida_e_str_ou_none(self):
        assert ID_FILTRO.json_schema(mode="serialization")["anyOf"] == [{"type": "string"}, {"type": "null"}]


class TestIdDoEsaj:
    """O nome no lugar do id: o eSAJ ignorava o filtro e devolvia a busca inteira, ou zero (TJAC e TJMS, 26/12/2026)."""

    @pytest.mark.parametrize(
        ("schema", "campo"),
        [
            *product(
                (InputCJSGEsajPuro, InputCJSGTJSP),
                ("classe", "assunto", "comarca", "orgao_julgador", "relator", "juiz_prolator"),
            ),
            *product((InputCJPGEsaj,), ("classe", "assunto", "relator", "vara")),
        ],
    )
    @pytest.mark.parametrize("valor", ["Apelação Cível", ["417", "Apelação"], "1ª Câmara", "417-", "４１７"])
    def test_recusa_o_que_nao_e_id(self, schema, campo, valor):
        with pytest.raises(ValidationError, match=rf"filtra {campo} pelo id.*coluna id de listar_"):
            schema.model_validate({"pesquisa": "x", campo: valor})

    @pytest.mark.parametrize("valor", ["417", "0-434", "1-1-1", "14876-12181,31745", "", None])
    def test_aceita_a_forma_das_listas(self, valor):
        assert InputCJSGEsajPuro.model_validate({"pesquisa": "x", "relator": valor}).relator == (valor or None)


@pytest.mark.parametrize(
    ("entrada", "campo", "esperado"),
    [
        (InputCJSGTJBA, "classe", [198]),
        (InputCJSGTJPB, "id_classe", "198"),
        (InputCJSGTJRS, "classe", "198"),
    ],
)
def test_id_tirado_de_uma_coluna_vale(entrada, campo, esperado):
    """O id de ``df["classe_id"].iloc[0]`` é ``numpy.int64``, que não é ``int``."""
    assert getattr(entrada(pesquisa="x", **{campo: np.int64(198)}), campo) == esperado
