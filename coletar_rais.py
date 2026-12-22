"""
Salário de quem trabalha em cartórios, pela RAIS (Ministério do Trabalho): vínculos da atividade
CNAE 2.0 subclasse 6912-5/00 (Cartórios), por município, por UF e no Brasil.

    python coletar_rais.py --ano 2025 --sete-zip C:/caminho/7zr.exe

Baixa um arquivo regional por vez do FTP do PDET (ftp.mtps.gov.br/pdet/microdados/RAIS/<ano>/), descompacta em
fluxo com o 7-Zip, guarda só as linhas de cartórios em data/rais/<ano>_<região>.csv e apaga o arquivo grande antes
do próximo. Depois agrega em data/externos/rais.json. É anual: rode quando sair a RAIS nova (por volta de maio).

A RAIS inclui empregadores com CNPJ e com CEI/CAEPF (o CPF do titular), que é como muitos cartórios registram a
equipe — por isso cobre bem mais vínculos que o Cadastro Central de Empresas (CEMPRE) do IBGE.
"""
import argparse
import csv
import json
import os
import re
import statistics as st
import subprocess
import sys
import time

BASE = os.path.dirname(os.path.abspath(__file__))
PASTA = os.path.join(BASE, "data", "rais")
FTP = "ftp://ftp.mtps.gov.br/pdet/microdados/RAIS/{ano}/RAIS_VINC_PUB_{reg}.7z"
REGIOES = ["NORDESTE", "NORTE", "CENTRO_OESTE", "SUL", "MG_ES_RJ", "SP"]
CNAE = b"6912500"
MIN_VINCULOS = 5  # abaixo disso o valor médio quase revela o salário de uma pessoa: não publica


def baixar(url, destino):
    for tentativa in range(5):
        r = subprocess.run(["curl", "-sS", "-C", "-", "--retry", "5", "-m", "3600", "-o", destino, url])
        if r.returncode == 0:
            return
        print(f"   tentativa {tentativa + 1} falhou (curl {r.returncode}); continuando de onde parou...", flush=True)
        time.sleep(20)
    raise RuntimeError(f"não consegui baixar {url}")


def filtrar(arq7z, saida, sete_zip):
    p = subprocess.Popen([sete_zip, "e", "-so", arq7z], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    n = 0
    with open(saida + ".parcial", "wb") as out:
        cab = p.stdout.readline()
        out.write(cab)
        for ln in p.stdout:
            if CNAE in ln and ln != cab:
                out.write(ln)
                n += 1
    if p.wait() != 0:
        raise RuntimeError("falha ao descompactar")
    os.replace(saida + ".parcial", saida)
    return n


def num(x):
    x = x.strip().strip('"')
    if "," in x:  # "2.345,67"
        x = x.replace(".", "").replace(",", ".")
    try:
        return float(x) if x else None
    except ValueError:
        return None


def resumo(valores):
    v = [x for x in valores if x and x > 0]
    if len(v) < MIN_VINCULOS:
        return {"n": len(v)}
    q = st.quantiles(v, n=4)
    return {"n": len(v), "media": round(st.mean(v), 2), "mediana": round(st.median(v), 2),
            "p25": round(q[0], 2), "p75": round(q[2], 2)}


REGIAO = {"1": "Norte", "2": "Nordeste", "3": "Sudeste", "4": "Sul", "5": "Centro-Oeste"}
# Tipo de vínculo: só contratos CLT (urbano/rural, empregador PJ ou PF — o titular contrata como pessoa física —,
# prazo indeterminado ou determinado). Ficam de fora aprendizes (55), estatutários (30/31/35), diretores (80) etc.
TIPOS_CLT = {"10", "15", "20", "25", "60", "65", "70", "75"}


def agregar(ano):
    por_mun, por_uf, por_reg, brasil = {}, {}, {}, []
    for reg in REGIOES:
        arq = os.path.join(PASTA, f"{ano}_{reg}.csv")
        if not os.path.exists(arq):
            print(f"   falta {arq}", flush=True)
            continue
        with open(arq, encoding="latin-1", newline="") as f:
            primeira = f.readline()
            sep = ";" if primeira.count(";") > primeira.count(",") else ","  # 2025 passou a usar vírgula e aspas
            cab = next(csv.reader([primeira], delimiter=sep))
            achar = lambda teste: next(k for k, c in enumerate(cab) if teste(c))
            ic = achar(lambda c: c.startswith("CNAE 2.0 Subclasse"))
            im = achar(lambda c: c.startswith("Munic") and "Trab" not in c)
            ia = achar(lambda c: "nculo Ativo 31/12" in c)
            iv = achar(lambda c: re.match(r"Vl Rem(un)? M.dia Nom", c) is not None)
            it = achar(lambda c: c.startswith("Tipo V"))
            for c in csv.reader(f, delimiter=sep):
                if (len(c) <= max(ic, im, ia, iv, it) or c[ic].strip() != "6912500" or c[ia].strip() != "1"
                        or c[it].strip() not in TIPOS_CLT):
                    continue
                v = num(c[iv])
                mun = c[im].strip()[:6]
                por_mun.setdefault(mun, []).append(v)
                por_uf.setdefault(mun[:2], []).append(v)
                por_reg.setdefault(REGIAO.get(mun[:1], "?"), []).append(v)
                brasil.append(v)
    out = {"ano": ano, "fonte": f"RAIS {ano} (Ministério do Trabalho e Emprego): vínculos CLT ativos em 31/12 na atividade "
                                "CNAE 6912-5/00 Cartórios (sem aprendizes e estatutários); remuneração média mensal nominal, sem 13º",
           "brasil": resumo(brasil), "regiao": {k: resumo(v) for k, v in sorted(por_reg.items())},
           "uf": {k: resumo(v) for k, v in sorted(por_uf.items())},
           "mun": {k: resumo(v) for k, v in sorted(por_mun.items())}}
    with open(os.path.join(BASE, "data", "externos", "rais.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print(f"RAIS {ano}: {out['brasil']} no Brasil; {len(out['mun'])} municípios", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ano", type=int, default=2025)
    ap.add_argument("--sete-zip", default="7z", help="caminho do 7z.exe ou 7zr.exe")
    ap.add_argument("--so-agregar", action="store_true")
    a = ap.parse_args()
    os.makedirs(PASTA, exist_ok=True)
    if not a.so_agregar:
        for reg in REGIOES:
            saida = os.path.join(PASTA, f"{a.ano}_{reg}.csv")
            if os.path.exists(saida):
                print(f"{reg}: já filtrado", flush=True)
                continue
            arq = os.path.join(PASTA, f"{a.ano}_{reg}.7z")
            t0 = time.time()
            print(f"{reg}: baixando...", flush=True)
            baixar(FTP.format(ano=a.ano, reg=reg), arq)
            print(f"{reg}: {os.path.getsize(arq) / 1e6:.0f} MB em {(time.time() - t0) / 60:.1f} min; filtrando cartórios...", flush=True)
            n = filtrar(arq, saida, a.sete_zip)
            os.remove(arq)
            print(f"{reg}: {n} linhas de cartórios ({(time.time() - t0) / 60:.1f} min no total)", flush=True)
    agregar(a.ano)


if __name__ == "__main__":
    sys.exit(main())
