"""Avisos visíveis e validação de input no DataJud (refs #57)."""
import pytest
import requests
from pydantic import ValidationError

import juscraper as jus
from juscraper.aggregators.datajud.parse import parse_datajud_api_response
from juscraper.core.exceptions import ColetaParcialError, causa_original


@pytest.fixture()
def datajud():
    return jus.scraper("datajud", verbose=0)


class TestRecusaSemRede:
    def test_invalid_tribunal_raises(self, datajud, mocker):
        pedido = mocker.patch.object(datajud, "_request_with_retry")
        with pytest.raises(ValidationError, match="não encontrado nos mappings"):
            datajud.listar_processos(tribunal="XPTO_INEXISTENTE")
        pedido.assert_not_called()

    def test_missing_required_params_raises(self, datajud, mocker):
        pedido = mocker.patch.object(datajud, "_request_with_retry")
        with pytest.raises(ValidationError, match=r"tribunal.*numero_processo"):
            datajud.listar_processos()
        pedido.assert_not_called()


_CNJ_TJSP = "1000413-22.2017.8.26.0415"


class TestNumeroDeProcessoInvalidoLevantaSemPedido:
    """Antes, o client avisava ("Processo será ignorado") e seguia sem o número; agora o schema levanta."""

    @pytest.mark.parametrize("metodo", ["listar_processos", "contar_processos"])
    @pytest.mark.parametrize(
        ("filtros", "mensagem"),
        [
            ({"numero_processo": "123"}, "número de processo inválido"),
            ({"numero_processo": " "}, "número de processo inválido"),
            ({"numero_processo": [_CNJ_TJSP, ""]}, "número de processo inválido"),
            ({"numero_processo": f"{_CNJ_TJSP}x"}, "número de processo inválido"),
            ({"tribunal": "TJSP", "numero_processo": ["", "123"]}, "número de processo inválido"),
            # 20 dígitos, mas o par (id_justica=9, id_tribunal=99) não tem alias.
            ({"numero_processo": "12345678920249990001"}, "sem tribunal mapeado"),
        ],
    )
    def test_levanta_validation_error_sem_pedido(self, datajud, mocker, metodo, filtros, mensagem):
        pedido = mocker.patch.object(datajud, "_request_with_retry")
        with pytest.raises(ValidationError, match=mensagem):
            getattr(datajud, metodo)(**filtros)
        pedido.assert_not_called()

    def test_numero_sem_alias_passa_com_tribunal(self, datajud, mocker):
        """Com ``tribunal``, quem chama escolheu o índice: o alias do número não é conferido."""
        mocker.patch("juscraper.aggregators.datajud.client.call_datajud_api", return_value={
            "hits": {"total": {"value": 0, "relation": "eq"}, "hits": []},
        })
        df = datajud.contar_processos(tribunal="TJSP", numero_processo="12345678920249990001")
        assert df["count"].tolist() == [0]


class TestApiFailureRaisesPartialError:
    def test_http_error_lanca_erro_parcial(self, datajud, mocker):
        causa = requests.ConnectionError("falha simulada")
        mocker.patch(
            "juscraper.aggregators.datajud.client.call_datajud_api",
            side_effect=causa,
        )
        with pytest.raises(ColetaParcialError, match="falha ao consultar") as exc_info:
            datajud.listar_processos(tribunal="TJSP")

        assert exc_info.value.resultado.empty
        assert len(exc_info.value.falhas) == 1
        assert exc_info.value.falhas[0][2] is causa
        assert causa_original(exc_info.value) is causa


class TestParseErrorEmitsWarning:
    def test_malformed_hits_lanca_excecao_de_parse(self):
        # hits deveria ser lista de dicts; item que não é objeto levanta TypeError no parser.
        malformed = {"hits": {"hits": ["not-a-dict"]}}
        with pytest.raises(TypeError, match="deve ser um objeto: 'not-a-dict'"):
            parse_datajud_api_response(malformed)
