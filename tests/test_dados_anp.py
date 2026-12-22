"""A cópia mensal dos dados da ANP, com uma ANP de mentira (dados sintéticos, nos formatos reais)."""
import csv
import gzip
import hashlib
import io
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ferramentas"))
import dados_anp as d  # noqa: E402

NAC = d.BASE + "arquivos/arquivos-fase-de-desenvolvimento-e-producao/arquivos-producao-de-petroleo-e-gas-natural-nacional/"
ZON = d.BASE + "arquivos/arquivos-fase-de-desenvolvimento-e-producao/producao-por-zona/"
T_ANTIGO, T_2S, T_ANO = NAC + "pt/1983-1984/producao-terra.csv", NAC + "pt/2015/producao-terra-2015-2sem.csv", NAC + "pt/2026/terra_2026_2_trim.csv"
MAR, ZONA5, ZONA4 = NAC + "pm/producao-mar-2026.csv", ZON + "producao_zona_05-2026.csv", ZON + "Produo_Zona_042026.csv"


def poco(*linhas, colchetes=False):
    cab = [f"[{c}]" if colchetes else c for c in d.COLUNAS_POCO]
    return d.para_csv(cab, [[m.split("/")[1], m, "RN", "Potiguar", campo, p, "TERRA", inst, oleo] + ["0"] * 12
                            for m, campo, p, inst, oleo in linhas])


def zona(*linhas):
    return d.para_csv(d.COLUNAS_ZONA, [[z, p, "CAMPO", "Potiguar", "TERRA", data, v] + ["0"] * 13 for z, p, data, v in linhas])


def cadastro(n):
    cab = ";".join(d.COLUNAS_CADASTRO)
    return (cab + "\n" + "".join(f"1-AÇ-{i}-RN;{i};OP;RN;Potiguar;C;P;-5,1;-37,2\n" for i in range(n))).encode("cp1252")


class ANP(d.Baixador):
    def __init__(self):
        super().__init__()
        self.pedidos = []
        self.arq = {
            d.URL_CADASTRO: cadastro(d.MIN_POCOS + 1000),
            T_ANTIGO: poco(("12/1983", "A", "1-A-1-RN", "X", "858,1"), ("01/1984", "A", "1-A-1-RN", "X", ",0035")),
            T_2S: poco(("07/2015", "A", "1-A-1-RN", "X", "1")),
            T_ANO: poco(("05/2026", "A", "1-A-1-RN", "X", "2.619,83"), ("06/2026", "A", "1-A-1-RN", "X", "3"), colchetes=True),
            MAR: poco(("05/2026", "M", "1-M-1-RJS", "FPSO", "9")),
            ZONA5: zona(("AÇU", "1-A-1-RN", "01/05/2026", "2,00")), ZONA4: zona(("AÇU", "1-A-1-RN", "01/04/2026", "1,00")),
        }

    def _pedir(self, url, metodo):
        self.pedidos.append((metodo, url))
        if url == d.PAGINA_PRODUCAO:
            hrefs = [u.replace("https://www.gov.br", "") for u in self.arq if u != d.URL_CADASTRO]
            return ("".join(f'<a href="{h}">x</a>' for h in [*hrefs, "/anp/x/pt/metadados.docx", "https://outro.site/pt/2026.csv"])).encode(), {}
        if url not in self.arq:
            raise d.Problema(f"A ANP não entregou {url} (HTTP 404).")
        dados = self.arq[url]
        return dados if metodo == "GET" else b"", {"etag": hashlib.md5(dados).hexdigest()}


def rodar(anp, pasta, anterior=None, **k):
    return d.preparar(str(pasta), anterior, bx=anp, avisar=lambda t: None, **k)


def ler(pasta, item):
    bruto = (Path(pasta) / item["arquivo"]).read_bytes()
    assert hashlib.sha256(bruto).hexdigest() == item["sha256"] and len(bruto) == item["bytes"]
    return list(csv.DictReader(io.StringIO(gzip.decompress(bruto).decode("utf-8"))))


def test_primeira_vez(tmp_path):
    anp = ANP()
    ind, prob = rodar(anp, tmp_path)
    assert prob == [] and ind["mudou"] is True
    assert list(ind["producao_poco"]) == ["1983", "1984", "2015", "2026"]           # arquivo de dois anos é separado
    assert ler(tmp_path, ind["producao_poco"]["1984"])[0]["Produção de Óleo (m³)"] == ",0035"   # valor como na ANP
    a2026 = ler(tmp_path, ind["producao_poco"]["2026"])
    assert [r["Poço"] for r in a2026] == ["1-A-1-RN", "1-M-1-RJS", "1-A-1-RN"]      # terra e mar juntos, por mês
    assert ind["producao_zona"]["2026"]["meses"] == ["2026-04", "2026-05"]
    assert gzip.decompress((tmp_path / ind["cadastro"]["arquivo"]).read_bytes()) == anp.arq[d.URL_CADASTRO]
    assert "1983 a 06/2026" in d.notas(ind) and "26.000" in d.notas(ind)
    assert not any("outro.site" in u for _, u in anp.pedidos)


def test_sem_mudanca_nao_baixa_nem_publica(tmp_path):
    anp = ANP()
    ind, _ = rodar(anp, tmp_path / "a")
    anp.pedidos.clear()
    novo, prob = rodar(anp, tmp_path / "b", ind)
    assert prob == [] and novo["mudou"] is False and list((tmp_path / "b").iterdir()) == []
    assert [u for m, u in anp.pedidos if m == "GET"] == [d.PAGINA_PRODUCAO]


def test_sem_data_nem_etag_baixa_de_novo_sem_perguntar(tmp_path):
    """É o caso do site da ANP hoje: perguntar arquivo por arquivo só atrasava, e a execução passava de duas horas."""
    class SemEtag(ANP):
        def _pedir(self, url, metodo):
            return super()._pedir(url, metodo)[0], {}
    anp = SemEtag()
    ind, _ = rodar(anp, tmp_path / "a")
    anp.pedidos.clear()
    novo, prob = rodar(anp, tmp_path / "b", ind)
    assert prob == [] and novo["mudou"] is False
    assert {m for m, _ in anp.pedidos} == {"GET"}


def test_pergunta_sem_resposta_nao_e_repetida(monkeypatch):
    monkeypatch.setattr(d.time, "sleep", lambda s: pytest.fail("não devia esperar"))
    pedidos = []

    def abrir(req, timeout):
        pedidos.append(req.get_method())
        raise OSError()
    assert d.Baixador(abrir=abrir).igual({"url": "https://www.gov.br/anp/x.csv", "etag": "a", "bytes": 1}) is False
    assert pedidos == ["HEAD"]


def test_so_o_ano_que_mudou_e_refeito(tmp_path):
    anp = ANP()
    ind, _ = rodar(anp, tmp_path / "a")
    anp.arq[MAR] = poco(("05/2026", "M", "1-M-1-RJS", "FPSO", "9"), ("06/2026", "M", "1-M-1-RJS", "FPSO", "8"))
    novo, prob = rodar(anp, tmp_path / "b", ind)
    assert prob == [] and novo["mudou"] and [p.name for p in (tmp_path / "b").iterdir()] == [novo["producao_poco"]["2026"]["arquivo"]]
    assert novo["producao_poco"]["1983"] == ind["producao_poco"]["1983"]


def test_linha_curta_vale_e_linha_deslocada_nao():
    cab = ",".join(d.COLUNAS_POCO)
    curta = "2018,01/2018,RN,Potiguar,A,1-A-1-RN,TERRA,X,5\n"
    linhas = d.ler_producao((cab + "\n" + curta).encode(), "poco", "x.csv")[2018]
    assert linhas[0][8] == "5" and len(linhas[0]) == len(d.COLUNAS_POCO)
    longa = "2018,01/2018,RN,Potiguar,A,1-A-1-RN,TERRA,X," + ",".join("1" * 14) + "\n"
    with pytest.raises(d.Problema, match="Exemplo: `2018 . 01/2018"):
        d.ler_producao((cab + "\n" + longa).encode(), "poco", "x.csv")


def test_linha_inteira_entre_aspas_e_mes_por_extenso():
    cab = ",".join(d.COLUNAS_POCO)
    inteira = '"2019,01/2019,Alagoas,Alagoas,PARU,4-ALS-39-AL,Mar,Estação,0,""624,251"",0,""5557,15"",""334,501"",,,,,,,,"\n'
    normal = "2019,02/2019,Alagoas,Alagoas,PARU,4-ALS-39-AL,Mar,Estação,0,0,0,0,0,,,,,,,,\n"
    a, b = d.ler_producao((cab + "\n" + inteira + normal).encode(), "poco", "x.csv")[2019]
    assert a[4:13] == ["PARU", "4-ALS-39-AL", "Mar", "Estação", "0", "624,251", "0", "5557,15", "334,501"] and b[8] == "0"
    outra_ordem = ("Ano,Mês/Ano,Campo,Estado,Instalação,Poço,Bacia,Ambiente," + ",".join(d.COLUNAS_POCO[8:])
                   + '\n2025,nov/2025,LAGOA,Espírito Santo,Tanque,7-LS-14-ES,Espírito Santo,TERRA,"115,937",0,"3,246",0,"412,687"' + "," * 8)
    [c] = d.ler_producao(outra_ordem.encode(), "poco", "x.csv")[2025]
    assert (c[1], c[4], c[5], c[6], c[8]) == ("11/2025", "LAGOA", "7-LS-14-ES", "TERRA", "115,937")
    with pytest.raises(d.Problema, match="não puderam"):          # cabeçalho numa ordem e valores em outra
        d.ler_producao((cab + "\n" + outra_ordem.split("\n")[1]).encode(), "poco", "x.csv")


def test_anos_passados_da_zona_vem_em_zip(tmp_path):
    def zipar(**arqs):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            for nome, dados in arqs.items():
                z.writestr(nome.replace("_csv", ".csv").replace("_txt", ".txt"), dados)
        return b.getvalue()
    anp = ANP()
    jan, fev = (zona(("AÇU", "1-A-1-RN", f"01/{m}/2025", "2,00")) for m in ("01", "02"))
    anp.arq[ZON + "2025.zip"] = zipar(a_csv=jan, b_csv=fev)
    ind, prob = rodar(anp, tmp_path / "a")
    assert prob == [] and ind["producao_zona"]["2025"]["meses"] == ["2025-01", "2025-02"]
    # virada do ano: os CSVs mensais de 2026 dão lugar ao ZIP, sem perder meses
    anp.arq[ZON + "2026.zip"] = zipar(a_csv=anp.arq.pop(ZONA4), b_csv=anp.arq.pop(ZONA5))
    novo, prob = rodar(anp, tmp_path / "b", ind)
    assert prob == [] and novo["mudou"] is False
    anp.arq[ZON + "2025.zip"] = zipar(a_csv=jan, leia_txt=b"x")
    assert "esperava só CSV" in rodar(anp, tmp_path / "c", ind)[1][0]


def test_registro_repetido_vale_o_do_ultimo_arquivo():
    a = [["2015", "07/2015", "", "", "A", "P", "", "X", "1"] + [""] * 12] * 2
    b = [["2015", "07/2015", "", "", "a", "P", "", "x", "2"] + [""] * 12]
    assert [r[8] for r in d.juntar("poco", [a, b])] == ["2"]
    assert len(d.juntar("poco", [a])) == 2          # repetição dentro do mesmo arquivo é da ANP: fica


@pytest.mark.parametrize("estragar, trecho", [
    (lambda a: a.arq.update({T_ANO: poco(("05/2026", "A", "1-A-1-RN", "X", "1"))}), "sumiram os meses 2026-06"),
    (lambda a: a.arq.pop(T_ANTIGO), "1983: o ano sumiu"),
    (lambda a: a.arq.update({d.URL_CADASTRO: cadastro(d.MIN_POCOS + 10)}), "tinha 26000 linhas"),
])
def test_encolheu_so_publica_com_ordem(tmp_path, estragar, trecho):
    anp = ANP()
    ind, _ = rodar(anp, tmp_path / "a")
    estragar(anp)
    nada, prob = rodar(anp, tmp_path / "b", ind)
    assert nada is None and any(trecho in p for p in prob)
    aceito, prob = rodar(anp, tmp_path / "c", ind, aceitar_reducao=True)
    assert prob == [] and aceito["mudou"]


@pytest.mark.parametrize("estragar, trecho", [
    (lambda a: a.arq.update({MAR: a.arq[MAR].replace("Poço".encode(), b"Well")}), "não conhece: Well"),
    (lambda a: a.arq.update({MAR: b"<!DOCTYPE html><html>manutencao</html>"}), "devolveu uma página"),
    (lambda a: a.arq.update({MAR: a.arq[MAR].replace(b"05/2026", b"maio")}), "não puderam ser lidas"),
    (lambda a: a.arq.update({d.URL_CADASTRO: cadastro(50)}), "só 50 poços"),
    (lambda a: [a.arq.pop(u) for u in list(a.arq) if u != d.URL_CADASTRO], "Não achei nenhum arquivo"),
])
def test_formato_errado_nunca_publica(tmp_path, estragar, trecho):
    anp = ANP()
    estragar(anp)
    nada, prob = rodar(anp, tmp_path, aceitar_reducao=True)
    assert nada is None and any(trecho in p for p in prob)


def test_novas_tentativas_e_download_incompleto(monkeypatch):
    monkeypatch.setattr(d.time, "sleep", lambda s: None)

    class Resposta(io.BytesIO):
        headers = {"Content-Length": "4"}
    respostas = [OSError("caiu"), Resposta(b"ab"), Resposta(b"abcd")]

    def abrir(req, timeout):
        r = respostas.pop(0)
        if isinstance(r, Exception):
            raise r
        return r
    assert d.Baixador(abrir=abrir).ler("https://www.gov.br/anp/x.csv") == b"abcd"
    with pytest.raises(d.Problema, match="OSError"):
        d.Baixador(tentativas=1, abrir=lambda *a, **k: (_ for _ in ()).throw(OSError())).ler("https://www.gov.br/anp/x.csv")
