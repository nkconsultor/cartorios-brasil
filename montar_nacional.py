"""
Monta o painel nacional a partir do cache de coletar_nacional.py e das fontes em data/ibge, data/externos e
data/editais (rgv.py).

    python montar_nacional.py

Gera:
  painel_nacional.html        arquivo único, abre direto no navegador (dados embutidos)
  site/                       versão para hospedar (index.html + dados/base.json + dados/uf/UF.json sob demanda)
  serventias_nacional.xlsx    tabela completa
  data/snapshots/AAAA-MM-DD.json.gz   retrato desta coleta, comparado com o anterior na aba "O que mudou"
"""
import glob
import gzip
import html
import json
import math
import os
import re
import shutil
import statistics as st
from collections import Counter, defaultdict
from datetime import date, timedelta

import paginas_site
from coletar import DATA, REGIOES, TODAS_UFS

BASE = os.path.dirname(os.path.abspath(__file__))
IBGE = os.path.join(DATA, "ibge")
EXT = os.path.join(DATA, "externos")
EDITAIS = os.path.join(DATA, "editais")
SNAP = os.path.join(DATA, "snapshots")
SITE = os.path.join(BASE, "site")
REGIAO_DA_UF = {u: r for r, us in REGIOES.items() for u in us}
NOME_REGIAO = {"norte": "Norte", "nordeste": "Nordeste", "centro-oeste": "Centro-Oeste", "sudeste": "Sudeste", "sul": "Sul"}
SIGLA = {
    "Notas": "N", "Protesto de Títulos": "PT", "Registro de Imóveis": "RI",
    "Registro Civil das Pessoas Naturais": "RCPN", "Registro de Títulos e Documentos": "RTD",
    "Registro Civil das Pessoas Jurídicas": "RCPJ", "Registro de Distribuição": "DIST",
    "Registro de Interdições e Tutelas": "RIT", "Registro de Contratos Marítimos": "RCM",
}
# código IBGE das capitais
CAPITAIS = {
    "AC": "1200401", "AL": "2704302", "AM": "1302603", "AP": "1600303", "BA": "2927408", "CE": "2304400",
    "DF": "5300108", "ES": "3205309", "GO": "5208707", "MA": "2111300", "MG": "3106200", "MS": "5002704",
    "MT": "5103403", "PA": "1501402", "PB": "2507507", "PE": "2611606", "PI": "2211001", "PR": "4106902",
    "RJ": "3304557", "RN": "2408102", "RO": "1100205", "RR": "1400100", "RS": "4314902", "SC": "4205407",
    "SE": "2800308", "SP": "3550308", "TO": "1721000",
}
# premissas padrão da renda líquida estimada (todas ajustáveis no painel)
PREMISSAS = {"iss": 5, "rep": 0, "custeio": 15, "sal": 2084, "enc": 36, "naoClt": 1200, "ir": 27.5}
# regras próprias de cada estado, usadas no lugar das premissas gerais (o usuário ainda pode ajustar no painel)
PREMISSAS_UF = {
    "SP": {"rep": 37.5, "repRCPN": 16.67,
           "nota": "pela Lei estadual 11.331/2002 (art. 19), o tabelião ou registrador fica com 62,5% dos emolumentos de "
                   "notas, imóveis, títulos e documentos, pessoas jurídicas e protesto, e com 83,33% no registro civil; o "
                   "restante vai ao Estado, à Fazenda, à compensação do registro civil, ao TJ e ao MP.",
           "fonte": "https://legislacao.fazenda.sp.gov.br/Paginas/lei11331.aspx"},
}
FATOR_13 = 13.333 / 12  # 13º salário e 1/3 de férias diluídos no mês
JANELA_EVENTOS = 548  # dias (18 meses) de eventos tirados do histórico de decisões e responsáveis
RE_PER = re.compile(r"(\d{2})/(\d{2})/(\d{4})")
RE_TAG = re.compile(r"<[^>]+>")
RE_EDITAL = re.compile(r"edital|concurso", re.I)
RE_INTERV = re.compile(r"interven[çc]", re.I)


def ler(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def ler_opc(path, padrao):
    return ler(path) if os.path.exists(path) else padrao


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def periodo(txt):
    m = RE_PER.search(txt or "")
    if not m:
        return None
    return f"{m.group(3)}-{1 if int(m.group(2)) <= 6 else 2}"


def anterior(p, n=1):
    a, s = map(int, p.split("-"))
    for _ in range(n):
        a, s = (a, 1) if s == 2 else (a - 1, 2)
    return f"{a}-{s}"


def limpa(t, n):
    t = html.unescape(RE_TAG.sub(" ", t or ""))
    t = re.sub(r"\s+", " ", t).strip()
    return t if len(t) <= n else t[: n - 1] + "…"


def haversine(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


def carregar_ibge():
    mun = {}
    for m in ler(os.path.join(IBGE, "municipios.json")):
        uf = m["microrregiao"]["mesorregiao"]["UF"]["sigla"] if m.get("microrregiao") else m["regiao-imediata"]["regiao-intermediaria"]["UF"]["sigla"]
        mun[str(m["id"])] = {"nome": m["nome"], "uf": uf}
    for c in ler(os.path.join(IBGE, "centroides.json")):
        if c["id"] in mun:
            mun[c["id"]]["lat"] = c["centroide"]["latitude"]
            mun[c["id"]]["lon"] = c["centroide"]["longitude"]
            mun[c["id"]]["area"] = num(c.get("area", {}).get("dimensao"))
    # sede do município (melhor que o centroide para distâncias e para o mapa)
    for i, (la, lo) in ler_opc(os.path.join(EXT, "sedes.json"), {}).items():
        if i in mun:
            mun[i]["lat"], mun[i]["lon"] = la, lo
    pop_file = "pop2026.json" if os.path.exists(os.path.join(IBGE, "pop2026.json")) else "pop.json"
    for s in ler(os.path.join(IBGE, pop_file))[0]["resultados"][0]["series"]:
        i = s["localidade"]["id"]
        if i in mun:
            mun[i]["pop"] = num(list(s["serie"].values())[0])
    for s in ler(os.path.join(IBGE, "pib.json"))[0]["resultados"][0]["series"]:
        i = s["localidade"]["id"]
        if i in mun:
            mun[i]["pib"] = num(list(s["serie"].values())[0])  # mil reais
    por_nome = {}
    for i, m in mun.items():
        por_nome[(norm(m["nome"]), m["uf"])] = i
    return mun, por_nome


def norm(s):
    import unicodedata
    s = unicodedata.normalize("NFD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", s)


def vacancia(decisoes):
    """Retorna (data de início da vacância atual, motivo, menção a edital/concurso após a vacância)."""
    ds = sorted([d for d in decisoes if d.get("data_decisao")], key=lambda d: d["data_decisao"])
    if not ds or not str(ds[-1].get("status", "")).startswith("VAGO"):
        return None, "", ""
    i = len(ds) - 1
    while i > 0 and str(ds[i - 1].get("status", "")).startswith("VAGO"):
        i -= 1
    inicio = ds[i]
    motivo = limpa(inicio.get("decisao"), 220)
    edital = ""
    for d in ds[i:]:
        t = f"{d.get('numero_do_processo') or ''} {d.get('decisao') or ''}"
        if RE_EDITAL.search(t):
            edital = limpa(t, 200)
    return inicio["data_decisao"][:10], motivo, edital


def eventos_do_historico(cns, decisoes, responsaveis, desde):
    """Mudanças recentes que o próprio histórico do CNJ registra (vacância, provimento, intervenção, novo responsável)."""
    ev = []
    ds = sorted([d for d in decisoes if d.get("data_decisao")], key=lambda d: d["data_decisao"])
    ant = ""
    for d in ds:
        s, data = str(d.get("status") or ""), d["data_decisao"][:10]
        if data >= desde:
            if s.startswith("VAGO") and not ant.startswith("VAGO"):
                ev.append([data, cns, "vaga", limpa(d.get("decisao"), 110) or "Declarada vaga"])
            elif s == "PROVIDO" and ant and ant != "PROVIDO":
                ev.append([data, cns, "provida", limpa(d.get("decisao"), 110) or "Provida"])
            elif "INTERVEN" in s and "INTERVEN" not in ant:
                ev.append([data, cns, "interv", limpa(d.get("decisao"), 110) or "Sob intervenção"])
        ant = s
    for r in responsaveis:
        data = (r.get("data_ingresso") or "")[:10]
        if data >= desde:
            ev.append([data, cns, "resp", f"Assumiu {r.get('nome') or '—'} ({(r.get('situacao') or '').lower() or 'responsável'})"])
    # o histórico do CNJ às vezes repete o mesmo registro
    vistos, unicos = set(), []
    for e in ev:
        if tuple(e) not in vistos:
            vistos.add(tuple(e))
            unicos.append(e)
    return unicos


PROV_DESDE = 2016  # provimentos a partir deste ano entram na mediana de tempo até o titular


def tempos_ate_titular(hist_resp):
    """Anos entre o início de cada período vago e a posse do titular seguinte (histórico de responsáveis do CNJ).
    O período vago começa no desligamento do titular anterior ou, sem essa data, no ingresso do primeiro interino."""
    def dia(x):
        try:
            d = date.fromisoformat(str(x)[:10])
            return d if 1900 < d.year <= date.today().year else None
        except (TypeError, ValueError):
            return None
    rs = sorted((r for r in hist_resp if dia(r.get("data_ingresso"))), key=lambda r: r["data_ingresso"])
    out = []
    for i, r in enumerate(rs):
        if i == 0 or not (r.get("situacao") or "").startswith("Titular"):
            continue
        posse = dia(r["data_ingresso"])
        if posse.year < PROV_DESDE:
            continue
        ini = None
        for p in reversed(rs[:i]):
            if (p.get("situacao") or "").startswith("Titular"):
                ini = dia(p.get("data_desligamento")) or ini
                break
            ini = dia(p["data_ingresso"])
        if ini and ini < posse:
            out.append((posse - ini).days / 365.25)
    return out


def resumo_tempos(v):
    if len(v) < 5:
        return {"n": len(v)}
    q = st.quantiles(v, n=4)
    return {"n": len(v), "med": round(st.median(v), 1), "p25": round(q[0], 1), "p75": round(q[2], 1)}


def main():
    mun, por_nome = carregar_ibge()
    hoje = date.today()
    desde_ev = (hoje - timedelta(days=JANELA_EVENTOS)).isoformat()
    lista = {}
    for uf in TODAS_UFS:
        p = os.path.join(DATA, "lista", f"{uf}.json")
        if os.path.exists(p):
            for s in ler(p):
                lista[s["cns"]] = s
    regs, eventos = [], []
    tempos = defaultdict(list)
    for cns, s in lista.items():
        p = os.path.join(DATA, "full", f"{cns}.json")
        if not os.path.exists(p):
            continue
        d = ler(p)
        dados = d.get("dados") or {}
        loc = d.get("localizacao") or {}
        cid = loc.get("cidade") if isinstance(loc.get("cidade"), dict) else {}
        ibge = str(cid.get("codigo_ibge") or "") or por_nome.get((norm(s.get("cidade")), s.get("uf")), "")
        sem, texto = {}, {}
        for a in d.get("arrecadacoes") or []:
            k = periodo(a.get("periodo"))
            if k:
                sem[k] = (num(a.get("arrecadacao")), num(a.get("atos_praticados")))
                if sem[k][0] is None and a.get("arrecadacao") not in (None, "", "None"):
                    texto[k] = limpa(str(a.get("arrecadacao")), 80)  # ex.: faixa de arrecadação, se o CNJ mudar o formato
        resp = s.get("responsavel") if isinstance(s.get("responsavel"), dict) else {}
        situ = s.get("situacao_juridica_cartorio")
        situ = situ.get("descricao", "") if isinstance(situ, dict) else (dados.get("situacao_juridica_cartorio") or "")
        comp = d.get("complementares") or {}
        decs = d.get("decisoes") or []
        vdesde, motivo, edital = vacancia(decs)
        hist_resp = sorted(d.get("responsaveis") or [], key=lambda r: r.get("data_ingresso") or "", reverse=True)
        lim10 = (hoje - timedelta(days=3653)).isoformat()
        lim5 = (hoje - timedelta(days=1826)).isoformat()
        eventos += eventos_do_historico(cns, decs, hist_resp, desde_ev)
        tempos[s.get("uf")] += tempos_ate_titular(hist_resp)
        regs.append({
            "cns": cns, "nome": (s.get("denominacao_fantasia") or dados.get("denominacao_fantasia") or "").strip(),
            "cidade": s.get("cidade") or cid.get("nome"), "uf": s.get("uf"),
            "regiao": NOME_REGIAO.get(REGIAO_DA_UF.get(s.get("uf"), ""), ""), "ibge": ibge,
            "status": s.get("status") or dados.get("status"), "tipo": s.get("tipo_cartorio") or "",
            "situacao": situ or "", "atrib": [SIGLA.get(a.strip(), a.strip()) for a in (s.get("natureza") or "").split("|") if a.strip()],
            "resp": resp.get("nome", ""), "sitResp": resp.get("situacao_juridica_responsavel", ""),
            "respDesde": resp.get("data_ingresso", ""), "nResp": len(hist_resp),
            "nResp10": sum(1 for r in hist_resp if (r.get("data_ingresso") or "") >= lim10),
            "_interv5": any((x.get("data_decisao") or "") >= lim5 and ("INTERVEN" in str(x.get("status") or "") or RE_INTERV.search(x.get("decisao") or ""))
                            for x in decs),
            "vagoDesde": vdesde, "motivo": motivo, "edital": edital,
            "instalacao": (dados.get("instalacao") or "")[:4],
            "colab": num(comp.get("quantidade_total_colaboradores")), "clt": num(comp.get("quantidade_colaboradores_clt")),
            "tel": s.get("telefone") or loc.get("telefone") or "", "email": s.get("email") or loc.get("email") or "",
            "end": ", ".join(x for x in [s.get("endereco"), s.get("numero"), s.get("bairro")] if x),
            "cep": s.get("cep") or "",
            "sem": sem, "semTexto": texto,
            "decisoes": [[(x.get("data_decisao") or "")[:10], x.get("status"), limpa(x.get("numero_do_processo"), 80),
                          limpa(x.get("decisao"), 260 if situ != "PROVIDO" else 140)]
                         for x in sorted(decs, key=lambda x: x.get("data_decisao") or "", reverse=True)[:8 if situ != "PROVIDO" else 3]],
            "hresp": [[r.get("nome"), r.get("situacao"), r.get("data_ingresso"), r.get("data_desligamento")] for r in hist_resp[:8 if situ != "PROVIDO" else 4]],
        })

    # ---- métricas financeiras
    # último semestre: o mais recente com VALOR declarado por pelo menos 60% das serventias
    cont = Counter(p for r in regs for p, v in r["sem"].items() if v[0] is not None)
    ult = max(p for p, c in cont.items() if c >= 0.6 * len(regs))
    sem_valor = Counter(p for r in regs for p in r.get("semTexto", {}))
    for p, n in sorted(sem_valor.items()):
        if p > ult and n >= 0.3 * len(regs):
            msg = (f"O semestre {p} veio sem valor numérico em {n} serventias (formato novo do CNJ?). "
                   f"O painel continua no {ult}: ajuste montar_nacional.py para ler o novo formato.")
            print(("::warning::" if os.environ.get("GITHUB_ACTIONS") else "AVISO: ") + msg)
    p12, p12a = [anterior(ult), ult], [anterior(ult, 3), anterior(ult, 2)]
    for r in regs:
        novos = sorted(p for p in r["semTexto"] if p > ult)
        r["faixa"] = f"{r['semTexto'][novos[-1]]} ({novos[-1].split('-')[1]}º sem/{novos[-1].split('-')[0]})" if novos else None
        g = lambda p, i=0: r["sem"].get(p, (None, None))[i]
        v12 = [g(p) for p in p12]
        r["arr12"] = sum(v12) if None not in v12 else None
        a12 = [g(p, 1) for p in p12]
        r["atos12"] = sum(a12) if None not in a12 else None
        va = [g(p) for p in p12a]
        ant = sum(va) if None not in va else None
        r["arrSem"] = g(ult)
        r["cresc"] = (r["arr12"] / ant - 1) if r["arr12"] and ant else None
        ult6 = [g(anterior(ult, k)) for k in range(6)]
        ult6 = [x for x in ult6 if x is not None]
        r["cv"] = (st.pstdev(ult6) / st.mean(ult6)) if len(ult6) >= 4 and st.mean(ult6) > 0 else None
        c = r["colab"] or 0
        r["porColab"] = r["arr12"] / c if r["arr12"] and c else None
        r["ultDecl"] = max(r["sem"]) if r["sem"] else None
        if r["vagoDesde"]:
            y, m, dd = map(int, r["vagoDesde"].split("-"))
            r["anosVago"] = round((hoje - date(y, m, dd)).days / 365.25, 1)
        else:
            r["anosVago"] = None
        mu = mun.get(r["ibge"], {})
        r["pop"] = mu.get("pop")
        r["pibpc"] = (mu["pib"] * 1000 / mu["pop"]) if mu.get("pib") and mu.get("pop") else None
        r["capital"] = r["ibge"] == CAPITAIS.get(r["uf"])
        cap = mun.get(CAPITAIS.get(r["uf"], ""), {})
        r["distCap"] = round(haversine((mu["lat"], mu["lon"]), (cap["lat"], cap["lon"]))) if mu.get("lat") and cap.get("lat") else None

    # ---- concorrência local: serventias ativas do mesmo município com alguma atribuição em comum
    ativos_mun = defaultdict(list)
    for r in regs:
        if r["status"] == "Ativo" and r["ibge"]:
            ativos_mun[r["ibge"]].append(r)
    for r in regs:
        outros = [x for x in ativos_mun.get(r["ibge"], []) if x is not r]
        viz = [x for x in outros if set(x["atrib"]) & set(r["atrib"])]
        r["conc"] = len(viz) if r["ibge"] else None
        tot = (r["arr12"] or 0) + sum(x["arr12"] or 0 for x in viz)
        r["part"] = round(r["arr12"] / tot, 4) if r["arr12"] and tot else None
        r["unica"] = ",".join(a for a in r["atrib"] if r["ibge"] and not any(a in x["atrib"] for x in outros))

    # ---- Relação Geral de Vacâncias (rgv.py) e concurso
    rgv = ler_opc(os.path.join(EDITAIS, "rgv.json"), {"tribunais": {}, "serventias": {}})
    trib = rgv.get("tribunais", {})
    no_edital = rgv.get("noEdital", {})
    for r in regs:
        x = rgv["serventias"].get(r["cns"]) or {}
        r["rgvSit"], r["rgvCrit"], r["rgvData"], r["rgvTxt"] = x.get("sit"), x.get("crit"), x.get("data"), x.get("txt")
        r["rgvVia"], r["rgvNome"] = x.get("via"), x.get("nomeLista")
        t = trib.get(r["uf"]) or {}
        ne = no_edital.get(r["cns"])
        r["editalCrit"] = ne.get("crit") if ne else None
        vaga = r["situacao"].startswith("VAGO") or r["rgvSit"] in ("Vaga", "Sub judice")
        conc = ""
        if ne:  # consta do anexo do edital (lista oficial das serventias oferecidas)
            conc = "noEdital"
        elif vaga and r["status"] == "Ativo":
            if (t.get("concurso") or {}).get("lista"):  # o edital foi lido e ela não está nele
                conc = "foraEdital"
            elif t.get("situacao") == "CONCURSO EM ANDAMENTO":
                dvac = r["rgvData"] or r["vagoDesde"]
                if t.get("edital") and dvac:
                    conc = "edital" if dvac <= t["edital"] else "proximo"
                else:
                    conc = "ufConcurso"
            elif r["rgvSit"] in ("Vaga", "Sub judice"):
                conc = "rgvVaga"
        r["concurso"] = conc

    # ---- alertas de risco
    for r in regs:
        a, s = [], r["situacao"]
        if "SUB JUDICE" in s or r["rgvSit"] == "Sub judice":
            a.append("sj")
        if "INTERVEN" in s or r["_interv5"]:
            a.append("iv")
        if r["status"] == "Ativo" and r["rgvSit"] in ("Extinta", "Anexada/acumulada", "Desativada"):
            a.append("ex")
        if r["status"] == "Ativo":
            if r["arrSem"] == 0:
                a.append("z")
            elif r["arr12"] is None:
                a.append("sd")
            if r["cresc"] is not None and r["cresc"] <= -0.3:
                a.append("q")
            if r["cv"] is not None and r["cv"] >= 0.5:
                a.append("os")
        if r["nResp10"] >= 4:
            a.append("rt")
        if r["rgvSit"] in ("Vaga", "Provida") and s in ("VAGO", "PROVIDO") and (r["rgvSit"] == "Vaga") != (s == "VAGO"):
            a.append("dv")
        r["alertas"] = ",".join(a)

    # ---- retrato desta coleta e diferenças em relação ao anterior
    os.makedirs(SNAP, exist_ok=True)
    retrato = {r["cns"]: [r["situacao"], r["resp"], r["sitResp"], r["arr12"], r["ultDecl"], r["status"]] for r in regs}
    anteriores = sorted(p for p in glob.glob(os.path.join(SNAP, "*.json.gz")) if os.path.basename(p)[:10] < hoje.isoformat())
    snap_ant = None
    if anteriores:
        snap_ant = os.path.basename(anteriores[-1])[:10]
        with gzip.open(anteriores[-1], "rt", encoding="utf-8") as f:
            velho = json.load(f)
        ja = {(e[1], e[2]) for e in eventos if e[0] >= snap_ant}
        dia = hoje.isoformat()
        for cns, novo in retrato.items():
            v = velho.get(cns)
            if v is None:
                eventos.append([dia, cns, "nova", "Apareceu no Justiça Aberta desde a coleta anterior"])
                continue
            if v[0] != novo[0] and (cns, "vaga") not in ja and (cns, "provida") not in ja:
                eventos.append([dia, cns, "situacao", f"Situação mudou: {v[0] or '—'} → {novo[0] or '—'}"])
            if v[1] != novo[1] and (cns, "resp") not in ja:
                eventos.append([dia, cns, "resp", f"Responsável mudou: {v[1] or '—'} → {novo[1] or '—'}"])
            if v[3] and novo[3] and abs(novo[3] / v[3] - 1) >= 0.2:
                eventos.append([dia, cns, "arrec", f"Arrecadação 12m: {v[3]:,.0f} → {novo[3]:,.0f}".replace(",", ".")])
            if v[5] == "Ativo" and novo[5] != "Ativo":
                eventos.append([dia, cns, "saiu", f"Status mudou para {novo[5]}"])
    with gzip.open(os.path.join(SNAP, f"{hoje.isoformat()}.json.gz"), "wt", encoding="utf-8") as f:
        json.dump(retrato, f, ensure_ascii=False, separators=(",", ":"))
    eventos.sort(key=lambda e: (e[0], e[1]), reverse=True)

    pers = sorted(p for p in cont if p >= "2010-1" and p <= ult)
    print(f"{len(regs)} serventias | último semestre {ult} | sem município IBGE: {sum(1 for r in regs if not r['ibge'] or r['ibge'] not in mun)}")
    print(f"eventos: {len(eventos)} (desde {desde_ev}; retrato anterior: {snap_ant or 'nenhum'})")

    # ---- dados por município (qualidade de vida e acesso)
    idhm = ler_opc(os.path.join(EXT, "idhm.json"), {})
    hom = ler_opc(os.path.join(EXT, "homicidios.json"), {"anos": [], "mun": {}})
    ies = ler_opc(os.path.join(EXT, "ies.json"), {"ano": None, "mun": {}})
    osrm = ler_opc(os.path.join(EXT, "osrm.json"), {})
    aeros = ler_opc(os.path.join(EXT, "aeroportos.json"), [])
    n_anos = max(1, len(hom.get("anos") or []))
    # ---- RAIS: salário de quem trabalha em cartório (CNAE 6912-5) — premissa de salário por estado e dado do município
    rais = ler_opc(os.path.join(EXT, "rais.json"), {})
    cod_uf = {i[:2]: m["uf"] for i, m in mun.items()}
    premissas, prem_uf, rais_info = dict(PREMISSAS), {u: dict(v) for u, v in PREMISSAS_UF.items()}, None
    if rais.get("brasil", {}).get("mediana"):
        # mediana (salário típico), não média: poucos salários muito altos em cartórios grandes puxariam a média
        # para cima e superestimariam a folha das serventias pequenas, que são a maioria
        br = rais["brasil"]["mediana"]
        premissas["sal"] = int(round(br * FATOR_13 / 10) * 10)
        por_uf_rais = {cod_uf[c]: v for c, v in rais["uf"].items() if c in cod_uf}
        for uf, x in por_uf_rais.items():
            if x.get("mediana") and x["n"] >= 30:
                prem_uf.setdefault(uf, {})["salRel"] = round(x["mediana"] / br, 3)
        rais_info = {"ano": rais["ano"], "brasil": rais["brasil"], "uf": por_uf_rais}
    mcols = ["lat", "lon", "idhm", "hom", "homN", "capKm", "capMin", "polo", "poloKm", "poloMin", "aero", "aeroKm", "cursos", "iesN", "iesPub",
             "salCart", "salCartN"]
    mrows = {}
    for i in sorted({r["ibge"] for r in regs if r["ibge"] in mun}):
        m, o, e = mun[i], osrm.get(i, {}), ies["mun"].get(i, {})
        hn = hom["mun"].get(i)
        cap = CAPITAIS.get(m["uf"])
        polo = o.get("polo")
        aero, akm = None, None
        if m.get("lat") is not None and aeros:
            a = min(aeros, key=lambda a: haversine((m["lat"], m["lon"]), (a["lat"], a["lon"])))
            aero, akm = f"{a['iata']} · {a['cidade'] or a['nome']}", round(haversine((m["lat"], m["lon"]), (a["lat"], a["lon"])))
        cap_km = o.get("capKm")
        # rota absurda (ilha, sem estrada, ponto errado): descarta
        if cap_km is not None and i != cap and m.get("lat") and mun.get(cap, {}).get("lat"):
            reta = haversine((m["lat"], m["lon"]), (mun[cap]["lat"], mun[cap]["lon"]))
            if cap_km > 4 * reta + 50:
                cap_km = None
        mrows[i] = [round(m["lat"], 4) if m.get("lat") is not None else None, round(m["lon"], 4) if m.get("lon") is not None else None,
                    idhm.get(i), round(hn / n_anos / m["pop"] * 1e5, 1) if hn is not None and m.get("pop") else None, hn,
                    cap_km, o.get("capMin") if cap_km is not None else None,
                    "" if not polo or polo == i else f"{mun.get(polo, {}).get('nome', '')}/{mun.get(polo, {}).get('uf', '')}",
                    o.get("poloKm"), o.get("poloMin"), aero, akm,
                    e.get("cursos", 0), e.get("ies", 0), e.get("pub", 0),
                    (rais.get("mun", {}).get(i[:6]) or {}).get("mediana"), (rais.get("mun", {}).get(i[:6]) or {}).get("n")]

    # ---- payload compacto (colunas + linhas)
    cols = ["cns", "nome", "cidade", "uf", "regiao", "ibge", "status", "tipo", "situacao", "atrib", "resp", "sitResp",
            "respDesde", "nResp", "nResp10", "vagoDesde", "anosVago", "motivo", "edital", "instalacao", "colab", "clt",
            "arr12", "arrSem", "cresc", "atos12", "porColab", "cv", "ultDecl", "pop", "pibpc", "capital", "distCap",
            "conc", "part", "unica", "rgvSit", "rgvCrit", "rgvData", "rgvTxt", "rgvVia", "rgvNome", "concurso", "editalCrit", "faixa", "alertas",
            "tel", "email", "end", "cep"]
    rnd = lambda v, n=0: (round(v, n) if n else int(round(v))) if isinstance(v, float) else v
    linhas = []
    for r in regs:
        row = []
        for c in cols:
            v = r[c]
            if c == "anosVago":
                v = round(v, 1) if v is not None else None
            elif c in ("cresc", "cv", "part"):
                v = rnd(v, 4) if v is not None else None
            elif isinstance(v, float):
                v = rnd(v)
            elif v == "":
                v = None if c in ("unica", "alertas", "concurso", "edital", "motivo") else v
            row.append(v)
        linhas.append(row)
    hist = {r["cns"]: [rnd(r["sem"][p][0]) if p in r["sem"] and r["sem"][p][0] is not None else None for p in pers] for r in regs}
    det = {r["cns"]: {"d": r["decisoes"], "r": r["hresp"]} for r in regs}
    geo = ler(os.path.join(IBGE, "ufs.geojson"))
    rotulo = lambda p: f"{p.split('-')[1]}º sem/{p.split('-')[0]}"
    payload = {"cols": cols, "rows": linhas, "pers": pers,
               "ultimo": rotulo(ult), "janela": [rotulo(p) for p in p12], "geo": geo,
               "geradoEm": hoje.strftime("%d/%m/%Y"), "geradoIso": hoje.isoformat(),
               "popAno": "2026" if os.path.exists(os.path.join(IBGE, "pop2026.json")) else "2025",
               "mun": {"cols": mcols, "rows": mrows}, "homAnos": hom.get("anos"), "iesAno": ies.get("ano"),
               "cidades": [[int(i), m["nome"], m["uf"], round(m["lat"], 3), round(m["lon"], 3)]
                           for i, m in sorted(mun.items()) if m.get("lat") is not None],
               "repo": paginas_site.config().get("repo"),
               "rgv": trib, "rgvGerado": rgv.get("geradoEm"), "eventos": eventos, "snapAnterior": snap_ant,
               "premissas": premissas, "premUF": prem_uf, "rais": rais_info,
               "ateTitular": {"desde": PROV_DESDE, "uf": {u: resumo_tempos(v) for u, v in sorted(tempos.items()) if u},
                              "brasil": resumo_tempos([x for v in tempos.values() for x in v])}}
    tpl = open(os.path.join(BASE, "painel_nacional_template.html"), encoding="utf-8").read()
    js = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))

    # arquivo único (dados embutidos)
    out = os.path.join(BASE, "painel_nacional.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(tpl.replace("<!--__META__-->", "").replace("/*__DADOS__*/null", js({**payload, "hist": hist, "det": det}).replace("</", "<\\/")))
    print("Gerado:", out, f"({os.path.getsize(out)/1e6:.1f} MB)")

    # versão site: base leve + histórico e decisões por UF, carregados quando a ficha/comparação pede
    shutil.rmtree(SITE, ignore_errors=True)
    os.makedirs(os.path.join(SITE, "dados", "uf"))
    cfg = paginas_site.config()
    n_vagas = sum(1 for r in regs if r["situacao"].startswith("VAGO") and r["status"] == "Ativo")
    with open(os.path.join(SITE, "index.html"), "w", encoding="utf-8") as f:
        f.write(tpl.replace("<!--__META__-->", paginas_site.meta_index(cfg, len(regs), n_vagas)))
    with open(os.path.join(SITE, "dados", "base.json"), "w", encoding="utf-8") as f:
        f.write(js({**payload, "site": True, "siteUrl": cfg["url"]}))
    por_uf = defaultdict(list)
    for r in regs:
        por_uf[r["uf"]].append(r["cns"])
    for uf, cs in por_uf.items():
        with open(os.path.join(SITE, "dados", "uf", f"{uf}.json"), "w", encoding="utf-8") as f:
            f.write(js({"hist": {c: hist[c] for c in cs}, "det": {c: det[c] for c in cs}}))
    with open(os.path.join(SITE, ".nojekyll"), "w") as f:
        f.write("")
    n_pag = paginas_site.gerar(SITE, regs, CONCURSO, [rotulo(p) for p in p12], hoje.isoformat())
    print(f"Páginas por serventia: {n_pag} (+ índice por estado, sitemap.xml e robots.txt)")
    tam = sum(os.path.getsize(p) for p in glob.glob(os.path.join(SITE, "**", "*"), recursive=True) if os.path.isfile(p))
    print(f"Gerado: site/ ({tam/1e6:.1f} MB; base.json {os.path.getsize(os.path.join(SITE, 'dados', 'base.json'))/1e6:.1f} MB)")

    gerar_excel(regs, ult, p12, mrows, mcols, premissas, prem_uf)
    shutil.copy(os.path.join(BASE, "serventias_nacional.xlsx"), os.path.join(SITE, "serventias_nacional.xlsx"))


def premissas_de(r, premissas, prem_uf):
    """Premissas do estado da serventia (mesma regra do painel)."""
    p, e = dict(premissas), prem_uf.get(r["uf"], {})
    if e.get("salRel") is not None:
        p["sal"] = round(premissas["sal"] * e["salRel"] / 10) * 10
    if e.get("rep") is not None:
        so_rc = r["atrib"] and all(a in ("RCPN", "RIT") for a in r["atrib"])
        p["rep"] = e["repRCPN"] if so_rc and e.get("repRCPN") is not None else e["rep"]
    return p


def liquido_padrao(r, premissas=PREMISSAS, prem_uf=None):
    """Mesma conta do painel, com as premissas padrão de cada estado (para a planilha)."""
    if r["arr12"] is None or r["colab"] is None:
        return None
    p = premissas_de(r, premissas, prem_uf or {})
    clt = r["clt"] or 0
    outros = max(0, r["colab"] - clt)
    b = r["arr12"]
    antes = b * (1 - (p["iss"] + p["rep"] + p["custeio"]) / 100) - clt * p["sal"] * 12 * (1 + p["enc"] / 100) - outros * p["naoClt"] * 12
    return (antes - max(0, antes) * p["ir"] / 100) / 12


ALERTAS = {"sj": "sub judice", "iv": "intervenção", "ex": "lista do TJ: extinta/anexada", "z": "arrecadação zerada",
           "sd": "sem arrecadação declarada", "q": "queda > 30% em 12m", "os": "receita muito oscilante",
           "rt": "alta rotatividade de responsáveis", "dv": "CNJ e lista do TJ divergem"}
CONCURSO = {"noEdital": "no edital do concurso (lista oficial)", "foraEdital": "fora do edital atual (próximo concurso)",
            "edital": "provável no concurso em andamento", "proximo": "vacância posterior ao edital (próximo concurso)",
            "ufConcurso": "TJ com concurso em andamento", "rgvVaga": "vaga na RGV (aguarda concurso)"}


def gerar_excel(regs, ult, p12, mrows, mcols, premissas=PREMISSAS, prem_uf=None):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    rot = lambda p: f"{p.split('-')[1]}º sem/{p.split('-')[0]}"
    mi = {c: i for i, c in enumerate(mcols)}
    for r in regs:
        m = mrows.get(r["ibge"])
        for c in ("idhm", "hom", "capKm", "polo", "poloKm", "aero", "aeroKm", "cursos"):
            r["m_" + c] = m[mi[c]] if m else None
        r["liq"] = liquido_padrao(r, premissas, prem_uf)
        r["alertasTxt"] = "; ".join(ALERTAS[a] for a in (r["alertas"] or "").split(",") if a)
        r["concursoTxt"] = CONCURSO.get(r["concurso"], "")
    wb = Workbook()
    ws = wb.active
    ws.title = "Serventias"
    cols = [("CNS", "cns", 9, None), ("Serventia", "nome", 46, None), ("Cidade", "cidade", 22, None), ("UF", "uf", 5, None),
            ("Região", "regiao", 12, None), ("Situação", "situacao", 14, None), ("Vaga desde", "vagoDesde", 11, None),
            ("Anos vaga", "anosVago", 8, "0.0"), ("Concurso", "concursoTxt", 26, None), ("Edital: critério", "editalCrit", 11, None),
            ("Lista do TJ (RGV): situação", "rgvSit", 12, None), ("RGV: critério", "rgvCrit", 12, None),
            ("Tipo", "tipo", 13, None), ("Atribuições", "atrib", 24, None),
            ("Status", "status", 9, None), ("Responsável", "resp", 30, None), ("Situação responsável", "sitResp", 18, None),
            (f"Arrecadação 12m ({rot(p12[0])} + {rot(p12[1])})", "arr12", 18, "R$ #,##0"),
            ("Líquido estimado/mês (premissas padrão)", "liq", 16, "R$ #,##0"),
            (f"Arrecadação {rot(ult)}", "arrSem", 16, "R$ #,##0"), ("Crescimento 12m", "cresc", 11, "0.0%"),
            ("Variação semestral (CV)", "cv", 11, "0.0%"), ("Atos 12m", "atos12", 10, "#,##0"),
            ("Colaboradores", "colab", 10, "#,##0"), ("CLT", "clt", 8, "#,##0"), ("Arrecadação por colaborador", "porColab", 16, "R$ #,##0"),
            ("Concorrentes no município", "conc", 11, "#,##0"), ("Participação na arrecadação local", "part", 12, "0%"),
            ("Única do município em", "unica", 12, None), ("Alertas", "alertasTxt", 30, None),
            ("População município", "pop", 13, "#,##0"), ("PIB per capita", "pibpc", 13, "R$ #,##0"),
            ("IDH-M 2010", "m_idhm", 9, "0.000"), ("Homicídios por 100 mil/ano", "m_hom", 11, "0.0"),
            ("Capital", "capital", 8, None), ("Capital de carro (km)", "m_capKm", 11, "#,##0"),
            ("Capital em linha reta (km)", "distCap", 11, "#,##0"), ("Cidade de 100 mil+ mais próxima", "m_polo", 22, None),
            ("Distância até ela (km)", "m_poloKm", 10, "#,##0"), ("Aeroporto com voo regular mais próximo", "m_aero", 24, None),
            ("Aeroporto (km, linha reta)", "m_aeroKm", 10, "#,##0"), ("Cursos superiores presenciais", "m_cursos", 10, "#,##0"),
            ("Instalação", "instalacao", 9, None), ("Telefone", "tel", 14, None), ("E-mail", "email", 28, None),
            ("Motivo da vacância", "motivo", 60, None), ("Menção a edital/concurso", "edital", 60, None)]
    for i, (t, _, w, _) in enumerate(cols, 1):
        c = ws.cell(1, i, t)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F3864")
        c.alignment = Alignment(wrap_text=True, vertical="center")
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.row_dimensions[1].height = 54
    for j, r in enumerate(sorted(regs, key=lambda r: -(r["arr12"] or -1)), 2):
        for i, (_, k, _, fmt) in enumerate(cols, 1):
            v = r[k]
            if k == "atrib":
                v = ", ".join(v)
            elif k == "capital":
                v = "Sim" if v else ""
            if isinstance(v, str):
                v = ILLEGAL_CHARACTERS_RE.sub(" ", v)
            c = ws.cell(j, i, v)
            if fmt:
                c.number_format = fmt
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(cols))}{len(regs) + 1}"
    out = os.path.join(BASE, "serventias_nacional.xlsx")
    wb.save(out)
    print("Gerado:", out)


if __name__ == "__main__":
    main()
