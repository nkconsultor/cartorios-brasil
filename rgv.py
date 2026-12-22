"""
Relação Geral de Vacâncias (RGV) — Provimento CN/CNJ 219/2026.

1) Consulta o Painel Nacional de Vacâncias da Corregedoria Nacional (Power BI público) -> situação por tribunal
2) Baixa a lista oficial (PDF) enviada por cada TJ (+ listas extras conhecidas, ex.: TJBA)
3) Lê as linhas de cada lista que trazem o CNS e extrai: situação na lista, critério (provimento/remoção) e datas

    python rgv.py              (tudo)
    python rgv.py --so-ler     (só reprocessa os PDFs já baixados)

Saída: data/editais/rgv.json  ->  {"tribunais": {UF: {...}}, "serventias": {CNS: {...}}, "geradoEm": ...}
Precisa do pdftotext do Xpdf (opção -table). No Windows/MSYS já vem; no Linux use xpdf-tools (variável PDFTOTEXT).
"""
import argparse
import datetime as dt
import glob
import json
import os
import re
import subprocess

import requests

from coletar_rgv import main as consultar_painel

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, "data", "editais")
PDFTOTEXT = os.environ.get("PDFTOTEXT", "pdftotext")
# listas publicadas pelos próprios TJs quando o painel não traz link (concurso em andamento)
EXTRAS = {
    "BA": ("https://www.tjba.jus.br/extrajudicial/wp-content/uploads/2026/07/Lista-de-vacancia-DJE-01jul2026.pdf",
           "Portaria COGEX nº 195/2026 (DJE 01/07/2026)"),
}
# data do edital do concurso em andamento (vacâncias posteriores vão para o concurso seguinte — Prov. 219/2026, art. 7º)
EDITAL_EM_ANDAMENTO = {"BA": ("2025-12-17", "Edital nº 1, de 17/12/2025")}

CNS_RE = re.compile(r"(?<![\d./-])(\d{2}\.\d{3}-\d|\d{5}-\d|\d{6})(?![\d./-])")
DATA_RE = re.compile(r"(?<!\d)(\d{1,2})[/.](\d{1,2})[/.](\d{4})(?!\d)")
PROV_RE = re.compile(r"\bPROVIMENTO\b(?!\s*(N[º°o.]|CNJ|CONJUNTO|\d))", re.I)
REM_RE = re.compile(r"\bREMO[ÇC][ÃA]O\b", re.I)
SIT = [("Sub judice", re.compile(r"\bSUB\s*-?\s*J[UÚ]DICE\b", re.I)),
       ("Vaga", re.compile(r"\bVAG[AO]S?\b", re.I)),
       ("Provida", re.compile(r"\bPROVID[AO]S?\b", re.I)),
       ("Extinta", re.compile(r"\bEXTINT[AO]\b", re.I)),
       ("Anexada/acumulada", re.compile(r"\b(ANEXAD|ACUMULAD)[AO]\b", re.I)),
       ("Desativada", re.compile(r"\bDESATIVAD[AO]\b", re.I)),
       ("Oficializada", re.compile(r"\bOFICIALIZAD[AO]\b", re.I))]


def ms_para_data(v):
    try:
        return dt.datetime.fromtimestamp(int(v) / 1000, dt.timezone.utc).date().isoformat()
    except (TypeError, ValueError):
        return None


def baixar(url, destino):
    r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=180)
    r.raise_for_status()
    if not r.content.startswith(b"%PDF"):
        raise ValueError("não é PDF")
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    with open(destino, "wb") as f:
        f.write(r.content)


def ler_lista(uf, txt, cns_da_uf):
    """Uma entrada por linha com CNS; fica a ocorrência com a data mais recente de cada serventia."""
    res = {}
    for ordem, linha in enumerate(txt.split("\n")):
        achados = [re.sub(r"\D", "", c) for c in CNS_RE.findall(linha)]
        achados = [c for c in achados if c in cns_da_uf]
        if not achados:
            continue
        datas = []
        for d, m, a in DATA_RE.findall(linha):
            try:
                datas.append(dt.date(int(a), int(m), int(d)))
            except ValueError:
                pass
        datas = [d for d in datas if 1800 < d.year <= dt.date.today().year]
        p, r = bool(PROV_RE.search(linha)), bool(REM_RE.search(linha))
        crit = "Provimento" if p and not r else "Remoção" if r and not p else None
        sit = next((nome for nome, rx in SIT if rx.search(linha)), None)
        ult = max(datas).isoformat() if datas else None
        for c in achados:
            atual = res.get(c)
            reg = {"sit": sit, "crit": crit, "data": ult, "linhas": (atual or {}).get("linhas", 0) + 1, "ordem": ordem}
            if atual is None or (ult or "") >= (atual.get("data") or ""):
                # BA: a situação vem como "VAGA (VD)"/"VAGA (VP)": guarda o texto original
                m = re.search(r"\b(VAGA|PROVIDA|SUBJUDICE)(\s*\([A-Z]{1,3}\))?", linha)
                if m:
                    reg["txt"] = m.group(0)
                res[c] = reg
            else:
                atual["linhas"] = reg["linhas"]
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--so-ler", action="store_true")
    a = ap.parse_args()

    lista = {}
    for f in glob.glob(os.path.join(BASE, "data", "lista", "*.json")):
        with open(f, encoding="utf-8") as fh:
            for s in json.load(fh):
                lista[s["cns"]] = s["uf"]

    if a.so_ler and os.path.exists(os.path.join(OUT, "rgv.json")):
        with open(os.path.join(OUT, "rgv.json"), encoding="utf-8") as f:
            trib = json.load(f)["tribunais"]
    else:
        trib = {}
        for uf, x in consultar_painel().items():
            trib[uf] = {"situacao": (x.get("situacao") or "").strip().upper() or None,
                        "envio": ms_para_data(x.get("data_envio")), "competencia": x.get("periodo"),
                        "total": x.get("total_serventias"), "vagasProv": x.get("vagas_provimento"),
                        "vagasRem": x.get("vagas_remocao"), "link": x.get("link") or None, "fonte": "Painel CNJ"}
        for uf, (url, desc) in EXTRAS.items():
            trib.setdefault(uf, {})
            if not trib[uf].get("link"):
                trib[uf]["link"], trib[uf]["fonte"] = url, desc
        for uf, t in sorted(trib.items()):
            if not t.get("link"):
                continue
            try:
                baixar(t["link"], os.path.join(OUT, uf, "rgv.pdf"))
            except Exception as e:  # mantém o PDF anterior, se houver
                print(f"  {uf}: falha ao baixar ({e})")

    anterior = {}
    if os.path.exists(os.path.join(OUT, "rgv.json")):
        with open(os.path.join(OUT, "rgv.json"), encoding="utf-8") as f:
            anterior = json.load(f)

    serv = {}
    for uf, t in sorted(trib.items()):
        pdf = os.path.join(OUT, uf, "rgv.pdf")
        t["lidas"] = 0
        t.pop("mantidoDe", None)
        if t.get("link") and os.path.exists(pdf):
            txt = subprocess.run([PDFTOTEXT, "-q", "-enc", "UTF-8", "-table", pdf, "-"],
                                 capture_output=True).stdout.decode("utf-8", "ignore")
            achou = ler_lista(uf, txt, {c for c, u in lista.items() if u == uf})
            t["lidas"] = len(achou)
            for c, r in achou.items():
                r.pop("ordem", None)
                serv[c] = r
        if not t["lidas"]:  # lista não baixou ou mudou de formato: mantém a leitura anterior
            velhas = {c: r for c, r in anterior.get("serventias", {}).items() if lista.get(c) == uf}
            if velhas:
                serv.update(velhas)
                t["lidas"], t["mantidoDe"] = len(velhas), anterior.get("geradoEm")
                print(f"  {uf}: lista atual não lida; mantidas {len(velhas)} linhas de {anterior.get('geradoEm')}")
        if uf in EDITAL_EM_ANDAMENTO:
            t["edital"], t["editalDesc"] = EDITAL_EM_ANDAMENTO[uf]
        print(f"{uf}: {t.get('situacao') or '-':24} lista={'sim' if t.get('link') else 'não'}  serventias lidas={t['lidas']}")
    with open(os.path.join(OUT, "rgv.json"), "w", encoding="utf-8") as f:
        json.dump({"tribunais": trib, "serventias": serv, "geradoEm": dt.date.today().isoformat()},
                  f, ensure_ascii=False, separators=(",", ":"))
    print(f"{len(serv)} serventias com linha na RGV")


if __name__ == "__main__":
    main()
