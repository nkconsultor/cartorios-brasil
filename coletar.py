"""
Coletor de serventias extrajudiciais do Justiça Aberta (CNJ).

Usa a API pública consumida pelo site https://justicaaberta.cnj.jus.br/
(tela "Produtividade e Localização de Serventias Extrajudiciais").

Uso:
    python coletar.py --ufs BA              # só Bahia
    python coletar.py --regiao nordeste     # 9 estados do Nordeste
    python coletar.py --brasil              # todas as UFs
    python coletar.py --brasil --refresh    # ignora cache e baixa de novo

Saída: pasta data/ com o cache bruto (JSON) de cada UF e de cada cartório.
Depois rode  python ranking.py  para gerar a planilha.
"""
import argparse
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests

API = "https://justicaabertaapi.cnj.jus.br/v1/api"
HEADERS = {"User-Agent": "Mozilla/5.0 (coletor-justica-aberta)",
           "Content-Type": "application/json", "Accept": "application/json"}
DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")

REGIOES = {
    "norte": ["AC", "AM", "AP", "PA", "RO", "RR", "TO"],
    "nordeste": ["AL", "BA", "CE", "MA", "PB", "PE", "PI", "RN", "SE"],
    "centro-oeste": ["DF", "GO", "MS", "MT"],
    "sudeste": ["ES", "MG", "RJ", "SP"],
    "sul": ["PR", "RS", "SC"],
}
TODAS_UFS = sorted(u for us in REGIOES.values() for u in us)

session = requests.Session()
session.headers.update(HEADERS)


ERROS = {}  # contador de falhas por motivo, mostrado no progresso


def req(method, url, **kw):
    """Requisição com retentativas (a API às vezes oscila)."""
    for tent in range(6):
        motivo = None
        try:
            r = session.request(method, url, timeout=30, **kw)
            if r.status_code == 200:
                if not r.content.strip():
                    return None  # alguns endpoints respondem 200 vazio quando não há dado
                return r.json()
            if r.status_code == 404:
                return None
            motivo = f"HTTP {r.status_code}"
        except (requests.RequestException, ValueError) as e:
            motivo = type(e).__name__
        ERROS[motivo] = ERROS.get(motivo, 0) + 1
        time.sleep(2 * (tent + 1))
    raise RuntimeError(f"Falha após retentativas: {method} {url}")


ID_PROTESTO = 3  # id da atribuição "Protesto de Títulos" em /v1/api/atribuicoes/tipos


def _paginar(uf, cidade_id=0):
    """Busca paginada de serventias com atribuição de Protesto. Retorna (itens, total)."""
    itens, page = [], 1
    while True:
        j = req("POST", f"{API}/serventias",
                params={"page": page, "perPage": 100, "assignments": f"[{ID_PROTESTO}]"},
                json={"cidade_id": cidade_id, "uf": uf, "cns": None})
        itens += j["data"]
        if page >= j["meta"]["last_page"]:
            return itens, j["meta"]["total"]
        page += 1


def listar_uf(uf, refresh=False):
    """Lista as serventias da UF que têm Protesto entre as atribuições.

    A paginação da API não tem ordenação estável em consultas grandes (repete
    linhas e pula outras). Por isso: se a busca paginada não trouxer
    'total' CNS distintos, refaz cidade a cidade (cada cidade cabe numa página).
    """
    path = os.path.join(DATA, "uf_protesto", f"{uf}.json")
    if os.path.exists(path) and not refresh:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    itens, total = _paginar(uf)
    unicos = {s["cns"]: s for s in itens}
    modo = "paginado"
    if len(unicos) < total:
        modo = "por cidade"
        cidades = req("GET", f"{API}/cidades/listar/{uf}") or []
        with ThreadPoolExecutor(6) as ex:
            for res, _ in ex.map(lambda c: _paginar(uf, c["id"]), cidades):
                for s in res:
                    unicos[s["cns"]] = s
    itens = list(unicos.values())
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(itens, f, ensure_ascii=False)
    print(f"  {uf}: {len(itens)} serventias com Protesto (API informa {total}; {modo})")
    return itens


def atribuicoes(serv):
    return {a.strip() for a in (serv.get("natureza") or "").split("|") if a.strip()}


def eh_protesto_exclusivo(serv):
    return atribuicoes(serv) == {"Protesto de Títulos"}


def detalhar(cns, refresh=False):
    """Baixa arrecadação semestral completa + quadro de pessoal de um cartório."""
    path = os.path.join(DATA, "cns", f"{cns}.json")
    if os.path.exists(path) and not refresh:
        return
    arrec, page = [], 1
    while True:
        j = req("GET", f"{API}/serventias/{cns}/arrecadacoes",
                params={"page": page, "perPage": 100})
        if not j:
            break
        arrec += j["data"]
        if page >= j["meta"]["last_page"]:
            break
        page += 1
    try:
        comp = req("GET", f"{API}/serventias/{cns}/dados-complementares") or {}
    except RuntimeError:
        comp = {}  # alguns cartórios não têm dados complementares (API responde erro)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"arrecadacoes": arrec, "complementares": comp}, f, ensure_ascii=False)


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--ufs", help="UFs separadas por vírgula, ex: BA,SE")
    g.add_argument("--regiao", choices=REGIOES.keys())
    g.add_argument("--brasil", action="store_true")
    ap.add_argument("--refresh", action="store_true", help="ignora o cache")
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()

    ufs = (TODAS_UFS if a.brasil else REGIOES[a.regiao] if a.regiao
           else [u.strip().upper() for u in a.ufs.split(",")])

    print("1) Listando serventias por UF...")
    protestos = []
    for uf in ufs:
        protestos += [s for s in listar_uf(uf, a.refresh) if eh_protesto_exclusivo(s)]
    print(f"   {len(protestos)} serventias exclusivamente de Protesto em {','.join(ufs)}")

    print("2) Baixando arrecadação e pessoal de cada cartório de protesto...")
    feitos = 0
    with ThreadPoolExecutor(a.workers) as ex:
        futs = {ex.submit(detalhar, s["cns"], a.refresh): s for s in protestos}
        for fu in as_completed(futs):
            fu.result()
            feitos += 1
            if feitos % 25 == 0 or feitos == len(protestos):
                print(f"   {feitos}/{len(protestos)}")
                sys.stdout.flush()
    print("Pronto. Agora rode: python ranking.py")


if __name__ == "__main__":
    main()
