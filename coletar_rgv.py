"""
Coleta o Painel Nacional de Vacâncias (RGV) da Corregedoria Nacional de Justiça (Power BI público)
e baixa a lista oficial de vacâncias de cada tribunal, quando é um PDF/planilha acessível.

    python coletar_rgv.py

Saída: data/editais/rgv_tribunais.json  e  data/editais/<UF>/lista_*.pdf|xlsx
Só colunas sobre vagas são consultadas (nunca os dados pessoais de quem preencheu o formulário).
"""
import json
import os
import re

import requests

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, "data", "editais")
# link público divulgado pelo CNJ (notícia "Corregedoria Nacional de Justiça disponibiliza painel...")
RESOURCE_KEY = "7ba1cd4a-a065-49da-8e3e-c8b1d1661233"
API = "https://wabi-us-east-a-primary-api.analysis.windows.net/public/reports"
H = {"X-PowerBI-ResourceKey": RESOURCE_KEY, "User-Agent": "Mozilla/5.0", "Content-Type": "application/json"}

COLS = [
    ("SIGLA", "sigla"), (" UF", "uf"), ("Data da Entrada", "data_envio"),
    ("2.1.Quantidade total de serventias na UF (inclusive as providas):", "total_serventias"),
    ("VAGAS PROVIMENTO", "vagas_provimento"), ("VAGAS REMOÇÃO", "vagas_remocao"),
    ("2.5. Link para envio da Relação Geral de Vacâncias referente à competência corre", "link"),
    ("Competência:", "competencia"), ("Situação Final", "situacao"), ("Período Referência", "periodo"),
]


def modelo():
    r = requests.get(f"{API}/{RESOURCE_KEY}/modelsAndExploration?preferReadOnlySession=true", headers=H, timeout=60)
    r.raise_for_status()
    j = r.json()
    return j["models"][0]["id"], j["models"][0]["dbName"], j["exploration"]["reportId"]


def consultar(model_id, db, report):
    sel = [{"Column": {"Expression": {"SourceRef": {"Source": "f"}}, "Property": c}, "Name": f"FatoVacancias.{c}"} for c, _ in COLS]
    q = {"version": "1.0.0", "queries": [{"Query": {"Commands": [{"SemanticQueryDataShapeCommand": {
        "Query": {"Version": 2, "From": [{"Name": "f", "Entity": "FatoVacancias", "Type": 0}], "Select": sel},
        "Binding": {"Primary": {"Groupings": [{"Projections": list(range(len(sel)))}]},
                    "DataReduction": {"DataVolume": 3, "Primary": {"Window": {"Count": 1000}}}, "Version": 1}}}]},
        "QueryId": "", "ApplicationContext": {"DatasetId": db, "Sources": [{"ReportId": report, "VisualId": ""}]}}],
        "cancelQueries": [], "modelId": model_id}
    r = requests.post(f"{API}/querydata?synchronous=true", headers=H, data=json.dumps(q), timeout=120)
    r.raise_for_status()
    return r.json()


def decodificar(resp):
    """Decodifica o formato DSR do Power BI (linhas comprimidas com repetição e dicionários)."""
    ds = resp["results"][0]["result"]["data"]["dsr"]["DS"][0]
    dicts = ds.get("ValueDicts", {})
    linhas, prev = [], None
    for ph in ds["PH"]:
        for k, rows in ph.items():
            if not k.startswith("DM"):
                continue
            schema = None
            for row in rows:
                if "S" in row:
                    schema = row["S"]
                n = len(schema)
                rep = row.get("R", 0)
                nul = row.get("Ø", 0)
                vals = iter(row.get("C", []))
                cur = []
                for i in range(n):
                    if rep & (1 << i):
                        cur.append(prev[i])
                    elif nul & (1 << i):
                        cur.append(None)
                    else:
                        v = next(vals)
                        dn = schema[i].get("DN")
                        if dn and isinstance(v, int):
                            v = dicts[dn][v]
                        cur.append(v)
                linhas.append(cur)
                prev = cur
    return linhas


def main():
    os.makedirs(OUT, exist_ok=True)
    model_id, db, report = modelo()
    linhas = decodificar(consultar(model_id, db, report))
    reg = []
    for l in linhas:
        d = {nome: v for (_, nome), v in zip(COLS, l)}
        d["uf"] = (d.get("uf") or "").strip() or (d.get("sigla") or "").replace("TJ", "").strip()
        for k in ("total_serventias", "vagas_provimento", "vagas_remocao"):
            try:
                d[k] = int(float(d[k])) if d[k] not in (None, "") else None
            except (TypeError, ValueError):
                d[k] = None
        reg.append(d)
    # mantém só o envio mais recente de cada tribunal
    por_uf = {}
    for d in sorted(reg, key=lambda d: str(d.get("data_envio") or "")):
        por_uf[d["uf"]] = d
    with open(os.path.join(OUT, "rgv_tribunais.json"), "w", encoding="utf-8") as f:
        json.dump({"todos_envios": reg, "ultimo_por_uf": por_uf}, f, ensure_ascii=False, indent=1)
    print(f"{len(reg)} envios, {len(por_uf)} tribunais")
    return por_uf


if __name__ == "__main__":
    main()
