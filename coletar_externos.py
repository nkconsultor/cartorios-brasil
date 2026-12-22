"""
Fontes externas de qualidade de vida e acesso, por município (cache em data/externos/).

    python coletar_externos.py                 # todas as fontes que ainda não foram baixadas
    python coletar_externos.py osrm --refazer  # refaz uma fonte

Fontes:
  sedes       coordenadas da sede de cada município (repositório kelvins/municipios-brasileiros, base IBGE)
  idhm        IDH-M 2010 (Atlas do Desenvolvimento Humano/PNUD, via API de pesquisas do IBGE: 10111/329756)
  aeroportos  aeroportos com voo regular (OurAirports, campo scheduled_service)
  ies         ensino superior presencial no município (INEP, Censo da Educação Superior, microdados de cursos)
  homicidios  óbitos por agressão (X85–Y09) e intervenção legal (Y35–Y36), por município de residência
              (DATASUS/SIM via TabNet), soma dos 3 últimos anos fechados
  osrm        distância e tempo de carro até a capital do estado e até a cidade de 100 mil habitantes ou mais
              mais próxima (servidor público de demonstração do OSRM; ~1 consulta por segundo)

São dados estáveis (anuais): rodam uma vez e o resultado fica salvo; a atualização mensal não precisa refazê-los.
"""
import argparse
import csv
import io
import json
import math
import os
import re
import sys
import time
import urllib.parse
import zipfile

import requests

from montar_nacional import CAPITAIS, IBGE, carregar_ibge

BASE = os.path.dirname(os.path.abspath(__file__))
EXT = os.path.join(BASE, "data", "externos")
UA = {"User-Agent": "coletor-cartorios/1.0"}
ANOS_SIM = (2022, 2023, 2024)


def caminho(nome):
    return os.path.join(EXT, nome)


def salvar(nome, obj):
    os.makedirs(EXT, exist_ok=True)
    tmp = caminho(nome) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, caminho(nome))


def ler_json(nome):
    with open(caminho(nome), encoding="utf-8") as f:
        return json.load(f)


def get(url, **kw):
    for t in range(5):
        try:
            r = requests.get(url, headers=UA, timeout=kw.pop("timeout", 120), **kw)
            if r.status_code == 200:
                return r
            print(f"  HTTP {r.status_code} em {url[:90]}")
        except requests.RequestException as e:
            print(f"  {type(e).__name__} em {url[:90]}")
        time.sleep(3 * (t + 1))
    raise RuntimeError(f"falhou: {url}")


def haversine(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


# ---------------------------------------------------------------- fontes

def sedes():
    url = "https://raw.githubusercontent.com/kelvins/municipios-brasileiros/main/csv/municipios.csv"
    out = {}
    for r in csv.DictReader(io.StringIO(get(url).content.decode("utf-8"))):
        out[r["codigo_ibge"]] = [round(float(r["latitude"]), 5), round(float(r["longitude"]), 5)]
    salvar("sedes.json", out)
    print(f"sedes: {len(out)} municípios")


def idhm():
    mun, _ = carregar_ibge()
    ids = sorted(mun)
    por6 = {i[:6]: i for i in ids}
    out = {}
    for k in range(0, len(ids), 150):
        url = ("https://servicodados.ibge.gov.br/api/v1/pesquisas/10111/periodos/2010/indicadores/329756/resultados/"
               + "|".join(ids[k:k + 150]))
        for bloco in get(url).json():
            for r in bloco.get("res", []):
                v = (r.get("res") or {}).get("2010")
                loc = str(r.get("localidade"))
                cod = por6.get(loc[:6])
                try:
                    if cod:
                        out[cod] = float(v)
                except (TypeError, ValueError):
                    pass
        time.sleep(0.3)
    salvar("idhm.json", out)
    print(f"idhm: {len(out)} municípios (os criados depois de 2010 não têm)")


def aeroportos():
    url = "https://davidmegginson.github.io/ourairports-data/airports.csv"
    out = []
    for r in csv.DictReader(io.StringIO(get(url).content.decode("utf-8"))):
        if r["iso_country"] != "BR" or r["scheduled_service"] != "yes":
            continue
        if r["type"] not in ("large_airport", "medium_airport", "small_airport"):
            continue
        out.append({"iata": r["iata_code"] or r["ident"], "nome": r["name"], "cidade": r["municipality"],
                    "lat": round(float(r["latitude_deg"]), 5), "lon": round(float(r["longitude_deg"]), 5),
                    "porte": {"large_airport": "grande", "medium_airport": "médio"}.get(r["type"], "pequeno")})
    salvar("aeroportos.json", out)
    print(f"aeroportos: {len(out)} com voo regular")


def ies():
    pasta = caminho("inep")
    os.makedirs(pasta, exist_ok=True)
    zpath = os.path.join(pasta, "censo_superior.zip")
    if not os.path.exists(zpath):
        for ano in (2025, 2024, 2023):
            url = f"https://download.inep.gov.br/microdados/microdados_censo_da_educacao_superior_{ano}.zip"
            r = requests.get(url, headers=UA, timeout=600, stream=True)
            if r.status_code == 200:
                with open(zpath + ".tmp", "wb") as f:
                    for ch in r.iter_content(1 << 20):
                        f.write(ch)
                os.replace(zpath + ".tmp", zpath)
                print(f"  INEP: censo {ano} baixado")
                break
    with zipfile.ZipFile(zpath) as z:
        nome = next(n for n in z.namelist() if re.search(r"CADASTRO_CURSOS_\d{4}\.CSV$", n, re.I))
        ano = re.search(r"(\d{4})\.CSV$", nome, re.I).group(1)
        with z.open(nome) as fh:
            rd = csv.DictReader(io.TextIOWrapper(fh, encoding="latin-1"), delimiter=";")
            agg = {}
            for r in rd:
                if r.get("TP_MODALIDADE_ENSINO") != "1" or not r.get("CO_MUNICIPIO"):
                    continue
                if r.get("TP_NIVEL_ACADEMICO") not in (None, "", "1"):
                    continue
                m = agg.setdefault(r["CO_MUNICIPIO"], {"cursos": 0, "ies": set(), "pub": set(), "mat": 0})
                m["cursos"] += 1
                m["ies"].add(r["CO_IES"])
                if r.get("TP_REDE") == "1":
                    m["pub"].add(r["CO_IES"])
                try:
                    m["mat"] += int(float(r.get("QT_MAT") or 0))
                except ValueError:
                    pass
    out = {k: {"cursos": v["cursos"], "ies": len(v["ies"]), "pub": len(v["pub"]), "mat": v["mat"]} for k, v in agg.items()}
    salvar("ies.json", {"ano": int(ano), "mun": out})
    print(f"ies: {len(out)} municípios com graduação presencial (censo {ano})")


def _tabnet_uf(uf, grupos_txt):
    deff = f"sim/cnv/obt10{uf.lower()}.def"
    form = get(f"http://tabnet.datasus.gov.br/cgi/deftohtm.exe?{deff}").content.decode("latin-1")
    campos = []
    grupos = []
    for m in re.finditer(r"<SELECT([^>]*)>(.*?)</SELECT>", form, re.S | re.I):
        nome = re.search(r'NAME="([^"]+)"', m.group(1), re.I).group(1)
        if not nome.startswith("S"):
            continue
        if nome.startswith("SGrupo_CID"):
            for val, txt in re.findall(r'<OPTION[^>]*VALUE="([^"]*)"[^>]*>([^<\n]*)', m.group(2), re.I):
                t = txt.strip().lower()
                if any(g in t for g in grupos_txt):
                    grupos.append(val)
            campos += [(nome, g) for g in grupos]
        else:
            campos.append((nome, "TODAS_AS_CATEGORIAS__"))
    arquivos = [f"obt{uf.lower()}{str(a)[2:]}.dbf" for a in ANOS_SIM]
    campos = [("Linha", "Município"), ("Coluna", "--Não-Ativa--"), ("Incremento", "Óbitos_p/Residênc")] + \
             [("Arquivos", a) for a in arquivos] + campos + [("formato", "prn"), ("mostre", "Mostra")]
    corpo = urllib.parse.urlencode(campos, encoding="latin-1")
    r = requests.post(f"http://tabnet.datasus.gov.br/cgi/tabcgi.exe?{deff}", data=corpo, timeout=180,
                      headers={**UA, "Content-Type": "application/x-www-form-urlencoded"})
    txt = r.content.decode("latin-1")
    pre = re.search(r"<PRE>(.*?)</PRE>", txt, re.S | re.I)
    if not grupos or not pre:
        raise RuntimeError(f"TabNet {uf}: resposta inesperada ({len(txt)} bytes, grupos={grupos})")
    out = {}
    for linha in pre.group(1).splitlines():
        m = re.match(r'\s*"?(\d{6})\s[^";]*"?;\s*"?([\d.]+|-)"?', linha)
        if m:
            out[m.group(1)] = 0 if m.group(2) == "-" else int(m.group(2).replace(".", ""))
    return out


def homicidios():
    mun, _ = carregar_ibge()
    por6 = {i[:6]: i for i in mun}
    arq = caminho("homicidios.json")
    feito = ler_json("homicidios.json") if os.path.exists(arq) else {"anos": list(ANOS_SIM), "mun": {}, "ufs": []}
    for uf in sorted({m["uf"] for m in mun.values()}):
        if uf in feito["ufs"]:
            continue
        dados = _tabnet_uf(uf, ("agress", "intervenç", "intervenc"))
        for c6, n in dados.items():
            if c6 in por6:
                feito["mun"][por6[c6]] = n
        # municípios sem nenhum óbito no período não aparecem na tabela: zero
        for i, m in mun.items():
            if m["uf"] == uf:
                feito["mun"].setdefault(i, 0)
        feito["ufs"].append(uf)
        salvar("homicidios.json", feito)
        print(f"  homicídios {uf}: {sum(dados.values())} óbitos em {len(dados)} municípios")
        time.sleep(1)
    print(f"homicidios: {len(feito['mun'])} municípios, anos {ANOS_SIM}")


def osrm():
    mun, _ = carregar_ibge()
    sed = ler_json("sedes.json")
    pts = {i: sed[i] for i in mun if i in sed}
    polos = [i for i in pts if (mun[i].get("pop") or 0) >= 100_000]
    arq = caminho("osrm.json")
    res = ler_json("osrm.json") if os.path.exists(arq) else {}

    def tabela(origem, destinos):
        coords = ";".join(f"{pts[i][1]},{pts[i][0]}" for i in [origem] + destinos)
        url = f"https://router.project-osrm.org/table/v1/driving/{coords}?sources=0&annotations=distance,duration"
        j = get(url, timeout=90).json()
        time.sleep(1.1)
        if j.get("code") != "Ok":
            raise RuntimeError(j.get("code"))
        return j["distances"][0][1:], j["durations"][0][1:]

    def rodar(origem, destinos, chave_km, chave_min):
        pend = [d for d in destinos if chave_km not in res.get(d, {})]
        for k in range(0, len(pend), 99):
            lote = pend[k:k + 99]
            dist, dur = tabela(origem, lote)
            for d, km, s in zip(lote, dist, dur):
                r = res.setdefault(d, {})
                r[chave_km] = round(km / 1000) if km is not None else None
                r[chave_min] = round(s / 60) if s is not None else None
            salvar("osrm.json", res)

    n = 0
    for uf, cap in sorted(CAPITAIS.items()):
        cap = str(cap)
        dest = [i for i in pts if mun[i]["uf"] == uf and i != cap]
        rodar(cap, dest, "capKm", "capMin")
        res.setdefault(cap, {}).update({"capKm": 0, "capMin": 0})
        n += 1
        print(f"  capital {uf}: {len(dest)} municípios", flush=True)
    salvar("osrm.json", res)
    # cidade de 100 mil+ mais próxima (em linha reta) e o caminho de carro até ela
    alvo = {}
    for i in pts:
        if i in polos:
            res.setdefault(i, {}).update({"polo": i, "poloKm": 0, "poloMin": 0})
            continue
        p = min(polos, key=lambda q: haversine(pts[i], pts[q]))
        res.setdefault(i, {})["polo"] = p
        alvo.setdefault(p, []).append(i)
    for k, (p, dest) in enumerate(sorted(alvo.items())):
        rodar(p, dest, "poloKm", "poloMin")
        if k % 25 == 0:
            print(f"  polos: {k}/{len(alvo)}", flush=True)
    salvar("osrm.json", res)
    print(f"osrm: {len(res)} municípios")


FONTES = {"sedes": sedes, "idhm": idhm, "aeroportos": aeroportos, "ies": ies, "homicidios": homicidios, "osrm": osrm}
ARQ = {"sedes": "sedes.json", "idhm": "idhm.json", "aeroportos": "aeroportos.json", "ies": "ies.json",
       "homicidios": "homicidios.json", "osrm": "osrm.json"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("fontes", nargs="*", default=list(FONTES))
    ap.add_argument("--refazer", action="store_true")
    a = ap.parse_args()
    for f in a.fontes:
        completo = os.path.exists(caminho(ARQ[f])) and f not in ("homicidios", "osrm")
        if completo and not a.refazer:
            print(f"{f}: já existe ({ARQ[f]})")
            continue
        if a.refazer and os.path.exists(caminho(ARQ[f])):
            os.remove(caminho(ARQ[f]))
        try:
            FONTES[f]()
        except Exception as e:
            print(f"{f}: FALHOU — {e}", file=sys.stderr)


if __name__ == "__main__":
    main()
