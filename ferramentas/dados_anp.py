"""
Prepara a cópia mensal dos dados públicos da ANP: a tabela de poços (cadastro) e a produção de petróleo e gás,
por poço e por zona, em um arquivo por ano. Só lê a ANP e escreve na pasta de saída; quem publica é o workflow
"dados da ANP". Os valores são os da ANP, sem conta nenhuma: muda só a divisão em arquivos.

Uso:  python ferramentas/dados_anp.py SAIDA [--anterior indice.json] [--aceitar-reducao] [--anos 2025-2026]

SAIDA recebe os arquivos novos (.csv.gz), o `indice.json` (o que existe, com SHA-256, linhas e fontes), `notas.md` e,
se algo não conferiu, `problemas.md`. Sai com 0 (pronto; `indice["mudou"]` diz se há o que publicar) ou 1 (não publicar).
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import quote, urljoin

FORMATO = 1
BASE = "https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/"
PAGINA_PRODUCAO = BASE + "fase-de-desenvolvimento-e-producao"
PAGINA_CADASTRO = BASE + "acervo-de-dados-tecnicos"
URL_CADASTRO = BASE + "arquivos/arquivos-acervo-de-dados-tecnicos/tabela-pocos.csv"
TERMOS = "https://www.gov.br/anp/pt-br/acesso-a-informacao/termos-de-uso-privacidade-e-seguranca-1/termos-uso-portal-anp"
AGENTE = "Mozilla/5.0 (compatible; copia-dados-abertos/1.0)"
MAX_BYTES = 300 * 1024 * 1024
REDUCAO_ACEITA = 0.005          # a ANP corrige linhas; mais que 0,5% a menos é tratado como problema
LINHAS_RUINS_ACEITAS = 0.01
MIN_POCOS = 25_000              # a tabela tem ~30 mil poços: menos que isto é arquivo cortado

COLUNAS_POCO = ("Ano,Mês/Ano,Estado,Bacia,Campo,Poço,Ambiente,Instalação,Produção de Óleo (m³),Produção de Condensado (m³),"
                "Produção de Gás Associado (Mm³),Produção de Gás Não Associado (Mm³),Produção de Água (m³),"
                "Injeção de Gás (Mm³),Injeção de Água para Recuperação Secundária (m³),"
                "Injeção de Água para Descarte (m³),Injeção de Gás Carbônico (Mm³),Injeção de Nitrogênio (Mm³),"
                "Injeção de Vapor de Água (t),Injeção de Polímeros (m³),Injeção de Outros Fluidos (m³)").split(",")
COLUNAS_ZONA = ("Zona,Nome poço ANP,Campo,Bacia,Ambiente,Data,Óleo (m³/d),Condensado (m³/d),Petróleo (m³/d),"
                "Gás associado (Mil m³/d),Gás não associado (Mil m³/d),Gás total (Mil m³/d),Água (m³/d),"
                "Água injetada para descarte (m³/d),Água injetada para rec. secundária (m³/d),Vapor injetado (t/d),"
                "Gás injetado (Mil m³/d),CO2 injetado (Mil m³/d),N2 injetado (Mil m³/d),"
                "Outros fluidos injetados (m³/d)").split(",")
TIPOS = {
    "poco": {"arquivo": "producao-poco", "colunas": COLUNAS_POCO, "primeira": "ano", "periodo": "Mês/Ano",
             "chave": ("Campo", "Poço", "Mês/Ano", "Instalação"),
             "essenciais": ("Mês/Ano", "Campo", "Poço", "Produção de Óleo (m³)", "Produção de Água (m³)",
                            "Produção de Gás Associado (Mm³)", "Produção de Gás Não Associado (Mm³)")},
    "zona": {"arquivo": "producao-zona", "colunas": COLUNAS_ZONA, "primeira": "zona", "periodo": "Data",
             "chave": ("Campo", "Zona", "Nome poço ANP", "Data"),
             "essenciais": ("Zona", "Nome poço ANP", "Campo", "Data", "Óleo (m³/d)", "Água (m³/d)")},
}
COLUNAS_CADASTRO = ("POCO", "CADASTRO", "OPERADOR", "ESTADO", "BACIA", "CAMPO", "SITUACAO", "LATITUDE_BASE_DD",
                    "LONGITUDE_BASE_DD")


MESES = {m: i for i, m in enumerate("jan fev mar abr mai jun jul ago set out nov dez".split(), 1)}


class Problema(Exception):
    """Algo que impede a publicação, dito para o mantenedor."""


# ---------------------------------------------------------------- textos
def cab(nome: str) -> str:
    """'[Produção de Óleo (m³)]' → 'producao de oleo (m3)'."""
    n = unicodedata.normalize("NFKD", (nome or "").replace("\ufeff", "").replace("³", "3"))
    n = "".join(c for c in n if not unicodedata.combining(c)).strip().strip("[]").strip().lower()
    return re.sub(r"\s+", " ", n)


def decodificar(dados: bytes) -> str:
    try:
        return dados.decode("utf-8-sig")
    except UnicodeDecodeError:
        return dados.decode("cp1252", errors="replace")


def separador(texto: str) -> str:
    linha = texto.split("\n", 1)[0]
    return ";" if linha.count(";") > linha.count(",") else ","


# ---------------------------------------------------------------- a página da ANP
class _Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hrefs: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "a" and dict(attrs).get("href"):
            self.hrefs.append(dict(attrs)["href"])


def _anos(url: str) -> tuple[int, int] | None:
    for parte in reversed(url.rstrip("/").split("/")[-2:]):
        anos = [int(a) for a in re.findall(r"(?<!\d)(19[4-9]\d|20[0-4]\d)(?!\d)", parte)]
        if anos:
            return min(anos), max(anos)
    return None


def listar(html: str, ignorados: list[str] | None = None) -> list[dict]:
    """Os arquivos de produção da página (as mesmas regras do SIAPP), na ordem em que um corrige o outro. Em
    `ignorados` entram os outros arquivos de dados da página, para o registro da execução."""
    p = _Links()
    p.feed(html)
    achados: dict[str, dict] = {}
    for href in p.hrefs:
        url = urljoin(PAGINA_PRODUCAO, href).split("?")[0].split("#")[0]
        if not url.startswith("https://www.gov.br/anp/") or not url.lower().endswith((".csv", ".zip")):
            continue
        if ("/pt/" in url or "/pm/" in url) and url.lower().endswith(".csv"):
            anos = _anos(url)
            if anos:
                achados[url] = {"tipo": "poco", "url": url, "de": anos[0], "ate": anos[1], "mes": 0}
        elif "producao-por-zona/" in url:
            # o ano corrente sai em um CSV por mês; os anteriores, em um ZIP por ano (2025.zip)
            m = re.search(r"(\d{2})[-_]?(\d{4})\.csv$", url, re.I) or re.search(r"/()(20\d{2})\.zip$", url, re.I)
            if m:
                achados[url] = {"tipo": "zona", "url": url, "de": int(m[2]), "ate": int(m[2]), "mes": int(m[1] or 0)}
    if ignorados is not None:
        todos = {urljoin(PAGINA_PRODUCAO, h).split("?")[0].split("#")[0] for h in p.hrefs}
        ignorados += sorted(u for u in todos - set(achados) if re.search(r"\.(csv|zip|xlsx?|ods)$", u, re.I))
    return sorted(achados.values(), key=lambda a: (a["tipo"], a["de"], a["mes"], a["url"]))


# ---------------------------------------------------------------- baixar
class Baixador:
    """Baixa da ANP, um arquivo por vez, com novas tentativas. `igual` só pergunta se o arquivo mudou."""

    def __init__(self, tentativas: int = 4, espera: float = 5, abrir=urllib.request.urlopen):
        self.tentativas, self.espera, self.abrir = tentativas, espera, abrir

    def _pedir(self, url: str, metodo: str) -> tuple[bytes, dict]:
        erro = ""
        for n in range(self.tentativas if metodo == "GET" else 1):     # a pergunta não vale a espera: sem resposta, baixa
            if n:
                time.sleep(self.espera * 3 ** (n - 1))
            try:
                req = urllib.request.Request(quote(url, safe=":/%@?=&"), method=metodo, headers={"User-Agent": AGENTE})
                with self.abrir(req, timeout=120) as r:
                    dados = r.read(MAX_BYTES + 1) if metodo == "GET" else b""
                    h = {k.lower(): v for k, v in r.headers.items()}
                if len(dados) > MAX_BYTES:
                    raise Problema(f"Arquivo grande demais: {url}")
                tam = h.get("content-length")
                if metodo == "GET" and tam and not h.get("content-encoding") and int(tam) != len(dados):
                    erro = "download incompleto"
                    continue
                return dados, h
            except urllib.error.HTTPError as e:
                erro = f"HTTP {e.code}"
                if e.code in (404, 410):
                    break
            except OSError as e:
                erro = type(e).__name__
        raise Problema(f"A ANP não entregou {url} ({erro}).")

    def ler(self, url: str) -> bytes:
        return self._pedir(url, "GET")[0]

    def fonte(self, url: str) -> tuple[bytes, dict]:
        """O conteúdo e a ficha da fonte, que vai para o índice."""
        dados, h = self._pedir(url, "GET")
        if dados[:200].lstrip().lower().startswith((b"<!doctype", b"<html")):
            raise Problema(f"A ANP devolveu uma página no lugar do arquivo {url}.")
        return dados, {"url": url, "etag": h.get("etag"), "modificado": h.get("last-modified"), "bytes": len(dados),
                       "sha256": hashlib.sha256(dados).hexdigest()}

    def igual(self, antes: dict) -> bool:
        """O arquivo da ANP é o mesmo de `antes`? Na dúvida, não (baixa de novo)."""
        if not (antes.get("etag") or antes.get("modificado")):      # sem com o que comparar, nem pergunta
            return False
        try:
            _, h = self._pedir(antes["url"], "HEAD")
        except Problema:
            return False
        if h.get("etag") and antes.get("etag"):
            return h["etag"] == antes["etag"]
        if h.get("last-modified") and antes.get("modificado"):
            return h["last-modified"] == antes["modificado"] and h.get("content-length") in (None, str(antes["bytes"]))
        return False


# ---------------------------------------------------------------- ler e juntar
def ler_arquivo(dados: bytes, tipo: str, url: str) -> dict[int, list[list[str]]]:
    """Um CSV, ou um ZIP com vários."""
    if not url.lower().endswith(".zip"):
        return ler_producao(dados, tipo, url)
    nome, anos = url.rsplit("/", 1)[-1], {}
    try:
        with zipfile.ZipFile(io.BytesIO(dados)) as z:
            itens = sorted((i for i in z.infolist() if not i.is_dir()), key=lambda i: i.filename)
            if sum(i.file_size for i in itens) > MAX_BYTES:
                raise Problema(f"{nome}: grande demais depois de aberto.")
            csvs = [i for i in itens if i.filename.lower().endswith(".csv")]
            if not csvs or len(csvs) != len(itens):
                raise Problema(f"{nome}: esperava só CSV, e tem {', '.join(i.filename for i in itens[:15])}.")
            for i in csvs:
                for ano, linhas in ler_producao(z.read(i), tipo, f"{nome}/{i.filename.replace('/', ' > ')}").items():
                    anos.setdefault(ano, []).extend(linhas)
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError) as e:
        raise Problema(f"{nome}: o ZIP não abre ({type(e).__name__}).") from e
    return anos


def _desembrulhar(linha: list[str], sep: str) -> list[str]:
    """Em alguns arquivos da ANP (terra 2018, mar 2019 a 2021), a linha inteira vem entre aspas, como uma célula só."""
    if len(linha) > 1 and any(c.strip() for c in linha[1:]) or not linha or sep not in linha[0]:
        return linha
    return next(csv.reader([linha[0]], delimiter=sep), linha)


def _mes_em_numero(texto: str) -> str:
    """'nov/2025' → '11/2025' (terra, 4º trimestre de 2025)."""
    m = re.fullmatch(r"([a-zç]{3})[a-zç]*\.?[/-](\d{4})", texto.strip().lower())
    return f"{MESES[m[1]]:02d}/{m[2]}" if m and m[1] in MESES else texto


def ler_producao(dados: bytes, tipo: str, url: str) -> dict[int, list[list[str]]]:
    """As linhas do arquivo por ano, nas colunas padrão, com os valores como a ANP escreveu (só o mês por extenso vira número)."""
    t, nome = TIPOS[tipo], url.rsplit("/", 1)[-1]
    texto = decodificar(dados)
    padrao = {cab(c): i for i, c in enumerate(t["colunas"])}
    leitor, lugar, cabecalho = None, [], []
    for sep in (separador(texto), ",", ";"):
        leitor = csv.reader(io.StringIO(texto), delimiter=sep)
        for linha in leitor:
            if len(linha) > 3 and cab(linha[0]) == t["primeira"]:
                cabecalho = linha
                lugar = [padrao.get(cab(c)) if c.strip() else -1 for c in linha]
                break
        if lugar:
            break
    if not lugar:
        raise Problema(f"{nome}: não achei o cabeçalho esperado.")
    novas = [c for c, i in zip(cabecalho, lugar) if i is None]
    if novas:
        raise Problema(f"{nome}: colunas que o robô não conhece: {', '.join(novas)}.")
    faltam = [c for c in t["essenciais"] if padrao[cab(c)] not in lugar]
    if faltam:
        raise Problema(f"{nome}: faltam as colunas {', '.join(faltam)}.")
    i_periodo, i_ambiente = t["colunas"].index(t["periodo"]), t["colunas"].index("Ambiente")
    anos: dict[int, list[list[str]]] = {}
    ruins = total = 0
    exemplo = ""
    for linha in leitor:
        if not any(c.strip() for c in linha):
            continue
        total += 1
        linha = _desembrulhar(linha, sep)
        nova = [""] * len(t["colunas"])
        for valor, i in zip(linha, lugar):
            if i >= 0:
                nova[i] = valor.strip()
        nova[i_periodo] = _mes_em_numero(nova[i_periodo])
        m = re.fullmatch(r"(?:\d{1,2}/)?(\d{1,2})/(\d{4})(?: .*)?", nova[i_periodo])
        # linha mais curta: a ANP deixou de fora os vazios do fim. Mais longa com valor sobrando: colunas fora do lugar
        if (not m or not 1 <= int(m[1]) <= 12 or any(c.strip() for c in linha[len(lugar):])
                or cab(nova[i_ambiente]) not in ("terra", "mar", "")):
            ruins += 1
            exemplo = exemplo or " | ".join(linha)[:300]
            continue
        anos.setdefault(int(m[2]), []).append(nova)
    if not anos or ruins > total * LINHAS_RUINS_ACEITAS:
        raise Problema(f"{nome}: {ruins} de {total} linhas não puderam ser lidas. Exemplo: `{exemplo}`. "
                       f"Cabeçalho: `{' | '.join(cabecalho)}`")
    return anos


def _mes(texto: str) -> tuple[int, int]:
    p = texto.split(" ")[0].split("/")
    return int(p[-1]), int(p[-2])


def juntar(tipo: str, partes: list[list[list[str]]]) -> list[list[str]]:
    """Junta as linhas de vários arquivos do mesmo ano. Se dois arquivos trazem o mesmo registro (campo, poço, mês e
    instalação ou zona), vale o último, como no SIAPP."""
    t = TIPOS[tipo]
    i_chave = [t["colunas"].index(c) for c in t["chave"]]
    i_p = t["colunas"].index(t["periodo"])
    juntas: dict[tuple, list[list[str]]] = {}
    for linhas in partes:
        deste: dict[tuple, list[list[str]]] = {}
        for ln in linhas:
            deste.setdefault(tuple(cab(ln[i]) for i in i_chave), []).append(ln)
        juntas.update(deste)
    return sorted((ln for g in juntas.values() for ln in g), key=lambda ln: (_mes(ln[i_p]), [ln[i] for i in i_chave]))


def meses(tipo: str, linhas: list[list[str]]) -> list[str]:
    i = TIPOS[tipo]["colunas"].index(TIPOS[tipo]["periodo"])
    return sorted(f"{a}-{m:02d}" for a, m in {_mes(ln[i]) for ln in linhas})


def total_oleo(tipo: str, linhas: list[list[str]]) -> float:
    """Soma da coluna de óleo, só para o registro da execução (conferir a olho se o ano faz sentido)."""
    i = next(k for k, c in enumerate(TIPOS[tipo]["colunas"]) if "Óleo" in c)
    soma = 0.0
    for ln in linhas:
        v = ln[i].replace(".", "").replace(",", ".") if "," in ln[i] else ln[i]
        try:
            soma += float(v or 0)
        except ValueError:
            pass
    return soma


def para_csv(colunas: list[str], linhas: list[list[str]]) -> bytes:
    f = io.StringIO()
    w = csv.writer(f, lineterminator="\n")
    w.writerow(colunas)
    w.writerows(linhas)
    return f.getvalue().encode("utf-8")


def gravar(pasta: str, base: str, dados: bytes, **info) -> dict:
    """Grava compactado, com um pedaço do SHA-256 no nome: arquivo que muda ganha nome novo, e o índice antigo
    continua certo até o novo entrar."""
    pronto = gzip.compress(dados, 9, mtime=0)
    sha = hashlib.sha256(pronto).hexdigest()
    nome = f"{base}-{sha[:10]}.csv.gz"
    with open(os.path.join(pasta, nome), "wb") as f:
        f.write(pronto)
    return {"arquivo": nome, "bytes": len(pronto), "sha256": sha, **info}


# ---------------------------------------------------------------- conferir
def encolheu(nome: str, antes: dict | None, linhas: int, seus_meses: list[str] | None = None) -> list[str]:
    if not antes:
        return []
    out = []
    if linhas < antes["linhas"] * (1 - REDUCAO_ACEITA):
        out.append(f"{nome}: tinha {antes['linhas']} linhas e agora tem {linhas}.")
    sumiram = sorted(set(antes.get("meses") or []) - set(seus_meses or []))
    if seus_meses is not None and sumiram:
        out.append(f"{nome}: sumiram os meses {', '.join(sumiram)}.")
    return out


def cadastro(bx: Baixador, pasta: str, antes: dict | None) -> tuple[dict, list[str]]:
    if antes and bx.igual(antes["fontes"][0]):
        return antes, []
    dados, ficha = bx.fonte(URL_CADASTRO)
    texto = decodificar(dados)
    leitor = csv.reader(io.StringIO(texto), delimiter=separador(texto))
    colunas = [c.strip().upper() for c in next(leitor, [])]
    faltam = [c for c in COLUNAS_CADASTRO if c not in colunas]
    if faltam:
        raise Problema(f"Tabela de poços: faltam as colunas {', '.join(faltam)}.")
    i = colunas.index("POCO")
    n = sum(1 for ln in leitor if len(ln) > i and ln[i].strip())
    if n < MIN_POCOS:
        raise Problema(f"Tabela de poços: só {n} poços (o normal é perto de 30 mil).")
    return gravar(pasta, "cadastro-pocos", dados, linhas=n, fontes=[ficha]), encolheu("Tabela de poços", antes, n)


def producao(bx: Baixador, pasta: str, arquivos: list[dict], tipo: str, antes: dict, so_anos=None,
             avisar=print) -> tuple[dict, list[str]]:
    """Um arquivo por ano. Um ano só é refeito quando algum arquivo da ANP que o cobre mudou."""
    t = TIPOS[tipo]
    do_tipo = [a for a in arquivos if a["tipo"] == tipo]
    fichas: dict[str, dict] = {}
    lidos: dict[str, dict[int, list]] = {}
    iguais: dict[str, bool] = {}
    problemas: list[str] = []
    saida: dict[str, dict] = {}
    anos = sorted({n for a in do_tipo for n in range(a["de"], a["ate"] + 1)})
    if so_anos:
        anos = [n for n in anos if so_anos[0] <= n <= so_anos[1]]
    for ano in anos:
        usa = [a["url"] for a in do_tipo if a["de"] <= ano <= a["ate"]]
        lidos = {u: v for u, v in lidos.items() if u in usa}        # só o que ainda serve fica na memória
        velho = antes.get(str(ano))
        if velho and [f["url"] for f in velho["fontes"]] == usa:
            for f in velho["fontes"]:
                if f["url"] not in iguais:
                    iguais[f["url"]] = bx.igual(f)
            if all(iguais[u] for u in usa):
                saida[str(ano)] = velho
                continue
        partes = []
        try:
            for u in usa:
                if u not in lidos:
                    avisar(f"baixando {u.rsplit('/', 1)[-1]}")
                    dados, fichas[u] = bx.fonte(u)
                    lidos[u] = ler_arquivo(dados, tipo, u)
                partes.append(lidos[u].get(ano, []))
        except Problema as e:
            if str(e) not in problemas:
                problemas.append(str(e))
            continue
        linhas = juntar(tipo, partes)
        if not linhas:
            if velho:
                problemas.append(f"{t['arquivo']} {ano}: ficou sem nenhuma linha.")
            continue
        m = meses(tipo, linhas)
        avisar(f"{t['arquivo']} {ano}: {len(linhas)} linhas, {m[0]} a {m[-1]} ({len(m)} meses), "
               f"óleo somado {total_oleo(tipo, linhas):,.0f}")
        problemas += encolheu(f"{t['arquivo']} {ano}", velho, len(linhas), m)
        saida[str(ano)] = gravar(pasta, f"{t['arquivo']}-{ano}", para_csv(t["colunas"], linhas), linhas=len(linhas),
                                 meses=m, fontes=[fichas[u] for u in usa])
    if not so_anos:
        problemas += [f"{t['arquivo']} {n}: o ano sumiu da página da ANP."
                      for n in sorted(set(antes) - {str(a) for a in anos})]
    if not saida and not problemas:
        problemas.append(f"Não achei nenhum arquivo de {t['arquivo']} na página da ANP.")
    return saida, problemas


# ---------------------------------------------------------------- tudo
def arquivos_do_indice(ind: dict) -> list[str]:
    return [ind["cadastro"]["arquivo"], *(a["arquivo"] for k in ("producao_poco", "producao_zona")
                                         for a in ind[k].values())]


def preparar(pasta: str, anterior: dict | None = None, bx: Baixador | None = None, aceitar_reducao: bool = False,
             so_anos=None, avisar=print) -> tuple[dict | None, list[str]]:
    """(índice, []) se tudo conferiu; (None, problemas) se não deve ser publicado."""
    bx = bx or Baixador()
    os.makedirs(pasta, exist_ok=True)
    antes = anterior or {}
    problemas: list[str] = []
    ind: dict = {"formato": FORMATO, "gerado_em": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                 "fonte": "Agência Nacional do Petróleo, Gás Natural e Biocombustíveis (ANP)",
                 "paginas": {"cadastro": PAGINA_CADASTRO, "producao": PAGINA_PRODUCAO}, "termos": TERMOS}
    try:
        ind["cadastro"], p = cadastro(bx, pasta, antes.get("cadastro"))
        problemas += p
    except Problema as e:
        problemas.append(str(e))
    try:
        ignorados: list[str] = []
        arquivos = listar(decodificar(bx.ler(PAGINA_PRODUCAO)), ignorados)
        for u in ignorados:
            avisar(f"fora da cópia: {u}")
        for tipo in TIPOS:
            ind[f"producao_{tipo}"], p = producao(bx, pasta, arquivos, tipo, antes.get(f"producao_{tipo}", {}),
                                                  so_anos, avisar)
            problemas += p
    except Problema as e:
        problemas.append(str(e))
    if aceitar_reducao:
        aceitos = [p for p in problemas if re.search(r": (tinha \d|sumiram os meses|o ano sumiu)", p)]
        for p in aceitos:
            avisar(f"redução aceita: {p}")
        problemas = [p for p in problemas if p not in aceitos]
    if problemas:
        return None, problemas
    ind["mudou"] = not antes or arquivos_do_indice(antes) != arquivos_do_indice(ind)
    return ind, []


def _milhar(v: int) -> str:
    return f"{v:,}".replace(",", ".")


def _linha_producao(titulo: str, d: dict) -> str:
    ultimo = max(m for a in d.values() for m in a["meses"])
    return (f"| {titulo}, mês a mês (um arquivo por ano) | {min(d)} a {ultimo[5:]}/{ultimo[:4]} | "
            f"{_milhar(sum(a['linhas'] for a in d.values()))} |")


def notas(ind: dict) -> str:
    dia = "/".join(reversed(ind["gerado_em"][:10].split("-")))
    return f"""Cópia dos dados públicos da ANP, atualizada todo mês. Última mudança: {dia}.

| Dado | Período | Linhas |
|---|---|---|
| Cadastro de poços | tabela atual | {_milhar(ind['cadastro']['linhas'])} |
{_linha_producao('Produção por poço', ind['producao_poco'])}
{_linha_producao('Produção por zona', ind['producao_zona'])}

**Fonte:** ANP, [produção]({PAGINA_PRODUCAO}) e [tabela de poços]({PAGINA_CADASTRO}). Os valores são os da ANP; aqui
eles só foram separados por ano. Se dois arquivos da ANP trazem o mesmo registro, vale o mais novo.

**Uso:** os [termos do portal da ANP]({TERMOS}) autorizam a reprodução sem fins lucrativos, com a fonte citada. Estes
arquivos **não** estão sob a licença CC BY 4.0 das contribuições da comunidade, e esta cópia não é um serviço da ANP.

Os arquivos são CSV compactado (`.csv.gz`), em UTF-8 na produção e como a ANP publica no cadastro. O `indice.json`
lista todos, com a origem de cada um.
"""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("saida")
    ap.add_argument("--anterior")
    ap.add_argument("--aceitar-reducao", action="store_true")
    ap.add_argument("--anos", help="só estes anos (ensaio), ex.: 2025-2026")
    a = ap.parse_args(argv)
    anterior = None
    if a.anterior and os.path.isfile(a.anterior):
        with open(a.anterior, encoding="utf-8") as f:
            anterior = json.load(f)
        if anterior.get("formato") != FORMATO:
            anterior = None
    so_anos = tuple(int(x) for x in a.anos.split("-")) if a.anos else None
    ind, problemas = preparar(a.saida, anterior, aceitar_reducao=a.aceitar_reducao, so_anos=so_anos,
                              avisar=lambda t: print(t, flush=True))
    if problemas:
        texto = "".join(f"- {p}\n" for p in problemas)
        with open(os.path.join(a.saida, "problemas.md"), "w", encoding="utf-8") as f:
            f.write(texto)
        print(texto)
        return 1
    with open(os.path.join(a.saida, "indice.json"), "w", encoding="utf-8") as f:
        json.dump(ind, f, ensure_ascii=False, indent=1)
    with open(os.path.join(a.saida, "notas.md"), "w", encoding="utf-8") as f:
        f.write(notas(ind))
    print(notas(ind))
    print("Há novidade." if ind["mudou"] else "Nada mudou desde a última publicação.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
