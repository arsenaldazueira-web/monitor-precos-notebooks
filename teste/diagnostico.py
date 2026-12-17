"""Contexto de cada preço e da disponibilidade nas páginas da Amazon."""
import re, sys, html
sys.path.insert(0, ".")
import monitor as m
out = []
def p(*a):
    out.append(" ".join(str(x) for x in a)); print(out[-1], flush=True)
for linha in open("teste/links.txt", encoding="utf-8"):
    prod, loja, versao, url = linha.strip().split("|", 3)
    if loja != "Amazon":
        continue
    t = m.baixar(url)
    p("==", prod, versao)
    for mm in list(re.finditer(r'class="a-offscreen">([^<]+)<', t))[:6]:
        antes = t[max(0, mm.start() - 400):mm.start()]
        cls = re.findall(r'class="([^"]*a-price[^"]*)"', antes)[-1:] or re.findall(r'class="([^"]+)"', antes)[-1:]
        ids = re.findall(r'id="([^"]+)"', antes)[-1:]
        strike = "data-a-strike" in antes[-200:]
        p("  ", html.unescape(mm.group(1)), "| classe:", cls, "| id antes:", ids, "| riscado:", strike)
    p("  priceToPay:", [html.unescape(x) for x in re.findall(r'priceToPay[^>]*>\s*<span class="a-offscreen">([^<]+)<', t)[:3]])
    i = t.find('id="availability"')
    p("  availability:", re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", t[i:i + 1500])).strip()[:160] if i >= 0 else "sem bloco")
    p("  outOfStock id:", 'id="outOfStock"' in t, "| add-to-cart:", 'id="add-to-cart-button"' in t, "| buy-now:", 'id="buy-now-button"' in t)
open("teste/diagnostico.txt", "w", encoding="utf-8").write("\n".join(out) + "\n")
