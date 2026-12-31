"""Integration tests for the TJBA scraper."""
import warnings
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import requests

from juscraper.common.texto import html_para_texto
from juscraper.core.exceptions import ColetaParcialError
from juscraper.courts.tjba import download
from juscraper.courts.tjba.client import TJBAScraper
from juscraper.courts.tjba.download import _RESPOSTA, COLUNAS_DA_DECISAO
from juscraper.courts.tjba.exceptions import AcordaosDoSajForaWarning
from tests._baixar_um import baixar_um
from tests._cjsg_integracao import TERMO, CJSGComum
from tests._filtros_ao_vivo import total_da_pagina_1


def _por_decisao(df: pd.DataFrame) -> pd.DataFrame:
    """As linhas na ordem da chave da decisão."""
    return df.sort_values(COLUNAS_DA_DECISAO, kind="stable").reset_index(drop=True)


@pytest.mark.integration
class TestCJSGTJBA(CJSGComum):
    """Tests for TJBA cjsg."""

    raspador = TJBAScraper
    colunas_minimas = ("processo", "relator", "orgao_julgador", "ementa", "data_publicacao")

    def test_filtro_data(self, scraper: TJBAScraper):
        """Date filter works."""
        df = scraper.cjsg(
            "direito",
            data_publicacao_inicio="2024-01-01",
            data_publicacao_fim="2024-06-30",
            paginas=1,
        )
        assert len(df) > 0

    def test_numero_recurso(self, scraper: TJBAScraper, pagina_1):
        """A busca por número traz só as decisões do processo pedido.

        O número sai de uma busca ao vivo, porque um processo fixo pode sair
        da base do TJBA.
        """
        assert len(pagina_1) > 0, "a busca que fornece o número veio vazia"
        processo = pagina_1["processo"].iloc[0]
        assert isinstance(processo, str)
        assert processo

        df = scraper.cjsg("", numero_recurso=processo, paginas=1)
        assert len(df) >= 1
        assert (df["processo"] == processo).all()

    def test_baixar_acordaos(self, scraper: TJBAScraper, tmp_path: Path) -> None:
        """O acórdão da Câmara (PJe) chega com o voto que a busca não traz."""
        df = scraper.cjsg(TERMO, paginas=1, turmas_recursais=False, tipo_acordaos=True)
        linha = df[df["inteiro_teor"].isna() & df["hash"].notna()].head(1)
        caminho = baixar_um(scraper.baixar_acordaos, tmp_path, hash=linha["hash"].iloc[0])
        baixados = scraper.baixar_acordaos(linha, diretorio=tmp_path)
        assert baixados[["caminho_acordao", "motivo_falha"]].values.tolist() == [[caminho, None]]
        texto = html_para_texto(Path(caminho).read_text(encoding="utf-8"))
        assert texto is not None
        assert len(texto) > len(linha["ementa"].iloc[0])

    def test_filtro_relatores(self, scraper: TJBAScraper, pagina_1):
        """A busca por ``relatores`` traz só o relator pedido, pelo nome da coluna ``relator``.

        O nome sai de uma busca ao vivo, porque o relator pode deixar o tribunal. Com o id do
        relator, que a docstring pedia até dezembro de 2026, o portal devolvia 0 resultados.
        Vai em minúsculas: o portal compara o nome exato (minúsculas davam 0 em 20/12/2026),
        e o juscraper o leva ao nome da lista de relatores.
        """
        relator = pagina_1["relator"].dropna().iloc[0]
        df = scraper.cjsg("direito", relatores=relator.lower(), paginas=1)
        assert len(df) > 0
        assert set(df["relator"]) == {relator}

    def test_relator_fora_da_lista_levanta(self, scraper: TJBAScraper):
        """O nome fora da lista de relatores do portal levanta com os parecidos, em vez de dar 0 resultados."""
        with pytest.raises(ValueError, match="não está na lista de relatores do portal"):
            scraper.cjsg("direito", relatores="juscraper relator inexistente", paginas=1)

    # Filtros conferidos na auditoria de 17/12/2026 (#1127): o total cai em relação à página 1 crua de ``TERMO``
    # (fixture ``brutos``), e a página 1 com o filtro só traz o valor na coluna. O ``cjsg_download`` dá o total e
    # a página no mesmo pedido.

    def test_filtro_orgaos(self, scraper: TJBAScraper, brutos: list) -> None:
        """O órgão 5 (5ª Câmara Cível)."""
        com = scraper.cjsg_download(TERMO, paginas=1, orgaos=[5])
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_da_pagina_1(_RESPOSTA, brutos)
        assert set(scraper.cjsg_parse(com)["orgao_julgador_id"].astype(str)) == {"5"}

    def test_filtro_classe(self, scraper: TJBAScraper, brutos: list) -> None:
        """A classe 198 (Apelação)."""
        com = scraper.cjsg_download(TERMO, paginas=1, classe=[198])
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_da_pagina_1(_RESPOSTA, brutos)
        assert set(scraper.cjsg_parse(com)["classe_id"].astype(str)) == {"198"}

    def test_filtro_classe_pelo_nome(self, scraper: TJBAScraper, brutos: list) -> None:
        """"Apelação" são duas classes na lista do portal, a 198 e a 417; a busca traz só elas."""
        com = scraper.cjsg_download(TERMO, paginas=1, classe="apelacao")
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_da_pagina_1(_RESPOSTA, brutos)
        assert set(scraper.cjsg_parse(com)["classe_id"].astype(str)) <= {"198", "417"}

    def test_orgao_fora_da_lista_levanta(self, scraper: TJBAScraper) -> None:
        """O id que não existe dava 0 resultados, sem erro (26/12/2026)."""
        with pytest.raises(ValueError, match="'999999' não está na lista de orgaos"):
            scraper.cjsg(TERMO, orgaos=999999, paginas=1)

    def test_filtro_segundo_grau(self, scraper: TJBAScraper, brutos: list) -> None:
        """Sem o segundo grau, só as turmas recursais."""
        com = scraper.cjsg_download(TERMO, paginas=1, segundo_grau=False)
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_da_pagina_1(_RESPOSTA, brutos)
        orgaos = scraper.cjsg_parse(com)["orgao_julgador"]
        assert len(orgaos) > 0
        assert orgaos.str.contains("TURMA RECURSAL", case=False, na=False).all()

    def test_filtro_turmas_recursais(self, scraper: TJBAScraper, brutos: list) -> None:
        """Sem as turmas recursais, só o segundo grau."""
        com = scraper.cjsg_download(TERMO, paginas=1, turmas_recursais=False)
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_da_pagina_1(_RESPOSTA, brutos)
        df = scraper.cjsg_parse(com)
        assert len(df) > 0
        assert not df["orgao_julgador"].str.contains("TURMA RECURSAL", case=False).any()

    def test_filtro_tipo_acordaos(self, scraper: TJBAScraper, brutos: list) -> None:
        """Sem os acórdãos, só as decisões rotuladas de monocráticas."""
        com = scraper.cjsg_download(TERMO, paginas=1, tipo_acordaos=False)
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_da_pagina_1(_RESPOSTA, brutos)
        assert set(scraper.cjsg_parse(com)["tipo_decisao_portal"]) == {"DECISAO_MONOCRATICA"}

    def test_filtro_tipo_decisoes_monocraticas(self, scraper: TJBAScraper) -> None:
        """Sem as monocráticas, só acórdãos, e o total é o do padrão menos o das monocráticas.

        Sem termo e num mês fechado: com termo, o padrão já deixa de fora as monocráticas do PJe.
        """
        mes: dict[str, Any] = {"data_publicacao_inicio": "2025-06-01", "data_publicacao_fim": "2025-06-30"}
        todas = total_da_pagina_1(_RESPOSTA, scraper.cjsg_download("", paginas=1, **mes))
        so_monocraticas = scraper.cjsg_download("", paginas=1, tipo_acordaos=False, **mes)
        com = scraper.cjsg_download("", paginas=1, tipo_decisoes_monocraticas=False, **mes)
        assert 0 < total_da_pagina_1(_RESPOSTA, com) == todas - total_da_pagina_1(_RESPOSTA, so_monocraticas) < todas
        assert set(scraper.cjsg_parse(com)["tipo_decisao_portal"]) == {"ACORDAO"}

    def test_sem_as_monocraticas_saem_os_acordaos_do_saj(self, scraper: TJBAScraper) -> None:
        """Em junho de 2016, o 2º grau inteiro é do SAJ: sem as monocráticas, não sobra nada."""
        camaras: dict[str, Any] = {
            "turmas_recursais": False, "data_publicacao_inicio": "2016-06-01", "data_publicacao_fim": "2016-06-30",
        }
        assert set(scraper.cjsg("", paginas=1, **camaras)["tipo_decisao_portal"]) == {"DECISAO_MONOCRATICA"}
        with pytest.warns(AcordaosDoSajForaWarning):
            assert scraper.cjsg("", paginas=1, tipo_decisoes_monocraticas=False, **camaras).empty

    def test_retomada_da_divisao_interrompida_no_meio_de_uma_janela(self, scraper: TJBAScraper, tmp_path, monkeypatch):
        """A divisão por data com ``retomada``, interrompida no meio de uma janela e retomada.

        O teto real (10.000) pediria mil páginas para dividir; com 60, a busca de dois dias (82 decisões em
        09/12/2026) se parte num dia por janela, cerca de 11 pedidos. A queda cai na primeira página 2 (a
        terceira) de uma janela, qualquer que seja ela. A retomada conta de novo a janela
        interrompida (a página 0 dela) e segue da página que caiu.

        O portal ordena as decisões da mesma data de publicação de um jeito diferente a cada pedido (em 16/12/2026,
        três processos trocaram de lugar entre duas coletas iguais, e a paginação perdia decisões: ver
        ``docs/condutas-dos-sistemas.md``). O raspador repassa as páginas até somar o total de cada janela, então
        as duas coletas trazem as mesmas decisões, sem repetir nenhuma, e se comparam pela chave da decisão, e não
        pela ordem. O repasse pede de novo páginas que a janela já pediu, por isso o teste confere só a contagem e a
        página que caiu, e não que nenhuma página se repete.
        """
        monkeypatch.setattr(download, "MAX_RESULTS", 60)
        busca: dict[str, Any] = {
            "tamanho_pagina": 10, "data_publicacao_inicio": "2025-11-03", "data_publicacao_fim": "2025-11-04",
        }
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)  # o aviso da divisão, que tem teste próprio
            sem_retomada = scraper.cjsg("dano moral", **busca)
        pedidos: list[tuple[str, str, int]] = []
        cair = [True]  # a primeira página 2 (a terceira de uma janela) cai, com as duas anteriores gravadas
        original = scraper._request_with_retry  # noqa: SLF001 - a queda simulada entra no pedido do raspador

        def contar(*args, **kwargs):
            variaveis = kwargs["json"]["variables"]
            filtro = variaveis["decisaoFilter"]
            pedidos.append((filtro["dataInicial"][:10], filtro.get("dataFinal", "")[:10], variaveis["pageNumber"]))
            if cair and variaveis["pageNumber"] == 2:
                raise requests.ConnectionError("queda simulada")
            return original(*args, **kwargs)

        monkeypatch.setattr(scraper, "_request_with_retry", contar)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)  # os avisos da divisão, que têm teste próprio
            with pytest.raises(ColetaParcialError, match="mesma retomada="):
                scraper.cjsg("dano moral", retomada=tmp_path, **busca)
        gravados, interrompida = set(pedidos[:-1]), pedidos[-1]
        assert interrompida[2] == 2
        pedidos.clear()
        cair.clear()

        df = scraper.cjsg("dano moral", retomada=tmp_path, **busca)

        contagem = (*interrompida[:2], 0)
        assert pedidos[:2] == [contagem, interrompida]
        assert gravados  # a queda deixou páginas gravadas, que a retomada não conta de novo
        pedidos.clear()
        assert scraper.cjsg_download("dano moral", retomada=tmp_path, **busca) == str(tmp_path)
        assert pedidos == []  # a coleta completa não pede nada
        assert not df.duplicated(COLUNAS_DA_DECISAO).any()
        assert not sem_retomada.duplicated(COLUNAS_DA_DECISAO).any()
        pd.testing.assert_frame_equal(_por_decisao(df), _por_decisao(sem_retomada))
