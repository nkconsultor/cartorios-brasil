"""
Páginas estáticas do site (chamado por montar_nacional.py): uma página por serventia (s/CNS.html), com título,
descrição e etiquetas Open Graph para o Google e para a prévia do link no WhatsApp; um índice por estado
(s/UF.html), sitemap.xml, robots.txt, a imagem de prévia (og.png) e o arquivo CNAME do domínio próprio.

A configuração fica em site_config.json:
  url          endereço do site (usado quando "dominio" está vazio)
  repo         dono/repositório no GitHub (link "Reportar erro")
  dominio      domínio próprio, ex.: "cartoriosdobrasil.com.br" (vazio = endereço do GitHub Pages)
  goatcounter  código do contador de visitas GoatCounter (vazio = sem contador)
"""
import html
import json
import os
import shutil
from collections import defaultdict

BASE = os.path.dirname(os.path.abspath(__file__))
NOME_ATRIB = {"N": "Notas", "PT": "Protesto de Títulos", "RI": "Registro de Imóveis",
              "RCPN": "Registro Civil das Pessoas Naturais", "RTD": "Registro de Títulos e Documentos",
              "RCPJ": "Registro Civil das Pessoas Jurídicas", "DIST": "Distribuição",
              "RIT": "Interdições e Tutelas", "RCM": "Contratos Marítimos"}
NOME_UF = {"AC": "Acre", "AL": "Alagoas", "AM": "Amazonas", "AP": "Amapá", "BA": "Bahia", "CE": "Ceará",
           "DF": "Distrito Federal", "ES": "Espírito Santo", "GO": "Goiás", "MA": "Maranhão", "MG": "Minas Gerais",
           "MS": "Mato Grosso do Sul", "MT": "Mato Grosso", "PA": "Pará", "PB": "Paraíba", "PE": "Pernambuco",
           "PI": "Piauí", "PR": "Paraná", "RJ": "Rio de Janeiro", "RN": "Rio Grande do Norte", "RO": "Rondônia",
           "RR": "Roraima", "RS": "Rio Grande do Sul", "SC": "Santa Catarina", "SE": "Sergipe", "SP": "São Paulo",
           "TO": "Tocantins"}
CSS = """body{margin:0;background:#f6f5f1;color:#1c1c1a;font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:760px;margin:0 auto;padding:20px 16px 50px}a{color:#b4490f}h1{font:400 26px/1.25 Georgia,serif;margin:8px 0 4px}
.sub{color:#6b6a65;margin:0 0 14px}.box{background:#fff;border:1px solid #e2e0da;border-radius:10px;padding:14px 16px}
dl{display:grid;grid-template-columns:minmax(130px,auto) 1fr;gap:6px 14px;margin:0}dt{color:#6b6a65}dd{margin:0}
.btn{display:inline-block;background:#b4490f;color:#fff;text-decoration:none;padding:10px 16px;border-radius:8px;margin:16px 0 8px;font-weight:600}
.note{font-size:13px;color:#6b6a65}ul.l{padding-left:18px}ul.l li{margin:3px 0}
@media (prefers-color-scheme:dark){body{background:#161615;color:#ebe9e4}.box{background:#21201e;border-color:#393733}a{color:#fb923c}.btn{background:#fb923c;color:#161615}.sub,dt,.note{color:#a29f97}}"""


def config():
    p = os.path.join(BASE, "site_config.json")
    c = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}
    dom = (c.get("dominio") or "").strip().lower().removeprefix("https://").removeprefix("http://").strip("/")
    c["dominio"] = dom
    c["url"] = f"https://{dom}/" if dom else (c.get("url") or "").rstrip("/") + "/"
    return c


def contador(cfg):
    g = (cfg.get("goatcounter") or "").strip()
    return f'<script data-goatcounter="https://{html.escape(g)}.goatcounter.com/count" async src="//gc.zgo.at/count.js"></script>' if g else ""


def meta(cfg, titulo, desc, caminho):
    u = cfg["url"]
    e = html.escape
    return "\n".join([
        f'<meta name="description" content="{e(desc)}">',
        f'<link rel="canonical" href="{e(u + caminho)}">',
        '<meta property="og:type" content="website">',
        '<meta property="og:site_name" content="Cartórios do Brasil">',
        '<meta property="og:locale" content="pt_BR">',
        f'<meta property="og:title" content="{e(titulo)}">',
        f'<meta property="og:description" content="{e(desc)}">',
        f'<meta property="og:url" content="{e(u + caminho)}">',
        f'<meta property="og:image" content="{e(u)}og.png">',
        '<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">',
        '<meta name="twitter:card" content="summary_large_image">',
        contador(cfg)])


def brl(v):
    if v is None:
        return None
    if v >= 1e6:
        return f"R$ {v / 1e6:.1f} milhões".replace(".", ",")
    return "R$ " + f"{v:,.0f}".replace(",", ".")


def dt(iso):
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}" if iso and len(iso) >= 10 else None


def pagina(titulo, cabeca, corpo):
    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(titulo)}</title>
{cabeca}
<style>{CSS}</style>
</head>
<body>
<main>
{corpo}
</main>
</body>
</html>
"""


def gerar(site, regs, concurso_txt, janela, gerado_iso):
    """Escreve as páginas em site/. Devolve o número de páginas por serventia."""
    cfg = config()
    e = html.escape
    os.makedirs(os.path.join(site, "s"), exist_ok=True)
    por_uf = defaultdict(list)
    regs = [dict(r, nome=r.get("nome") or "(sem nome)", cidade=r.get("cidade") or "—") for r in regs]
    for r in regs:
        por_uf[r["uf"]].append(r)
        atrib = ", ".join(NOME_ATRIB.get(a, a) for a in r["atrib"]) or "atribuições não informadas"
        sit = (r["situacao"] or "sem situação").capitalize()
        vaga = f"vaga desde {dt(r['vagoDesde'])}" if r["situacao"].startswith("VAGO") and r.get("vagoDesde") else ""
        arr = brl(r["arr12"])
        conc = concurso_txt.get(r["concurso"] or "", "")
        titulo = f"{r['nome']} — {r['cidade']}/{r['uf']}"
        desc = " ".join(x for x in [
            f"{sit}{' (' + vaga + ')' if vaga else ''}.", f"{atrib} em {r['cidade']}/{r['uf']}.",
            f"Arrecadação declarada em 12 meses: {arr}." if arr else "", f"Concurso: {conc}." if conc else ""] if x)
        linhas = [("Situação no CNJ", sit + (f" — {vaga}" if vaga else "")), ("Atribuições", atrib),
                  ("Arrecadação 12 meses", f"{arr} ({' + '.join(janela)})" if arr else "não declarada"),
                  ("Concurso", conc or None),
                  ("Edital", f"vaga de {r['editalCrit'].lower()}" if r.get("editalCrit") else None),
                  ("Lista de vacâncias do TJ", " · ".join(x for x in (r.get("rgvSit"), r.get("rgvCrit") and r["rgvCrit"].lower()) if x) or None),
                  ("Colaboradores", f"{int(round(r['colab'])):,}".replace(",", ".") if r.get("colab") is not None else None),
                  ("Município", f"{int(r['pop']):,} habitantes".replace(",", ".") if r.get("pop") else None)]
        dl = "\n".join(f"<dt>{e(k)}</dt><dd>{e(v)}</dd>" for k, v in linhas if v)
        corpo = f"""<p class="note"><a href="../">Cartórios do Brasil — painel para concursados</a> › <a href="{e(r['uf'])}.html">{e(NOME_UF.get(r['uf'], r['uf']))}</a></p>
<h1>{e(r['nome'])}</h1>
<p class="sub">{e(r['cidade'])}/{e(r['uf'])} · CNS {e(r['cns'])}</p>
<div class="box"><dl>
{dl}
</dl></div>
<a class="btn" href="../#uf={e(r['uf'])}&amp;sit=todos&amp;f={e(r['cns'])}">Abrir a ficha completa no painel</a>
<p class="note">Na ficha: histórico de arrecadação, renda líquida estimada, responsáveis, decisões do CNJ, município e serventias parecidas.
Dados do Justiça Aberta (CNJ) e das listas de vacâncias dos tribunais, lidos em {e(dt(gerado_iso))}. Confira sempre no edital e na fonte oficial.</p>"""
        with open(os.path.join(site, "s", f"{r['cns']}.html"), "w", encoding="utf-8") as f:
            f.write(pagina(titulo + " | Cartórios do Brasil", meta(cfg, titulo, desc[:300], f"s/{r['cns']}.html"), corpo))

    # índice por estado: dá ao Google um caminho até cada página
    itens = []
    for uf in sorted(por_uf):
        rs = sorted(por_uf[uf], key=lambda r: (r["cidade"] or "", r["nome"] or ""))
        nv = sum(1 for r in rs if r["situacao"].startswith("VAGO"))
        itens.append(f'<li><a href="{uf}.html">{e(NOME_UF.get(uf, uf))}</a> — {len(rs)} serventias, {nv} vagas</li>')
        lis = "\n".join(f'<li><a href="{r["cns"]}.html">{e(r["nome"])}</a> — {e(r["cidade"])}'
                        f'{" · <b>vaga</b>" if r["situacao"].startswith("VAGO") else ""}</li>' for r in rs)
        t = f"Cartórios de {NOME_UF.get(uf, uf)}"
        corpo = f"""<p class="note"><a href="../">Cartórios do Brasil — painel para concursados</a> › <a href="index.html">Estados</a></p>
<h1>{e(t)}</h1><p class="sub">{len(rs)} serventias extrajudiciais, {nv} vagas. Abra o <a href="../#uf={uf}">painel filtrado por {uf}</a> para ordenar e comparar.</p>
<ul class="l">
{lis}
</ul>"""
        with open(os.path.join(site, "s", f"{uf}.html"), "w", encoding="utf-8") as f:
            f.write(pagina(t + " | Cartórios do Brasil", meta(cfg, t, f"{len(rs)} serventias extrajudiciais de {NOME_UF.get(uf, uf)}, com situação, arrecadação e concurso.", f"s/{uf}.html"), corpo))
    corpo = f"""<p class="note"><a href="../">Cartórios do Brasil — painel para concursados</a></p>
<h1>Cartórios por estado</h1><ul class="l">
{chr(10).join(itens)}
</ul>"""
    with open(os.path.join(site, "s", "index.html"), "w", encoding="utf-8") as f:
        f.write(pagina("Cartórios por estado | Cartórios do Brasil", meta(cfg, "Cartórios por estado", "Todas as serventias extrajudiciais do Brasil, por estado.", "s/"), corpo))

    # sitemap, robots, imagem de prévia, domínio
    urls = [cfg["url"], cfg["url"] + "s/"] + [f"{cfg['url']}s/{uf}.html" for uf in sorted(por_uf)] + [f"{cfg['url']}s/{r['cns']}.html" for r in regs]
    with open(os.path.join(site, "sitemap.xml"), "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n')
        f.write("\n".join(f"<url><loc>{e(u)}</loc><lastmod>{gerado_iso}</lastmod></url>" for u in urls))
        f.write("\n</urlset>\n")
    with open(os.path.join(site, "robots.txt"), "w", encoding="utf-8") as f:
        f.write(f"User-agent: *\nAllow: /\nSitemap: {cfg['url']}sitemap.xml\n")
    og = os.path.join(BASE, "assets", "og.png")
    if os.path.exists(og):
        shutil.copy(og, os.path.join(site, "og.png"))
    if cfg["dominio"]:
        with open(os.path.join(site, "CNAME"), "w", encoding="utf-8") as f:
            f.write(cfg["dominio"] + "\n")
    return len(regs)


def meta_index(cfg, n, nvagas):
    desc = (f"Painel gratuito com as {n:,} serventias extrajudiciais do Brasil ({nvagas:,} vagas): situação, concurso, "
            "arrecadação, renda estimada, município e lista de preferências para a audiência de escolha.").replace(",", ".")
    return meta(cfg, "Cartórios do Brasil — painel para concursados", desc, "")
