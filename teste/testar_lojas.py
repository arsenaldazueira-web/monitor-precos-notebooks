"""Testa, a partir dos servidores do GitHub, se o monitor consegue ler cada link."""
import re, sys, time
sys.path.insert(0, ".")
import monitor as m

saida = []
for linha in open("teste/links.txt", encoding="utf-8"):
    if not linha.strip():
        continue
    prod, loja, versao, url = linha.strip().split("|", 3)
    try:
        t = m.baixar(url)
        preco, fonte = m.extrair_preco(t, 2000, 20000)
        tit = re.search(r"<title[^>]*>(.*?)</title>", t, re.S | re.I)
        tit = re.sub(r"\s+", " ", tit.group(1)).strip()[:90] if tit else "?"
        res = f"OK | {m.brl(preco)} | fonte: {fonte} | esgotado: {m.esta_esgotado(t)} | {len(t)} bytes | título: {tit}"
    except Exception as e:
        res = f"FALHOU | {str(e)[:120]}"
    saida.append(f"{prod} | {loja} | {versao} | {res}")
    print(saida[-1], flush=True)
    time.sleep(2)
open("teste/resultado.txt", "w", encoding="utf-8").write("\n".join(saida) + "\n")
