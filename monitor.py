#!/usr/bin/env python3
"""
Monitor de preços de notebooks (Acer Nitro V 16 / Asus TUF Gaming F16).

Uso rápido:
  python monitor.py                 -> verifica todos os links agora e gera o relatório
  python monitor.py --loop          -> fica rodando e verifica a cada N horas (produtos.json)
  python monitor.py --relatorio     -> só gera/abre o relatório com o histórico salvo
  python monitor.py --testar URL    -> mostra o preço que o programa consegue ler de um link
  python monitor.py --manual "Acer Nitro V 16" Kabum 6299.90 --variante "RTX 5050"
                                    -> anota um preço à mão (quando o site bloquear a leitura)
"""
from __future__ import annotations

import argparse
import csv
import html
import json
import os
import re
import sys
import time
import webbrowser
from datetime import datetime
from pathlib import Path

PASTA = Path(__file__).resolve().parent
ARQ_CONFIG = PASTA / "produtos.json"
ARQ_HISTORICO = PASTA / "historico.csv"
ARQ_RELATORIO = PASTA / "relatorio.html"
CAMPOS = ["data_hora", "produto", "variante", "loja", "preco", "url", "status"]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
}

if sys.platform == "win32":  # acentos e cores no terminal do Windows
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass


# --------------------------------------------------------------------------- #
# Download da página
# --------------------------------------------------------------------------- #
def baixar(url: str) -> str:
    """Baixa o HTML. Usa curl_cffi (se instalado) porque ele passa por mais
    bloqueios anti-robô do que o requests comum."""
    try:
        from curl_cffi import requests as creq  # type: ignore

        r = creq.get(url, impersonate="chrome", headers={"Accept-Language": HEADERS["Accept-Language"]}, timeout=30)
    except ImportError:
        import requests

        r = requests.get(url, headers=HEADERS, timeout=30)
    if r.status_code == 404:
        raise RuntimeError("página não existe mais (HTTP 404) - troque o link no produtos.json")
    if r.status_code >= 400:
        raise RuntimeError(f"o site respondeu HTTP {r.status_code} (provável bloqueio anti-robô)")
    return r.text


# --------------------------------------------------------------------------- #
# Leitura do preço
# --------------------------------------------------------------------------- #
def para_numero(valor) -> float | None:
    """Converte '6.499,90', '6499.90', 'R$ 6.499', 6499.9 ... em float."""
    if valor is None:
        return None
    if isinstance(valor, (int, float)):
        return float(valor)
    s = re.sub(r"[^\d,.]", "", str(valor)).strip(".,")
    if not s:
        return None
    if "," in s and "." in s:  # formato BR: 6.499,90
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif "," in s:  # 6499,90
        s = s.replace(",", ".")
    elif s.count(".") > 1 or re.fullmatch(r"\d{1,3}\.\d{3}", s):  # 6.499 ou 1.234.567
        s = s.replace(".", "")
    try:
        return float(s)
    except ValueError:
        return None


def _precos_jsonld(texto: str) -> list[float]:
    achados: list[float] = []

    def percorrer(no):
        if isinstance(no, dict):
            tipo = str(no.get("@type", "")).lower()
            if "offer" in tipo or "offers" in no or "price" in no:
                for chave in ("price", "lowPrice"):
                    if chave in no:
                        n = para_numero(no[chave])
                        if n:
                            achados.append(n)
            for v in no.values():
                percorrer(v)
        elif isinstance(no, list):
            for v in no:
                percorrer(v)

    for bloco in re.findall(
        r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', texto, re.S | re.I
    ):
        try:
            percorrer(json.loads(bloco.strip()))
        except Exception:
            continue
    return achados


def _precos_meta(texto: str) -> list[float]:
    achados = []
    padroes = [
        r'<meta[^>]+(?:property|name|itemprop)=["\'](?:product:price:amount|og:price:amount|price)["\'][^>]+content=["\']([^"\']+)',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name|itemprop)=["\'](?:product:price:amount|og:price:amount|price)["\']',
        r'itemprop=["\']price["\'][^>]*content=["\']([^"\']+)',
    ]
    for p in padroes:
        for m in re.findall(p, texto, re.I):
            n = para_numero(m)
            if n:
                achados.append(n)
    return achados


def _precos_amazon(texto: str) -> list[float]:
    """Só o preço principal. A página da Amazon tem dezenas de outros preços
    (outros produtos em carrossel, outros vendedores), e eles podem ser menores."""
    padrao = r'class="a-offscreen">\s*R\$(?:&nbsp;|\s)*([\d.,]+)'
    for ancora in ('id="corePriceDisplay_desktop_feature_div"', 'id="corePrice_feature_div"',
                   'id="apex_offerDisplay_desktop"', 'id="apex_desktop"'):
        i = texto.find(ancora)
        if i >= 0:
            m = re.search(padrao, texto[i:i + 10000])
            if m and para_numero(m.group(1)):
                return [para_numero(m.group(1))]
    m = re.search(padrao, texto)  # sem o bloco conhecido: o primeiro preço da página é o do produto
    return [para_numero(m.group(1))] if m and para_numero(m.group(1)) else []


def _precos_json_embutido(texto: str) -> list[float]:
    """Dados de lojas feitas em Next.js/React (Kabum, Pichau etc.)."""
    achados = []
    for m in re.findall(
        r'"(?:priceWithDiscount|salePrice|sellingPrice|bestPrice|price_pix|pricePix|finalPrice)"\s*:\s*"?([\d.,]+)',
        texto,
    ):
        n = para_numero(m)
        if n:
            achados.append(n)
    return achados


def _precos_texto(texto: str) -> list[float]:
    achados = []
    for m in re.findall(r"R\$\s*(?:&nbsp;)?\s*(\d{1,3}(?:\.\d{3})+,\d{2})", texto):
        n = para_numero(m)
        if n:
            achados.append(n)
    return achados


def esta_esgotado(texto: str) -> bool:
    """Lojas continuam mostrando um preço mesmo sem estoque; isso evita gravar
    um preço que você não consegue pagar."""
    if re.search(r'"availability"\s*:\s*"[^"]*(OutOfStock|SoldOut|Discontinued)', texto, re.I):
        return True
    if re.search(r'id="outOfStock"|id="availability"[^>]*>\s*<span[^>]*>\s*(Não disponível|Indisponível)', texto, re.I):
        return True  # Amazon
    if re.search(r'(?:product:availability|itemprop=["\']availability)[^>]*content=["\'][^"\']*(out ?of ?stock|oos|OutOfStock|SoldOut)', texto, re.I):
        return True
    return False


def extrair_preco(texto: str, minimo: float, maximo: float) -> tuple[float | None, str]:
    """Tenta várias fontes, da mais confiável para a menos confiável.
    Descarta valores fora da faixa [minimo, maximo] (ex.: parcelas de R$ 541,66).
    Entre os valores válidos, fica com o MENOR (normalmente o preço à vista/Pix)."""
    fontes = [
        ("dados estruturados", _precos_jsonld),
        ("meta tags", _precos_meta),
        ("amazon", _precos_amazon),
        ("dados da página", _precos_json_embutido),
        ("texto da página", _precos_texto),
    ]
    for nome, funcao in fontes:
        validos = [p for p in funcao(texto) if minimo <= p <= maximo]
        if validos:
            return min(validos), nome
    return None, "nenhum preço encontrado"


# --------------------------------------------------------------------------- #
# Config e histórico
# --------------------------------------------------------------------------- #
def carregar_config() -> dict:
    if not ARQ_CONFIG.exists():
        sys.exit(f"Não achei {ARQ_CONFIG.name}. Ele precisa ficar na mesma pasta do monitor.py.")
    with open(ARQ_CONFIG, encoding="utf-8") as f:
        return json.load(f)


def ler_historico() -> list[dict]:
    if not ARQ_HISTORICO.exists():
        return []
    with open(ARQ_HISTORICO, encoding="utf-8", newline="") as f:
        linhas = list(csv.DictReader(f))
    for l in linhas:
        l["preco"] = float(l["preco"]) if l.get("preco") else None
    return linhas


def gravar(linhas: list[dict]) -> None:
    novo = not ARQ_HISTORICO.exists()
    with open(ARQ_HISTORICO, "a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS)
        if novo:
            w.writeheader()
        for l in linhas:
            w.writerow({k: ("" if l.get(k) is None else l.get(k)) for k in CAMPOS})


def chave(l: dict) -> tuple:
    return (l["produto"], l.get("variante", ""), l["loja"], l.get("url", ""))


def brl(v: float | None) -> str:
    if v is None:
        return "—"
    return "R$ " + f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


# --------------------------------------------------------------------------- #
# Alertas
# --------------------------------------------------------------------------- #
def notificar(titulo: str, mensagem: str, cfg: dict) -> None:
    print(f"\n  🔔 {titulo}: {mensagem}")
    tg = dict(cfg.get("configuracoes", {}).get("telegram", {}))
    # na nuvem (GitHub Actions) o token fica guardado em segredo, fora do produtos.json
    tg["token"] = os.environ.get("TELEGRAM_TOKEN") or tg.get("token")
    tg["chat_id"] = os.environ.get("TELEGRAM_CHAT_ID") or tg.get("chat_id")
    if tg.get("token") and tg.get("chat_id"):
        try:
            import requests

            requests.post(
                f"https://api.telegram.org/bot{tg['token']}/sendMessage",
                data={"chat_id": tg["chat_id"], "text": f"{titulo}\n{mensagem}"},
                timeout=15,
            )
        except Exception as e:
            print(f"     (não consegui mandar no Telegram: {e})")
    try:  # notificação na área de trabalho, se o pacote plyer estiver instalado
        from plyer import notification  # type: ignore

        notification.notify(title=titulo, message=mensagem[:250], timeout=15)
    except Exception:
        pass


# --------------------------------------------------------------------------- #
# Verificação
# --------------------------------------------------------------------------- #
def verificar(cfg: dict) -> None:
    historico = ler_historico()
    ultimo: dict[tuple, float] = {}
    menor: dict[tuple, float] = {}
    ultimo_status: dict[tuple, str] = {}
    for l in historico:
        ultimo_status[chave(l)] = l.get("status", "")
        if l["preco"]:
            ultimo[chave(l)] = l["preco"]
            menor[chave(l)] = min(menor.get(chave(l), l["preco"]), l["preco"])

    agora = datetime.now().strftime("%Y-%m-%d %H:%M")
    print(f"\n=== Verificação de {agora} ===")
    queda_min = float(cfg.get("configuracoes", {}).get("queda_minima_alerta_pct", 1))
    novas = []

    for prod in cfg["produtos"]:
        print(f"\n▶ {prod['nome']}  (preço alvo: {brl(prod.get('preco_alvo'))})")
        minimo = float(prod.get("preco_min_valido", 2000))
        maximo = float(prod.get("preco_max_valido", 20000))
        for link in prod.get("links", []):
            if not link.get("url") or link.get("ativo", True) is False:
                continue
            linha = {
                "data_hora": agora,
                "produto": prod["nome"],
                "variante": link.get("variante", ""),
                "loja": link.get("loja", "?"),
                "url": link["url"],
                "preco": None,
            }
            rotulo = f"{linha['loja']:<10} {linha['variante'][:45]:<45}"
            try:
                pagina = baixar(link["url"])
                preco, fonte = extrair_preco(pagina, minimo, maximo)
                if esta_esgotado(pagina):
                    linha["status"] = "esgotado" + (f" (página mostra {brl(preco)})" if preco else "")
                    preco = None
                else:
                    linha["status"] = "ok" if preco else "sem preço (página mudou?)"
                linha["preco"] = preco
            except Exception as e:
                preco, fonte = None, ""
                linha["status"] = f"erro: {e}"[:150]

            k = chave(linha)
            if preco is None:
                simbolo = "⏸" if linha["status"].startswith("esgotado") else "✖"
                print(f"   {rotulo}  {simbolo} {linha['status']}")
                novas.append(linha)
                time.sleep(2)
                continue

            if ultimo_status.get(k, "").startswith("esgotado"):
                notificar(
                    "📦 Voltou ao estoque",
                    f"{prod['nome']} – {linha['variante']} ({linha['loja']}): {brl(preco)}\n{link['url']}",
                    cfg,
                )
            anterior = ultimo.get(k)
            marca = ""
            if anterior:
                dif = preco - anterior
                pct = dif / anterior * 100
                if dif < 0:
                    marca = f"  ▼ caiu {brl(-dif)} ({pct:.1f}%)"
                elif dif > 0:
                    marca = f"  ▲ subiu {brl(dif)} (+{pct:.1f}%)"
                else:
                    marca = "  = igual"
            print(f"   {rotulo}  {brl(preco):>14}{marca}")

            nome = f"{prod['nome']} – {linha['variante']} ({linha['loja']})"
            alvo = prod.get("preco_alvo")
            if alvo and preco <= alvo and (anterior is None or anterior > alvo):
                notificar("🎯 PREÇO ALVO ATINGIDO", f"{nome}: {brl(preco)} (alvo {brl(alvo)})\n{link['url']}", cfg)
            elif anterior and (anterior - preco) / anterior * 100 >= queda_min:
                extra = " — MENOR PREÇO JÁ VISTO!" if preco < menor.get(k, preco + 1) else ""
                notificar("📉 Preço caiu", f"{nome}: {brl(anterior)} → {brl(preco)}{extra}\n{link['url']}", cfg)
            novas.append(linha)
            time.sleep(2)  # educação com os sites

    gravar(novas)
    if novas and all(l["status"].startswith("erro") for l in novas):
        notificar("⚠️ Monitor de preços", "Nenhuma loja respondeu nesta verificação (pode ser bloqueio). "
                  "Se continuar acontecendo, me avise.", cfg)
    print(f"\nHistórico salvo em {ARQ_HISTORICO.name}.")


# --------------------------------------------------------------------------- #
# Relatório HTML
# --------------------------------------------------------------------------- #
CORES = ["#2563eb", "#dc2626", "#16a34a", "#d97706", "#7c3aed", "#0891b2", "#db2777", "#65a30d", "#475569"]


def grafico_svg(series: dict[str, list[tuple[datetime, float]]], alvo: float | None) -> str:
    pontos = [p for s in series.values() for p in s]
    if not pontos:
        return "<p class='vazio'>Ainda sem dados para o gráfico.</p>"
    L, A, ml, mr, mt, mb = 860, 300, 80, 20, 15, 40
    tmin = min(p[0] for p in pontos).timestamp()
    tmax = max(p[0] for p in pontos).timestamp()
    if tmax == tmin:
        tmax = tmin + 3600
    precos = [p[1] for p in pontos] + ([alvo] if alvo else [])
    vmin, vmax = min(precos), max(precos)
    folga = max((vmax - vmin) * 0.1, 100)
    vmin, vmax = vmin - folga, vmax + folga

    def x(t):
        return ml + (t.timestamp() - tmin) / (tmax - tmin) * (L - ml - mr)

    def y(v):
        return mt + (vmax - v) / (vmax - vmin) * (A - mt - mb)

    partes = [f'<svg viewBox="0 0 {L} {A}" class="grafico" role="img">']
    for i in range(5):  # linhas de grade
        v = vmin + (vmax - vmin) * i / 4
        partes.append(f'<line x1="{ml}" x2="{L-mr}" y1="{y(v):.1f}" y2="{y(v):.1f}" class="grade"/>')
        partes.append(f'<text x="{ml-8}" y="{y(v)+4:.1f}" text-anchor="end" class="eixo">{brl(v)[3:-3]}</text>')
    for i in range(4):
        t = datetime.fromtimestamp(tmin + (tmax - tmin) * i / 3)
        partes.append(f'<text x="{x(t):.1f}" y="{A-12}" text-anchor="{'end' if i == 3 else 'middle'}" class="eixo">{t:%d/%m %Hh}</text>')
    if alvo:
        partes.append(f'<line x1="{ml}" x2="{L-mr}" y1="{y(alvo):.1f}" y2="{y(alvo):.1f}" class="alvo"/>')
        partes.append(f'<text x="{L-mr}" y="{y(alvo)-5:.1f}" text-anchor="end" class="alvo-txt">alvo {brl(alvo)}</text>')
    for i, (nome, pts) in enumerate(series.items()):
        cor = CORES[i % len(CORES)]
        pts = sorted(pts)
        if len(pts) > 1:
            caminho = " ".join(f"{x(t):.1f},{y(v):.1f}" for t, v in pts)
            partes.append(f'<polyline points="{caminho}" fill="none" stroke="{cor}" stroke-width="2"/>')
        for t, v in pts:
            dica = html.escape(f"{nome}\n{t:%d/%m/%Y %H:%M} — {brl(v)}")
            partes.append(f'<circle cx="{x(t):.1f}" cy="{y(v):.1f}" r="3.5" fill="{cor}"><title>{dica}</title></circle>')
    partes.append("</svg>")
    legenda = "".join(
        f'<span><i style="background:{CORES[i % len(CORES)]}"></i>{html.escape(n)}</span>' for i, n in enumerate(series)
    )
    return "".join(partes) + f'<div class="legenda">{legenda}</div>'


def variante_curta(v: str) -> str:
    """'8GB · Core 7 240H · RTX 5050 · ANV16-I31-7300' -> '8GB · Core 7 240H · RTX 5050'"""
    partes = [p.strip() for p in v.split("·")]
    return " · ".join(p for p in partes if p and not re.fullmatch(r"[A-Z0-9]+(-[A-Z0-9]+)+|[A-Z]{2,}\d{2,}[A-Z0-9]*", p))


def gerar_resumo(cfg: dict) -> None:
    """Resumo pequeno em JSON (docs/resumo.json) que o widget do tablet lê."""
    historico = ler_historico()
    produtos = []
    for prod in cfg["produtos"]:
        nome = prod["nome"]
        linhas = [l for l in historico if l["produto"] == nome]
        melhor_por_vez: dict[str, float] = {}
        for l in linhas:
            if l["preco"] and l.get("status") in ("ok", "manual"):
                melhor_por_vez[l["data_hora"]] = min(melhor_por_vez.get(l["data_hora"], l["preco"]), l["preco"])
        serie = [melhor_por_vez[t] for t in sorted(melhor_por_vez)][-30:]
        ultimas: dict[tuple, dict] = {}
        for l in sorted(linhas, key=lambda l: l["data_hora"]):
            if not l.get("status", "").startswith("erro"):
                ultimas[chave(l)] = l
        versoes = []
        for l in ultimas.values():
            ok = l.get("status") in ("ok", "manual") and l["preco"]
            versoes.append({"v": variante_curta(l["variante"]), "loja": l["loja"], "preco": l["preco"] if ok else None,
                            "esgotado": str(l.get("status", "")).startswith("esgotado"),
                            "url": l["url"] if str(l["url"]).startswith("https://") else None})
        versoes.sort(key=lambda x: (x["preco"] is None, x["preco"] or 0))
        disponiveis = [x for x in versoes if x["preco"]]
        produtos.append({
            "nome": nome, "curto": prod.get("curto") or re.sub(r"\s*\(.*\)", "", nome),
            "alvo": prod.get("preco_alvo"), "agora": disponiveis[0]["preco"] if disponiveis else None,
            "melhor": disponiveis[0] if disponiveis else None,
            "antes": serie[-2] if len(serie) > 1 else None, "inicio": max(serie) if serie else None,
            "menor": min(serie) if serie else None, "historico": serie, "versoes": versoes,
        })
    ultima = max((l["data_hora"] for l in historico), default="")
    resumo = {"at": ultima.replace(" ", "T"), "produtos": produtos}
    (PASTA / "docs").mkdir(exist_ok=True)
    (PASTA / "docs" / "resumo.json").write_text(json.dumps(resumo, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def gerar_relatorio(cfg: dict, abrir: bool = True) -> None:
    gerar_resumo(cfg)
    historico = ler_historico()
    alvos = {p["nome"]: p.get("preco_alvo") for p in cfg["produtos"]}
    nomes = list(dict.fromkeys([p["nome"] for p in cfg["produtos"]] + [l["produto"] for l in historico]))
    blocos = []
    for nome in nomes:
        linhas = [l for l in historico if l["produto"] == nome]
        grupos: dict[tuple, list[dict]] = {}
        for l in linhas:
            grupos.setdefault(chave(l), []).append(l)
        series, tabela = {}, []
        for k, todas in grupos.items():
            todas.sort(key=lambda l: l["data_hora"])
            ls = [l for l in todas if l["preco"]]
            situacao = todas[-1].get("status", "")
            if situacao.startswith("erro") and ls:
                situacao = "ok"  # falha passageira: mantém o último preço visto
            disponivel = situacao == "ok" or situacao == "manual"
            if not ls:
                tabela.append((float("inf"), k, todas[-1]["data_hora"], None, None, None, "", None, situacao))
                continue
            rot = f"{k[2]} · {k[1]}" if k[1] else k[2]
            series[rot] = [(datetime.strptime(l["data_hora"], "%Y-%m-%d %H:%M"), l["preco"]) for l in ls]
            atual, prim = ls[-1]["preco"], ls[0]["preco"]
            ant = ls[-2]["preco"] if len(ls) > 1 else None
            menor_p = min(l["preco"] for l in ls)
            data_menor = next(l["data_hora"] for l in ls if l["preco"] == menor_p)
            tabela.append((atual if disponivel else float("inf") - 1, k, todas[-1]["data_hora"], ant, prim,
                           menor_p, data_menor, max(l["preco"] for l in ls), "ok" if disponivel else situacao,
                           atual))
        tabela = [t if len(t) == 10 else t + (None,) for t in tabela]
        tabela.sort(key=lambda t: t[0])
        alvo = alvos.get(nome)
        melhor = tabela[0] if tabela and tabela[0][8] == "ok" else None

        def var(a, b):
            if b is None or a == b:
                return '<span class="neutro">—</span>'
            d = a - b
            cls = "caiu" if d < 0 else "subiu"
            return f'<span class="{cls}">{"▼" if d < 0 else "▲"} {brl(abs(d))} ({d / b * 100:+.1f}%)</span>'

        def celula_agora(sit, ultimo_visto):
            if sit == "ok":
                return f"<td class='num forte'>{brl(ultimo_visto)}</td>"
            texto = "esgotado" if sit.startswith("esgotado") else "sem leitura"
            dica = f"<br><small>último preço: {brl(ultimo_visto)}</small>" if ultimo_visto else ""
            return f"<td class='num'><span class='tag' title='{html.escape(sit, quote=True)}'>{texto}</span>{dica}</td>"

        linhas_html = "".join(
            f"<tr{'' if sit == 'ok' else ' class=apagada'}><td>{html.escape(k[2])}</td><td>{html.escape(k[1])}</td>"
            + celula_agora(sit, real)
            + (f"<td>{var(real, ant)}</td><td>{var(real, pr)}</td>" if real else "<td>—</td><td>—</td>")
            + (f"<td class='num'>{brl(mn)}<br><small>{dm[8:10]}/{dm[5:7]}</small></td>" if mn else "<td>—</td>")
            + f"<td class='num'>{brl(mx)}</td>"
            f"<td><small>{dh[8:10]}/{dh[5:7]} {dh[11:]}</small></td>"
            f"<td>{f'<a href={html.escape(k[3], quote=True)} target=_blank>abrir</a>' if k[3].startswith('http') else ''}</td></tr>"
            for _, k, dh, ant, pr, mn, dm, mx, sit, real in tabela
        )
        resumo = ""
        if melhor:
            falta = ""
            if alvo:
                d = melhor[0] - alvo
                falta = (
                    f'<div class="kpi"><b class="caiu">abaixo do alvo! 🎯</b><small>alvo {brl(alvo)}</small></div>'
                    if d <= 0
                    else f'<div class="kpi"><b>{brl(d)}</b><small>faltam para o alvo de {brl(alvo)}</small></div>'
                )
            menor_hist = min(t[5] for t in tabela if t[5])
            resumo = (
                f'<div class="kpis"><div class="kpi"><b>{brl(melhor[0])}</b><small>melhor preço agora · {html.escape(melhor[1][2])}</small></div>'
                f'<div class="kpi"><b>{brl(menor_hist)}</b><small>menor preço já registrado</small></div>{falta}</div>'
            )
        blocos.append(
            f"<section><h2>{html.escape(nome)}</h2>{resumo}{grafico_svg(series, alvo)}"
            + (
                f"<div class='rolagem'><table><thead><tr><th>Loja</th><th>Versão</th><th>Agora</th><th>Desde a última</th>"
                f"<th>Desde o início</th><th>Menor</th><th>Maior</th><th>Visto em</th><th></th></tr></thead>"
                f"<tbody>{linhas_html}</tbody></table></div>"
                if tabela
                else "<p class='vazio'>Nenhum preço registrado ainda. Rode <code>python monitor.py</code>.</p>"
            )
            + "</section>"
        )

    pagina = f"""<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Monitor de preços – notebooks</title>
<style>
:root{{--bg:#f6f7f9;--card:#fff;--txt:#111827;--sub:#6b7280;--linha:#e5e7eb}}
@media(prefers-color-scheme:dark){{:root{{--bg:#0f1115;--card:#181b22;--txt:#e5e7eb;--sub:#9ca3af;--linha:#2a2f3a}}}}
body{{font-family:system-ui,Segoe UI,Roboto,sans-serif;background:var(--bg);color:var(--txt);margin:0;padding:24px}}
main{{max-width:960px;margin:auto}} h1{{margin:0 0 4px}} .sub{{color:var(--sub);margin:0 0 20px}}
section{{background:var(--card);border:1px solid var(--linha);border-radius:12px;padding:20px;margin-bottom:20px}}
h2{{margin:0 0 12px}} .kpis{{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:12px}}
.kpi{{flex:1;min-width:180px;border:1px solid var(--linha);border-radius:10px;padding:10px 14px}}
.kpi b{{display:block;font-size:1.35em}} .kpi small{{color:var(--sub)}}
.grafico{{width:100%;height:auto}} .grade{{stroke:var(--linha)}} .eixo{{fill:var(--sub);font-size:11px}}
.alvo{{stroke:#16a34a;stroke-dasharray:6 4}} .alvo-txt{{fill:#16a34a;font-size:11px}}
.legenda{{display:flex;flex-wrap:wrap;gap:6px 16px;font-size:13px;color:var(--sub);margin:6px 0 14px}}
.legenda i{{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:6px}}
table{{width:100%;border-collapse:collapse;font-size:14px}} th,td{{padding:7px 6px;border-bottom:1px solid var(--linha);text-align:left;vertical-align:top}}
th{{color:var(--sub);font-weight:500}} .num{{font-variant-numeric:tabular-nums;white-space:nowrap}} .forte{{font-weight:600}}
.caiu{{color:#16a34a}} .subiu{{color:#dc2626}} .neutro{{color:var(--sub)}} .vazio{{color:var(--sub)}} .rolagem{{overflow-x:auto}}
@media(max-width:700px){{body{{padding:10px}} section{{padding:14px}} table{{font-size:13px}}}} .apagada td{{color:var(--sub)}}
.tag{{display:inline-block;padding:1px 8px;border-radius:99px;border:1px solid var(--linha);font-size:12px}} a{{color:#2563eb}}
</style></head><body><main>
<h1>Monitor de preços</h1><p class="sub">Atualizado em {datetime.now():%d/%m/%Y %H:%M} · passe o mouse nos pontos do gráfico para ver cada preço</p>
{''.join(blocos)}
</main></body></html>"""
    ARQ_RELATORIO.write_text(pagina, encoding="utf-8")
    print(f"Relatório gerado: {ARQ_RELATORIO}")
    if abrir:
        webbrowser.open(ARQ_RELATORIO.as_uri())


# --------------------------------------------------------------------------- #
def main() -> None:
    ap = argparse.ArgumentParser(description="Monitor de preços de notebooks")
    ap.add_argument("--loop", action="store_true", help="fica verificando a cada N horas")
    ap.add_argument("--relatorio", action="store_true", help="só gera o relatório")
    ap.add_argument("--sem-abrir", action="store_true", help="não abre o relatório no navegador")
    ap.add_argument("--testar", metavar="URL", help="testa a leitura de preço de um link")
    ap.add_argument("--manual", nargs=3, metavar=("PRODUTO", "LOJA", "PRECO"), help="anota um preço à mão")
    ap.add_argument("--variante", default="", help="versão (usado com --manual)")
    a = ap.parse_args()
    cfg = carregar_config()

    if a.testar:
        texto = baixar(a.testar)
        preco, fonte = extrair_preco(texto, 500, 50000)
        print(f"Preço lido: {brl(preco)}  (fonte: {fonte})")
        return
    if a.manual:
        produto, loja, preco = a.manual
        valor = para_numero(preco)
        if not valor:
            sys.exit("Preço inválido. Exemplo: 6299.90 ou 6.299,90")
        gravar([{"data_hora": datetime.now().strftime("%Y-%m-%d %H:%M"), "produto": produto,
                 "variante": a.variante, "loja": loja, "preco": valor, "url": "manual", "status": "manual"}])
        print(f"Anotado: {produto} / {loja} = {brl(valor)}")
        gerar_relatorio(cfg, abrir=not a.sem_abrir)
        return
    if a.relatorio:
        gerar_relatorio(cfg, abrir=not a.sem_abrir)
        return

    horas = float(cfg.get("configuracoes", {}).get("intervalo_horas", 6))
    primeira = True
    while True:
        verificar(cfg)
        gerar_relatorio(cfg, abrir=primeira and not a.sem_abrir)
        primeira = False
        if not a.loop:
            break
        print(f"\nPróxima verificação em {horas:g} h. (Ctrl+C para parar)")
        time.sleep(horas * 3600)
        cfg = carregar_config()  # pega links novos que você tenha adicionado


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nParado.")
