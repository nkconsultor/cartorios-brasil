"""
Coleta TODAS as serventias extrajudiciais do Brasil no Justiça Aberta (CNJ),
com arrecadação, pessoal, decisões (vacância), histórico de responsáveis e localização.

    python coletar_nacional.py                 # tudo (retoma de onde parou)
    python coletar_nacional.py --ufs BA,SE     # só algumas UFs
    python coletar_nacional.py --refresh       # rebaixa tudo (novo semestre)
    python coletar_nacional.py --refresh-arrec # rebaixa só arrecadação/pessoal (mais rápido)

Cache: data/lista/<UF>.json  e  data/full/<CNS>.json
Depois rode:  python montar_nacional.py
"""
import argparse
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from coletar import API, DATA, ERROS, TODAS_UFS, req

# ids de /v1/api/atribuicoes/tipos
ATRIBUICOES = [1, 2, 3, 4, 6, 7, 8, 10, 11]


def _paginar(uf, atrib, cidade_id=0):
    itens, page = [], 1
    while True:
        j = req("POST", f"{API}/serventias",
                params={"page": page, "perPage": 100, "assignments": f"[{atrib}]"},
                json={"cidade_id": cidade_id, "uf": uf, "cns": None})
        itens += j["data"]
        if page >= j["meta"]["last_page"]:
            return itens, j["meta"]["total"]
        page += 1


def listar_uf(uf, refresh=False):
    """Todas as serventias da UF: uma busca por atribuição, unindo pelo CNS.
    Se a paginação perder registros (API sem ordenação estável), refaz cidade a cidade."""
    path = os.path.join(DATA, "lista", f"{uf}.json")
    if os.path.exists(path) and not refresh:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    unicos, cidades = {}, None
    for a in ATRIBUICOES:
        itens, total = _paginar(uf, a)
        parcial = {s["cns"]: s for s in itens}
        if len(parcial) < total:
            if cidades is None:
                cidades = req("GET", f"{API}/cidades/listar/{uf}") or []
            with ThreadPoolExecutor(6) as ex:
                for res, _ in ex.map(lambda c: _paginar(uf, a, c["id"]), cidades):
                    for s in res:
                        parcial[s["cns"]] = s
        unicos.update(parcial)
    itens = list(unicos.values())
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(itens, f, ensure_ascii=False)
    print(f"  {uf}: {len(itens)} serventias", flush=True)
    return itens


def _todas_paginas(url):
    out, page = [], 1
    while True:
        j = req("GET", url, params={"page": page, "perPage": 100})
        if not j or "data" not in j:
            return out
        out += j["data"]
        if page >= j["meta"]["last_page"]:
            return out
        page += 1


def _seguro(fn, padrao):
    try:
        return fn()
    except RuntimeError:
        return padrao


def detalhar(cns, refresh=False, so_arrec=False):
    path = os.path.join(DATA, "full", f"{cns}.json")
    atual = None
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            atual = json.load(f)
        if not refresh and not so_arrec:
            return
    base = f"{API}/serventias/{cns}"
    det = atual if (so_arrec and atual) else {}
    det["arrecadacoes"] = _seguro(lambda: _todas_paginas(f"{base}/arrecadacoes"), [])
    det["complementares"] = _seguro(lambda: req("GET", f"{base}/dados-complementares") or {}, {})
    if not (so_arrec and atual):
        det["decisoes"] = _seguro(lambda: _todas_paginas(f"{base}/decisoes"), [])
        det["responsaveis"] = _seguro(lambda: _todas_paginas(f"{base}/responsaveis-historico"), [])
        det["localizacao"] = _seguro(lambda: req("GET", f"{base}/localizacao") or {}, {})
        det["dados"] = _seguro(lambda: req("GET", base) or {}, {})
    det["coletado_em"] = time.strftime("%Y-%m-%d")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(det, f, ensure_ascii=False)
    os.replace(tmp, path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ufs", help="UFs separadas por vírgula (padrão: todas)")
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--refresh-arrec", action="store_true")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--ate-min", type=float, default=0,
                    help="parar de começar serventias novas depois de N minutos (o resto fica para a próxima execução, "
                         "que continua de onde parou porque o que já foi baixado fica em data/full)")
    ap.add_argument("--exigir", type=float, default=0,
                    help="falhar se a fração de serventias detalhadas ficar abaixo deste valor (ex.: 0.98)")
    a = ap.parse_args()
    ufs = [u.strip().upper() for u in a.ufs.split(",")] if a.ufs else TODAS_UFS
    inicio = time.time()

    print("1) Listando serventias (todas as atribuições)...", flush=True)
    todos = []
    for uf in ufs:
        todos += listar_uf(uf, a.refresh or a.refresh_arrec)
    print(f"   {len(todos)} serventias", flush=True)

    print("2) Detalhando cada serventia...", flush=True)
    t0, feitos, pulados = time.time(), 0, 0

    def tarefa(cns):
        # com limite de tempo, as serventias que ainda não começaram ficam para a próxima execução
        if a.ate_min and time.time() - inicio > a.ate_min * 60:
            return False
        detalhar(cns, a.refresh, a.refresh_arrec)
        return True

    with ThreadPoolExecutor(a.workers) as ex:
        futs = [ex.submit(tarefa, s["cns"]) for s in todos]
        for fu in as_completed(futs):
            if not fu.result():
                pulados += 1
            feitos += 1
            if feitos % 200 == 0 or feitos == len(todos):
                el = time.time() - t0
                erros = ", ".join(f"{k}: {v}" for k, v in ERROS.items()) or "nenhum"
                print(f"   {feitos}/{len(todos)}  ({el/60:.0f} min)  falhas/retentativas: {erros}", flush=True)
    if pulados:
        print(f"Limite de {a.ate_min:g} min atingido: {pulados} serventias ficaram para a próxima execução.", flush=True)
    faltam = sum(1 for s in todos if not os.path.exists(os.path.join(DATA, "full", f"{s['cns']}.json")))
    print(f"Detalhadas: {len(todos) - faltam} de {len(todos)}", flush=True)
    if a.exigir and len(todos) and (len(todos) - faltam) / len(todos) < a.exigir:
        print(f"::error::Coleta incompleta: faltam {faltam} serventias. Nada será publicado.", flush=True)
        return 1
    print("Pronto. Agora rode: python montar_nacional.py", flush=True)


if __name__ == "__main__":
    sys.exit(main())
