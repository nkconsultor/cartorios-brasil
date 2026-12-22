"""
Relação Geral de Vacâncias (RGV) — Provimento CN/CNJ 219/2026.

1) Consulta o Painel Nacional de Vacâncias da Corregedoria Nacional (Power BI público) -> situação por tribunal
2) Baixa a lista oficial (PDF) enviada por cada TJ (+ listas extras conhecidas, ex.: TJBA)
3) Lê as linhas de cada lista que trazem o CNS e extrai: situação na lista, critério (provimento/remoção) e datas
   (listas com o CNS quebrado, sem CNS ou sem texto: leitores_rgv.py)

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
import time
import subprocess

import requests

from coletar_rgv import main as consultar_painel
from leitores_rgv import LEITURA, ler_edital, ler_especial

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, "data", "editais")
PDFTOTEXT = os.environ.get("PDFTOTEXT", "pdftotext")
# listas publicadas pelos próprios TJs quando o painel não traz link (concurso em andamento)
EXTRAS = {
    "BA": ("https://www.tjba.jus.br/extrajudicial/wp-content/uploads/2026/07/Lista-de-vacancia-DJE-01jul2026.pdf",
           "Portaria COGEX nº 195/2026 (DJE 01/07/2026)"),
    "MG": ("https://www8.tjmg.jus.br/institucional/at/pdf/cav00202026.pdf",
           "Aviso nº 20/CGJ/2026 (DJe 15/07/2026)"),
}
# Concursos em andamento ou parados: edital, situação e, quando o anexo do edital traz o CNS, a lista exata das
# serventias oferecidas (o painel do CNJ não traz essa lista). Atualize aqui quando sair edital novo.
# "data" é a do edital: sem a lista, vacâncias posteriores a ela vão para o concurso seguinte (Prov. 219/2026, art. 7º).
CONCURSOS = {
    "BA": {"desc": "Edital nº 1 – TJBA Notários, de 17/12/2025 (Cebraspe); lista republicada pelo Edital nº 2, de 03/03/2026",
           "data": "2025-12-17", "situacao": "em andamento",
           "url": "https://www.tjba.jus.br/portal/wp-content/uploads/2026/03/Edital-2_2026-Cartorios.pdf"},
    "MS": {"desc": "VI Concurso — Edital nº 01/2025, de 06/10/2025 (FGV)", "data": "2025-10-06", "situacao": "em andamento",
           "url": "https://conhecimento.fgv.br/sites/default/files/concursos/edital-tjms-notarial-2025-com-2a-retificacao.pdf"},
    "RN": {"desc": "Edital nº 01/2025 (FGV), retificado em 28/09/2026", "data": "2025-09-15", "situacao": "em andamento",
           "url": "https://conhecimento.fgv.br/sites/default/files/concursos/tjrn-notario-edital-retificado-28.09.26.pdf"},
    "MT": {"desc": "Edital TJMT/DGP nº 48, de 20/10/2025 (Cebraspe); lista do Edital TJMT/CGJ nº 04/2026",
           "data": "2025-10-20", "situacao": "em andamento",
           "url": "https://cdn.cebraspe.org.br/concursos/tj_mt_25_notarios/arquivos/"
                  "6500401BB1E96C8AF9F9DA0910FF96202FF79B66FE7A9E9E516DFAA4B169DF9B.pdf"},
    "PA": {"desc": "Edital nº 001/2025, de 25/06/2025 (IESES)", "data": "2025-06-25",
           "situacao": "suspenso por liminar do CNJ em 07/05/2026 (situação posterior não confirmada)",
           "url": "https://concursos-serventias.cloud.cnj.jus.br/concurso/"
                  "ii-concurso-publico-de-provas-e-titulos-para-outorga-de-serventias-vagas-do-estado-do-para/NDg=/MTk2Nw=="},
    "MG": {"desc": "Edital nº 1/2024",
           "situacao": "suspenso e parcialmente anulado pelo CNJ em 2026; nova comissão examinadora nomeada em 20/07/2026"},
    "PE": {"desc": "Edital nº 1, de 17/07/2024 (Cebraspe)", "data": "2024-07-17",
           "situacao": "na fase final de reescolha das serventias (Edital Conjunto nº 14/2026)"},
    "MA": {"desc": "Edital nº 001/2023",
           "situacao": "escolha em 30/04/2026, seguida de reescolha; as serventias que sobrarem vão para o próximo concurso"},
}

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


def baixar(url, destino, tentativas=4):
    """Baixa um PDF. Se o servidor pedir calma (HTTP 429) ou oscilar (5xx), espera e tenta de novo:
    o servidor de formulários do CNJ limita o ritmo de quem acessa de fora do Brasil, como o GitHub."""
    for tent in range(tentativas):
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=180)
        if r.status_code in (429, 500, 502, 503, 504) and tent < tentativas - 1:
            pedido = r.headers.get("Retry-After", "")
            espera = min(int(pedido), 300) if pedido.isdigit() else 0
            time.sleep(max(espera, 20 * (tent + 1)))
            continue
        break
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

    lista, registros = {}, {}
    for f in glob.glob(os.path.join(BASE, "data", "lista", "*.json")):
        with open(f, encoding="utf-8") as fh:
            for s in json.load(fh):
                lista[s["cns"]] = s["uf"]
                registros.setdefault(s["uf"], []).append(s)

    anterior = {}
    if os.path.exists(os.path.join(OUT, "rgv.json")):
        with open(os.path.join(OUT, "rgv.json"), encoding="utf-8") as f:
            anterior = json.load(f)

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
        if not trib[uf].get("link") or trib[uf].get("link") == url:
            trib[uf]["link"], trib[uf]["fonte"] = url, desc
    if not a.so_ler:
        for uf, t in sorted(trib.items()):
            if not t.get("link"):
                continue
            try:
                baixar(t["link"], os.path.join(OUT, uf, "rgv.pdf"))
            except Exception as e:  # mantém o PDF anterior, se houver
                print(f"  {uf}: falha ao baixar ({e})")
            time.sleep(2)  # sem pressa: são ~30 arquivos no mesmo servidor

    # editais de concurso: lista exata das serventias oferecidas
    no_edital = {}
    for t in trib.values():
        t.pop("concurso", None)
    for uf, cfg in CONCURSOS.items():
        t = trib.setdefault(uf, {})
        t["concurso"] = dict(cfg)
        if not cfg.get("url"):
            continue
        pdf = os.path.join(OUT, uf, "edital.pdf")
        if not a.so_ler:
            try:
                baixar(cfg["url"], pdf)
            except Exception as e:
                print(f"  {uf}: falha ao baixar o edital ({e})")
        lidos = {}
        if os.path.exists(pdf):
            try:
                lidos = ler_edital(pdf, {c for c, u in lista.items() if u == uf}, PDFTOTEXT)
            except Exception as e:
                print(f"  {uf}: falha ao ler o edital ({e})")
        if not lidos:  # mantém a leitura anterior
            lidos = {c: x.get("crit") for c, x in anterior.get("noEdital", {}).items() if x.get("uf") == uf}
        for c, crit in lidos.items():
            no_edital[c] = {"uf": uf, "crit": crit}
        t["concurso"]["lista"] = len(lidos)
        print(f"{uf}: edital com {len(lidos)} serventias identificadas")

    serv = {}
    for uf, t in sorted(trib.items()):
        pdf = os.path.join(OUT, uf, "rgv.pdf")
        t["lidas"] = 0
        t.pop("mantidoDe", None)
        t.pop("leitura", None)
        if t.get("link") and os.path.exists(pdf):
            cns_uf = {c for c, u in lista.items() if u == uf}
            if uf in LEITURA:
                try:
                    achou, t["leitura"] = ler_especial(uf, pdf, cns_uf, registros.get(uf, []), PDFTOTEXT)
                except Exception as e:  # leitura especial falhou: fica só o link (ou a leitura anterior, abaixo)
                    print(f"  {uf}: leitura especial falhou ({e})")
                    achou = {}
            else:
                txt = subprocess.run([PDFTOTEXT, "-q", "-enc", "UTF-8", "-table", pdf, "-"],
                                     capture_output=True).stdout.decode("utf-8", "ignore")
                achou = ler_lista(uf, txt, cns_uf)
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
        t.pop("edital", None), t.pop("editalDesc", None)
        if CONCURSOS.get(uf, {}).get("data"):
            t["edital"], t["editalDesc"] = CONCURSOS[uf]["data"], CONCURSOS[uf]["desc"]
        print(f"{uf}: {t.get('situacao') or '-':24} lista={'sim' if t.get('link') else 'não'}  serventias lidas={t['lidas']}")
    with open(os.path.join(OUT, "rgv.json"), "w", encoding="utf-8") as f:
        json.dump({"tribunais": trib, "serventias": serv, "noEdital": no_edital, "geradoEm": dt.date.today().isoformat()},
                  f, ensure_ascii=False, separators=(",", ":"))
    print(f"{len(serv)} serventias com linha na RGV")


if __name__ == "__main__":
    main()
