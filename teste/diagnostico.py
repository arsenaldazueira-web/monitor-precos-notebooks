"""Mostra de onde vem cada preço na Amazon e quais produtos o Buscapé lista."""
import json, re, sys, html
sys.path.insert(0, ".")
import monitor as m

out = []
def p(*a):
    out.append(" ".join(str(x) for x in a)); print(out[-1], flush=True)

for url in ["https://www.amazon.com.br/Notebook-ASUS-FX608JHR-14650HX-Windows/dp/B0FM1F4C6C",
            "https://www.amazon.com.br/Acer-Nitro-ANV16-I31-50ZU-Notebook-Gamer/dp/B0HGSCTS1W"]:
    t = m.baixar(url)
    p("==", url[:70])
    p("priceAmount:", re.findall(r'"priceAmount":([\d.]+)', t)[:6])
    i = t.find('id="corePriceDisplay_desktop_feature_div"'); p("corePrice a-offscreen:", re.findall(r'class="a-offscreen">([^<]+)<', t[i:i + 6000])[:3] if i >= 0 else "não achei")
    i = t.find('id="apex_desktop"'); p("apex a-offscreen:", re.findall(r'class="a-offscreen">([^<]+)<', t[i:i + 8000])[:4] if i >= 0 else "não achei")
    p("primeiros a-offscreen:", [html.unescape(x) for x in re.findall(r'class="a-offscreen">([^<]+)<', t)[:8]])
    p("vendido por:", re.findall(r'id="sellerProfileTriggerId"[^>]*>([^<]+)<', t)[:1], "| disponibilidade:", [re.sub(r"\s+", " ", x).strip()[:60] for x in re.findall(r'id="availability"[^>]*>(.*?)</div>', t, re.S)[:1]])

for url in ["https://www.buscape.com.br/busca/notebook+asus+tuf+f16+gaming+rtx+5050"]:
    t = m.baixar(url)
    p("==", url)
    nd = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', t, re.S)
    if nd:
        achados = []
        def anda(n):
            if isinstance(n, dict):
                nome = n.get("name") or n.get("title"); preco = n.get("price") or n.get("minPrice") or n.get("priceMin")
                if isinstance(nome, str) and "TUF" in nome.upper() and preco:
                    achados.append((preco, nome[:110], n.get("url") or n.get("link") or ""))
                for v in n.values(): anda(v)
            elif isinstance(n, list):
                for v in n: anda(v)
        anda(json.loads(nd.group(1)))
        for a in achados[:15]: p(" -", a)
    else:
        p("sem __NEXT_DATA__; trechos:", re.findall(r'R\$\s*[\d.]+,\d{2}', t)[:10])
open("teste/diagnostico.txt", "w", encoding="utf-8").write("\n".join(out) + "\n")
