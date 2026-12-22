"""
Leitores para as listas de vacância (RGV) que o leitor padrão do rgv.py não entende:

- o CNS vem quebrado em pedaços ("10.328-" numa linha e "3" na outra): RS, PI, RR (tabelas do PDF),
  AP (texto corrido) e RO (texto corrido, separado pelo início de cada linha da tabela);
- a lista não traz o CNS: ES, casado pelo município e pelo nome da serventia;
- o PDF não tem texto (páginas desenhadas): DF, lido por OCR (tesseract no Linux, OCR do Windows aqui).

Cada leitor devolve {cns: {"sit", "crit", "data", "linhas", "txt", "via"}} no mesmo formato do rgv.py.
"""
import datetime as dt
import os
import re
import shutil
import subprocess
import unicodedata

BASE = os.path.dirname(os.path.abspath(__file__))

# UF: (modo, posição da data de vacância entre as datas da linha, situação quando a lista só tem vagas)
LEITURA = {
    "RS": ("tabela", 0, "Vaga"),
    "PI": ("tabela", 0, None),
    "RR": ("tabela", 0, "Vaga"),
    "AP": ("bruto", 1, None),
    "RO": ("linha", 1, None),
    "DF": ("ocr", 1, None),
    "ES": ("nome", 0, None),
}
# RO: cada linha da tabela começa com "nº  data de criação  Lei/Decreto/Resolução"
INICIO_LINHA = {"RO": re.compile(r"(?:^|\s)\d{1,3}\s+\d{1,2}/\d{1,2}/\d{4}\s+(?=Lei|Decreto|Resolu|Provimento|Ato)")}

CNS_SOLTO = re.compile(r"(?<![\d/])(\d\s*\d)\s*\.?\s*(\d\s*\d\s*\d)\s*-?\s*-?\s*(\d)(?![\d/])")
DATA_SOLTA = re.compile(r"(?<![\d/.])(\d{1,2})\s?[/.]\s?(\d{1,2})\s?[/.]\s?(\d\s?\d\s?\d\s?\d)(?![\d/])")
PROV_SOLTO = re.compile(r"\bP\s?R\s?O\s?V\s?I\s?M\s?E\s?N\s?T\s?O\b(?!\s*(N[º°o.]|CNJ|CONJUNTO|\d))", re.I)
REM_SOLTO = re.compile(r"\bR\s?E\s?M\s?O\s?[ÇC]\s?[ÃA]\s?O\b(?!\s*IRREGULAR)", re.I)
SIT_SOLTA = [("Sub judice", re.compile(r"\bS\s?U\s?B\s?-?\s?J\s?[UÚ]\s?D\s?I\s?C\s?E\b", re.I)),
             ("Vaga", re.compile(r"\bV\s?A\s?G\s?[AO]S?\b", re.I)),
             ("Provida", re.compile(r"\bP\s?R\s?O\s?V\s?I\s?D\s?[AO]S?\b", re.I)),
             ("Extinta", re.compile(r"\bE\s?X\s?T\s?I\s?N\s?T\s?[AO]\b", re.I)),
             ("Anexada/acumulada", re.compile(r"\b(A\s?N\s?E\s?X\s?A\s?D|A\s?C\s?U\s?M\s?U\s?L\s?A\s?D)\s?[AO]\b", re.I)),
             ("Desativada", re.compile(r"\bD\s?E\s?S\s?A\s?T\s?I\s?V\s?A\s?D\s?[AO]\b", re.I)),
             ("Oficializada", re.compile(r"\bO\s?F\s?I\s?C\s?I\s?A\s?L\s?I\s?Z\s?A\s?D\s?[AO]\b", re.I))]


def sem_acento(s):
    return "".join(c for c in unicodedata.normalize("NFD", s or "") if unicodedata.category(c) != "Mn").lower()


def datas(txt):
    res = []
    for d, m, a in DATA_SOLTA.findall(txt):
        try:
            x = dt.date(int(a.replace(" ", "")), int(m), int(d))
        except ValueError:
            continue
        if 1800 < x.year <= dt.date.today().year:
            res.append(x)
    return res


def criterio(txt):
    p, r = bool(PROV_SOLTO.search(txt)), bool(REM_SOLTO.search(txt))
    return "Provimento" if p and not r else "Remoção" if r and not p else None


def situacao(txt):
    """A primeira situação que aparece no texto (na ordem em que aparece)."""
    achados = [(m.start(), nome) for nome, rx in SIT_SOLTA for m in [rx.search(txt)] if m]
    return min(achados)[1] if achados else None


def registro(trecho_antes, trecho_depois, pos_data, padrao_sit, via):
    ds = datas(trecho_antes + " " + trecho_depois)
    data = ds[pos_data] if len(ds) > pos_data else None
    sit = situacao(trecho_depois) or padrao_sit
    crit = criterio(trecho_depois) or criterio(trecho_antes)
    return {"sit": sit, "crit": crit, "data": data.isoformat() if data else None, "linhas": 1,
            "txt": " · ".join(x for x in (sit, crit and crit.lower()) if x) or None, "via": via}


CNS_CURTO = re.compile(r"(?<![\d./-])\d{4,5}(?![\d./-])")  # BA escreve o CNS sem os zeros à esquerda ("10900")


def cns_no_texto(txt, conhecidos, curto=False):
    for m in CNS_SOLTO.finditer(txt):
        c = re.sub(r"\D", "", m.group(0))
        if c in conhecidos:
            return c, m
    if curto:
        for m in CNS_CURTO.finditer(txt):
            c = m.group(0).zfill(6)
            if c in conhecidos:
                return c, m
    return None, None


def guardar(res, cns, reg):
    """Mais de uma linha para a mesma serventia: fica a de data mais recente."""
    atual = res.get(cns)
    if atual:
        reg["linhas"] = atual["linhas"] + 1
        if (reg["data"] or "") < (atual["data"] or ""):
            atual["linhas"] = reg["linhas"]
            return
    res[cns] = reg


# ---------------------------------------------------------------- leitores
def ler_tabela(pdf, conhecidos, pos_data, padrao_sit, curto=False):
    import pdfplumber
    res, cab = {}, None
    with pdfplumber.open(pdf) as doc:
        for pg in doc.pages:
            for t in pg.extract_tables():
                for row in t:
                    cel = [(c or "").replace("\x00", "ti").replace("\n", " ") for c in row]
                    norm = [re.sub(r"\W", "", sem_acento(c)) for c in cel]
                    if any("cns" in n for n in norm) and any(("crit" in n or "situa" in n or "vacan" in n) for n in norm):
                        cab = {"crit": next((i for i, n in enumerate(norm) if "crit" in n or "formadeingresso" in n
                                             or n in ("ingresso", "modalidadedeingresso")), None),
                               "sit": next((i for i, n in enumerate(norm) if "situa" in n), None), "n": len(norm)}
                        continue
                    txt = " ".join(cel)
                    cns, m = cns_no_texto(txt, conhecidos, curto)
                    if not cns:
                        continue
                    reg = registro(txt[:m.start()], txt[m.end():], pos_data, padrao_sit, "tabela")
                    if cab and cab["n"] == len(cel):  # colunas conhecidas: critério e situação vêm da própria coluna
                        if cab["crit"] is not None:
                            letra = {"P": "Provimento", "R": "Remoção"}.get(cel[cab["crit"]].strip().upper())
                            reg["crit"] = criterio(cel[cab["crit"]]) or letra or reg["crit"]
                        if cab["sit"] is not None:
                            reg["sit"] = situacao(cel[cab["sit"]]) or reg["sit"]
                        reg["txt"] = " · ".join(x for x in (reg["sit"], reg["crit"] and reg["crit"].lower()) if x) or None
                    guardar(res, cns, reg)
    return res


def ler_bruto(txt, conhecidos, pos_data, padrao_sit, via="texto"):
    """Texto corrido: cada serventia vai do seu CNS até o CNS seguinte."""
    txt = re.sub(r"\s+", " ", txt)
    achados = []
    for m in CNS_SOLTO.finditer(txt):
        c = re.sub(r"\D", "", m.group(0))
        if c in conhecidos:
            achados.append((m, c))
    res = {}
    for i, (m, c) in enumerate(achados):
        fim = achados[i + 1][0].start() if i + 1 < len(achados) else min(len(txt), m.end() + 600)
        guardar(res, c, registro("", txt[m.end():fim], pos_data, padrao_sit, via))
    return res


def ler_por_linha(txt, conhecidos, pos_data, padrao_sit, inicio):
    txt = re.sub(r"\s+", " ", txt)
    cortes = [m.start() for m in inicio.finditer(txt)] + [len(txt)]
    res = {}
    for a, b in zip(cortes, cortes[1:]):
        linha = txt[a:b]
        cns, m = cns_no_texto(linha, conhecidos)
        if cns:
            guardar(res, cns, registro(linha[:m.start()], linha[m.end():], pos_data, padrao_sit, "texto"))
    return res


# ES: sem CNS — casa pelo município (comarca) e pelo nome da unidade ("RCPN / TN Itaúnas", "1º Ofício RGI / RTD")
SIGLAS = {"rcpn": "Registro Civil das Pessoas Naturais", "tn": "Notas", "rgi": "Registro de Imóveis",
          "ri": "Registro de Imóveis", "rtd": "Registro de Títulos e Documentos",
          "rcpj": "Registro Civil das Pessoas Jurídicas", "tp": "Protesto de Títulos"}
GENERICAS = set("rcpn tn rgi ri rtd rcpj tp oficio oticio cartorio registro civil notas tabelionato de do da dos das e "
                "distrito comarca sede pessoas naturais juridicas imoveis titulos documentos protesto anexos geral "
                "o a os as servico servicos notarial registral unico unica es".split())
ORDINAL = re.compile(r"(\d{1,2})\s*[º°ª]")


def tokens(s):
    return [t for t in re.findall(r"[a-z0-9]+", sem_acento(s)) if t not in GENERICAS and not t.isdigit()]


def ler_por_nome(pdf, lista_uf):
    import pdfplumber
    cands = []
    for s in lista_uf:
        nome = s.get("denominacao_fantasia") or ""
        cands.append({"cns": s["cns"], "cid": sem_acento(s.get("cidade") or ""), "nome": sem_acento(nome),
                      "tok": set(tokens(nome)), "ord": {int(x) for x in ORDINAL.findall(nome)},
                      "atr": {a.strip() for a in (s.get("natureza") or "").split("|") if a.strip()}})
    res, sem_par = {}, 0
    with pdfplumber.open(pdf) as doc:
        for pg in doc.pages:
            for t in pg.extract_tables():
                for row in t:
                    cel = [(c or "").replace("\x00", "ti").replace("\n", " ").strip() for c in row]
                    if len(cel) < 6 or not cel[0].strip().isdigit():
                        continue
                    comarca, unidade, vac, forma, sit_txt = cel[1], cel[2], cel[3], cel[4], cel[5]
                    siglas = {SIGLAS[x] for x in re.findall(r"[a-z]+", sem_acento(unidade)) if x in SIGLAS}
                    tok = set(tokens(unidade))
                    ords = {int(x) for x in ORDINAL.findall(unidade)}
                    sede = "sede" in sem_acento(unidade)
                    cid = sem_acento(comarca)
                    notas = []
                    for c in cands:
                        sc = 0.0
                        if c["cid"] == cid:
                            sc += 2
                        elif not tok:
                            continue
                        comuns = tok & c["tok"]
                        sc += 3 * len(comuns) + (2 if tok and comuns == tok else 0) - (2 if tok and not comuns else 0)
                        if ords:
                            sc += 3 if ords & c["ord"] else -3 if c["ord"] else 0
                        if sede and c["cid"] == cid and ("sede" in c["nome"] or "distrito" not in c["nome"]):
                            sc += 2
                        if siglas and c["atr"]:
                            sc += 4 * len(siglas & c["atr"]) / len(siglas | c["atr"])
                        notas.append((sc, c["cns"]))
                    notas.sort(reverse=True)
                    if not notas or notas[0][0] < 5 or (len(notas) > 1 and notas[0][0] - notas[1][0] < 2):
                        sem_par += 1
                        continue
                    reg = registro(vac, f"{sit_txt} {forma}", 0, None, "nome")
                    reg["crit"] = criterio(forma) or reg["crit"]
                    reg["sit"] = situacao(sit_txt) or reg["sit"]
                    causa = re.search(r"\(([^)]+)\)", vac)
                    reg["txt"] = (sit_txt + (f" ({causa.group(1)})" if causa else "")).strip() or None
                    reg["nomeLista"] = f"{unidade} — {comarca}"
                    guardar(res, notas[0][1], reg)
    return res, sem_par


# DF: páginas sem texto -> OCR com a posição de cada palavra; cada linha da tabela vai do CNS até o CNS seguinte
def ocr_palavras(pdf, pasta):
    """[(página, x, y, largura, altura, texto)] — tesseract no Linux, OCR do Windows aqui."""
    try:
        import pypdfium2 as pdfium
    except ImportError:
        return []
    os.makedirs(pasta, exist_ok=True)
    doc = pdfium.PdfDocument(pdf)
    pngs = []
    for i in range(len(doc)):
        p = os.path.join(pasta, f"p{i + 1:02d}.png")
        doc[i].render(scale=300 / 72).to_pil().convert("L").save(p)
        pngs.append(p)
    linhas = []
    if shutil.which("tesseract"):
        for n, p in enumerate(pngs, 1):
            tsv = subprocess.run(["tesseract", p, "-", "-l", "por", "--psm", "6", "tsv"],
                                 capture_output=True).stdout.decode("utf-8", "ignore").splitlines()
            for ln in tsv[1:]:
                c = ln.split("\t")
                if len(c) == 12 and c[0] == "5" and c[11].strip():
                    linhas.append(f"{n}\t{c[6]}\t{c[7]}\t{c[8]}\t{c[9]}\t{c[11]}")
    elif os.name == "nt":
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                            os.path.join(BASE, "ocr_windows.ps1"), *pngs], capture_output=True)
        linhas = r.stdout.decode("utf-8", "ignore").splitlines()
    res = []
    for ln in linhas:
        c = ln.rstrip("\r").split("\t")
        if len(c) == 6:
            try:
                res.append((int(c[0]), float(c[1]), float(c[2]), float(c[3]), float(c[4]), c[5]))
            except ValueError:
                pass
    return res


def ler_ocr(palavras, conhecidos, pos_data, padrao_sit):
    res = {}
    for pag in sorted({p[0] for p in palavras}):
        ws = sorted((p for p in palavras if p[0] == pag), key=lambda p: (p[2], p[1]))
        altura = sorted(p[4] for p in ws)[len(ws) // 2] if ws else 30
        inicios = []
        for i, (_, x, y, w, h, t) in enumerate(ws):
            # CNS numa palavra só ("02.119-6") ou em duas, uma embaixo da outra ("02.119-" / "6")
            cand = t
            if re.fullmatch(r"\d{2}[.,]\d{3}-?", t):
                abaixo = [q for q in ws if 0 < q[2] - y < 2.5 * altura and abs(q[1] - x) < 3 * altura
                          and re.fullmatch(r"-?\d", q[5])]
                if abaixo:
                    cand = t + abaixo[0][5]
            c = re.sub(r"\D", "", cand)
            if len(c) == 6 and c in conhecidos and not any(abs(y - y0) < altura for y0, _ in inicios):
                inicios.append((y, c))
        inicios.sort()
        for k, (y, c) in enumerate(inicios):
            fim = inicios[k + 1][0] - altura / 2 if k + 1 < len(inicios) else float("inf")
            faixa = sorted((p for p in ws if y - altura / 2 <= p[2] < fim), key=lambda p: (round(p[1] / (4 * altura)), p[2]))
            txt = " ".join(p[5] for p in faixa)
            guardar(res, c, registro("", txt, pos_data, padrao_sit, "ocr"))
    return res


# Editais de concurso: a lista de serventias oferecidas (Anexo), com o critério de cada uma
SECAO = re.compile(r"CRIT[ÉE]RIO DE INGRESSO\s*:?\s*(PROVIMENTO|REMO[ÇC][ÃA]O)|\bPOR\s+(PROVIMENTO|REMO[ÇC][ÃA]O)\b", re.I)


def ler_edital(pdf, conhecidos, pdftotext):
    """{cns: "Provimento" | "Remoção" | None} para as serventias listadas no edital."""
    out = {c: r["crit"] for c, r in ler_tabela(pdf, conhecidos, 0, None, curto=True).items()}
    txt = subprocess.run([pdftotext, "-q", "-enc", "UTF-8", "-layout", pdf, "-"],
                         capture_output=True).stdout.decode("utf-8", "ignore")
    linhas, secao = txt.splitlines(), None
    for i, ln in enumerate(linhas):
        m = SECAO.search(ln)
        if m and len(ln.strip()) < 90:
            secao = "Provimento" if "PROV" in m.group(0).upper() else "Remoção"
        c, _ = cns_no_texto(ln, conhecidos, curto=True)
        if not c or out.get(c):
            continue
        perto = [linhas[j] for d in (0, 1, -1, 2, -2, 3, -3) for j in [i + d] if 0 <= j < len(linhas)]
        letra = next((x.group(1) for x in (re.search(r"\s([PR])\s*$", l2) for l2 in perto) if x), None)
        out[c] = criterio(ln) or {"P": "Provimento", "R": "Remoção"}.get(letra) or secao
    return out


def ler_especial(uf, pdf, conhecidos, lista_uf, pdftotext):
    """Devolve ({cns: registro}, nota) para as UFs de LEITURA."""
    modo, pos_data, padrao = LEITURA[uf]

    def texto():
        return subprocess.run([pdftotext, "-q", "-enc", "UTF-8", "-raw", pdf, "-"],
                              capture_output=True).stdout.decode("utf-8", "ignore")
    if modo == "tabela":
        return ler_tabela(pdf, conhecidos, pos_data, padrao), "CNS lido nas tabelas do PDF"
    if modo == "bruto":
        return ler_bruto(texto(), conhecidos, pos_data, padrao), "CNS lido no texto do PDF"
    if modo == "linha":
        return ler_por_linha(texto(), conhecidos, pos_data, padrao, INICIO_LINHA[uf]), "CNS lido no texto do PDF"
    if modo == "ocr":
        palavras = ocr_palavras(pdf, os.path.join(os.path.dirname(pdf), "ocr"))
        with open(os.path.join(os.path.dirname(pdf), "rgv_ocr.tsv"), "w", encoding="utf-8") as f:
            f.write("\n".join("\t".join(map(str, p)) for p in palavras))
        return ler_ocr(palavras, conhecidos, pos_data, padrao), "PDF sem texto: lido por OCR"
    if modo == "nome":
        res, sem_par = ler_por_nome(pdf, lista_uf)
        return res, f"lista sem CNS: casada pelo município e pelo nome ({sem_par} linhas sem par seguro)"
    return {}, None
