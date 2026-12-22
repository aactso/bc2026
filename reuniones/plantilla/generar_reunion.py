#!/usr/bin/env python3
"""Genera el PDF de la reunión diaria de indicadores (identidad Valmex).

Uso:  python3 generar_reunion.py datos.json [salida.pdf]
Requiere: reportlab (pip install reportlab). Ver README.md para el formato del JSON.
"""
import json, os, re, sys, datetime
from reportlab.lib.pagesizes import letter
from reportlab.lib.colors import HexColor, white
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfbase.pdfmetrics import registerFontFamily
from reportlab.platypus import (BaseDocTemplate, PageTemplate, Frame, Paragraph, Spacer, Table,
                                TableStyle, KeepTogether, Flowable)
from reportlab.graphics.shapes import Drawing, Rect, String, Line, PolyLine, Circle

AQUI = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(AQUI, "assets")

# ------------------------------------------------------------------ identidad
NAVY = HexColor("#00205C"); SKY = HexColor("#41BBC9"); SILVER = HexColor("#D3DDE6")
GRIS = HexColor("#5B6670"); TINTA = HexColor("#1F2B44"); NIEBLA = HexColor("#F1F4F8")
LINEA = HexColor("#E3E8EE"); SKYL = HexColor("#E3F4F7"); AMAR = HexColor("#FECB46")
ROJO = HexColor("#EC626E")
SERIES = [NAVY, SKY, GRIS, SILVER, HexColor("#3DA5E0")]   # orden de marca: Navy -> Sky -> Gris

W, H = letter
M = 40
CW = W - 2 * M
BANDA = 62

def registrar_fuentes():
    """Century Gothic si está instalada; si no, Carlito (incluida en assets/fonts)."""
    candidatos = [
        ("/usr/share/fonts/truetype/msttcorefonts/", "GOTHIC.TTF", "GOTHICB.TTF", "GOTHICI.TTF", "GOTHICBI.TTF"),
        ("C:/Windows/Fonts/", "GOTHIC.TTF", "GOTHICB.TTF", "GOTHICI.TTF", "GOTHICBI.TTF"),
        (os.path.join(ASSETS, "fonts") + "/", "Carlito-Regular.ttf", "Carlito-Bold.ttf", "Carlito-Italic.ttf", "Carlito-BoldItalic.ttf"),
    ]
    for d, r, b, i, bi in candidatos:
        if all(os.path.exists(d + f) for f in (r, b, i, bi)):
            for n, f in (("R", r), ("B", b), ("I", i), ("BI", bi)):
                pdfmetrics.registerFont(TTFont(n, d + f))
            registerFontFamily("R", normal="R", bold="B", italic="I", boldItalic="BI")
            return d + r
    raise SystemExit("No encontré fuentes: falta assets/fonts/")

def st(name, font="R", size=9.5, lead=12.5, color=TINTA, **kw):
    return ParagraphStyle(name, fontName=font, fontSize=size, leading=lead, textColor=color, **kw)

# ------------------------------------------------------------------ logos (SVG con M/L/C/Z absolutos)
def cargar_svg(nombre):
    txt = open(os.path.join(ASSETS, "logos", nombre), encoding="utf-8").read()
    vb = [float(v) for v in re.search(r'viewBox="([^"]+)"', txt).group(1).split()]
    paths = []
    for fill, d in re.findall(r'<path[^>]*fill="([^"]+)"[^>]*d="([^"]+)"', txt):
        toks = re.findall(r'[MLCZ]|-?[\d.]+', d)
        paths.append((fill, toks))
    return vb, paths

def dibujar_logo(c, nombre, x, y, ancho):
    (vx, vy, vw, vh), paths = cargar_svg(nombre)
    s = ancho / vw
    c.saveState()
    c.translate(x, y + vh * s); c.scale(s, -s); c.translate(-vx, -vy)
    for fill, toks in paths:
        p = c.beginPath(); i = 0; cmd = None
        while i < len(toks):
            t = toks[i]
            if t in "MLCZ":
                cmd = t; i += 1
                if t == "Z": p.close()
                continue
            n = 2 if cmd in "ML" else 6
            v = [float(z) for z in toks[i:i + n]]; i += n
            if cmd == "M": p.moveTo(*v)
            elif cmd == "L": p.lineTo(*v)
            elif cmd == "C": p.curveTo(*v)
        c.setFillColor(HexColor(fill)); c.drawPath(p, fill=1, stroke=0)
    c.restoreState()
    return vh * s

# ------------------------------------------------------------------ utilidades
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
         "octubre", "noviembre", "diciembre"]
DIAS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]

def fecha_larga(iso):
    d = datetime.date.fromisoformat(iso)
    return f"{DIAS[d.weekday()]} {d.day} de {MESES[d.month - 1]} de {d.year}"

def menos(s):
    return str(s).replace("-", "−")

def numero(s):
    if s is None: return None
    t = str(s).replace("−", "-").replace(",", "")
    m = re.search(r'-?\d+(\.\d+)?', t)
    if not m or re.search(r'n\.?d|—|pend', t.lower()): return None
    return float(m.group(0)), (len(m.group(1)) - 1 if m.group(1) else 0)

def sorpresa_auto(obs, est):
    a, b = numero(obs), numero(est)
    if not a or not b: return "—"
    dec = max(a[1], b[1])
    o = str(obs)
    u = "pp" if "%" in o else "mil" if "mil" in o else "mdd" if "mdd" in o else "pts"
    v = a[0] - b[0]
    s = f"{v:+.{dec}f}" if abs(v) >= 10 ** -dec / 2 else f"{0:.{dec}f}"
    return menos(s) + " " + u

GUION = "<font color='#5B6670'>—</font>"
def celda(v):
    return GUION if v in (None, "", "—") else menos(v)

# ------------------------------------------------------------------ flowables
class Pleca(Flowable):
    def __init__(self, texto, derecha=None):
        super().__init__(); self.texto = texto; self.derecha = derecha
    def wrap(self, aw, ah):
        self.width = aw
        return aw, 21
    def draw(self):
        c = self.canv; c.setFont("B", 10)
        tw = c.stringWidth(self.texto, "B", 10)
        c.setFillColor(NAVY); c.rect(0, 2, tw + 18, 17, fill=1, stroke=0)
        c.setFillColor(SKY); c.rect(0, 2, 4, 17, fill=1, stroke=0)
        c.setFillColor(white); c.drawString(11, 7, self.texto)
        if self.derecha:   # p. ej. la hora sugerida de la reunión, alineada a la derecha
            c.setFont("B", 9); dw = c.stringWidth(self.derecha, "B", 9) + 20
            c.setFillColor(SKYL); c.rect(self.width - dw, 2, dw, 17, fill=1, stroke=0)
            c.setFillColor(NAVY); c.drawRightString(self.width - 10, 7.5, self.derecha)

def caja(flows, ancho, titulo="Interpretación", fondo=NIEBLA):
    contenido = []
    if titulo: contenido.append(Paragraph(titulo, S["cajat"]))
    contenido += flows
    t = Table([[contenido]], colWidths=[ancho])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), fondo), ("LINEBEFORE", (0, 0), (0, -1), 3, SKY),
                           ("LEFTPADDING", (0, 0), (-1, -1), 11), ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                           ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
    return t

def banda(texto_b, texto_r):
    t = Table([[Paragraph(f"<b><font color='#00205C'>{texto_b}</font></b>&nbsp;&nbsp;&nbsp;&nbsp;"
                          f"<font color='#5B6670' size=8>{texto_r or ''}</font>", S["body"])]], colWidths=[CW])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), SKYL), ("LEFTPADDING", (0, 0), (-1, -1), 10),
                           ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    return t

def tabla(encabezados, anchos, filas, grupos=(), alineacion=None, pad=4):
    alineacion = alineacion or ["L"] + ["C"] * (len(anchos) - 1)
    data = [[Paragraph(h, S["th"] if a == "L" else S["thc"]) for h, a in zip(encabezados, alineacion)]]
    estilo = [("BACKGROUND", (0, 0), (-1, 0), NAVY), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
              ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
              ("TOPPADDING", (0, 0), (-1, -1), pad), ("BOTTOMPADDING", (0, 0), (-1, -1), pad + 1),
              ("TOPPADDING", (0, 0), (-1, 0), 5), ("BOTTOMPADDING", (0, 0), (-1, 0), 6)]
    for i, f in enumerate(filas, start=1):
        if i - 1 in grupos:
            data.append([Paragraph(f"<b>{f[0]}</b>", S["grp"])] + [""] * (len(anchos) - 1))
            estilo += [("SPAN", (0, i), (-1, i)), ("BACKGROUND", (0, i), (-1, i), SKYL),
                       ("TOPPADDING", (0, i), (-1, i), 2), ("BOTTOMPADDING", (0, i), (-1, i), 3)]
        else:
            data.append([Paragraph(str(v), S["td"] if a == "L" else S["tdc"]) for v, a in zip(f, alineacion)])
            estilo.append(("LINEBELOW", (0, i), (-1, i), 0.8, LINEA))
    t = Table(data, colWidths=anchos, repeatRows=1)
    t.setStyle(TableStyle(estilo))
    return t

def kpis_tabla(kpis, ancho):
    celdas = []
    for k in kpis:
        celdas.append([Paragraph(str(k.get("etiqueta", "")).upper(), S["kpil"]),
                       Paragraph(menos(k.get("valor", "")), S["kpiv"]),
                       Paragraph(menos(k.get("nota", "")), S["kpin"])])
    filas = [celdas[i:i + 2] + ([[]] if len(celdas[i:i + 2]) == 1 else []) for i in range(0, len(celdas), 2)]
    cw = (ancho - 6) / 2
    t = Table(filas, colWidths=[cw, cw])
    estilo = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 6),
              ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]
    for r in range(len(filas)):
        for cc in range(2):
            if r * 2 + cc < len(celdas):
                estilo += [("BACKGROUND", (cc, r), (cc, r), NIEBLA), ("LINEABOVE", (cc, r), (cc, r), 3, SKY)]
    t.setStyle(TableStyle(estilo + [("ROWBACKGROUNDS", (0, 0), (-1, -1), [None])]))
    return t


# ------------------------------------------------------------------ correlaciones
def mezcla(color, peso):
    """Mezcla un color con blanco: peso 0 = blanco, 1 = color puro."""
    return HexColor("#%02X%02X%02X" % tuple(int(255 + (getattr(color, k) * 255 - 255) * peso) for k in ("red", "green", "blue")))

def correlaciones_bloque(cfg, ancho=None):
    """Tabla compacta: una fila por indicador, hasta 4 variables con su coeficiente de correlación.
    Con un ancho angosto (columna izquierda de un tema con gráfica) usa 2 variables por renglón."""
    ancho = ancho or CW
    filas = cfg.get("filas", [])
    if not filas: return []
    if ancho < 420:   # modo angosto: el indicador va como encabezado y las variables en pares
        nuevas = []
        for f in filas:
            vs = f.get("variables", [])[:4]
            nuevas.append({"_encabezado": f.get("indicador", "")})
            for k in range(0, len(vs), 2): nuevas.append({"indicador": "", "variables": vs[k:k + 2]})
        filas = nuevas
    nvar = max(1, min(4, max(len(f.get("variables", [])) for f in filas if "_encabezado" not in f)))
    w0 = 150 if ancho >= 420 else 0.01; wv = (ancho - w0) / nvar
    data, estilo = [], [("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 6),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 6), ("TOPPADDING", (0, 0), (-1, -1), 4),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]
    for i, f in enumerate(filas):
        if "_encabezado" in f:
            data.append([""] + [Paragraph(menos(f["_encabezado"]), S["corri"])] + [""] * (nvar - 1))
            estilo += [("SPAN", (1, i), (-1, i)), ("BACKGROUND", (1, i), (-1, i), SKYL), ("LINEBELOW", (0, i), (-1, i), 2, white)]
            continue
        fila = [Paragraph(menos(f.get("indicador", "")), S["corri"])] if w0 > 1 else [""]
        for j in range(nvar):
            vs = f.get("variables", [])
            if j >= len(vs):
                fila.append(""); continue
            v = vs[j]; r = v.get("r")
            extra = v.get("rezago")
            nombre = menos(v.get("nombre", "")) + (f" <font color='#5B6670'>· {menos(extra)}</font>" if extra else "")
            if isinstance(r, (int, float)):
                valor = Paragraph(menos(f"{r:+.2f}"), S["corrv"])
                fondo = mezcla(NAVY if r >= 0 else ROJO, min(abs(r), 1) * 0.35)
            else:
                valor = Paragraph(v.get("texto_nd", "n.d."), S["corrnd"])
                fondo = NIEBLA
            fila.append([Paragraph(nombre, S["corrn"]), valor])
            estilo.append(("BACKGROUND", (j + 1, i), (j + 1, i), fondo))
        estilo += [("LINEBELOW", (0, i), (-1, i), 2, white), ("LINEAFTER", (0, i), (-2, i), 2, white),
                   ("BACKGROUND", (0, i), (0, i), SKYL if w0 > 1 else white)]
        data.append(fila)
    t = Table(data, colWidths=[w0] + [wv] * nvar)
    if w0 <= 1: estilo += [("LEFTPADDING", (0, 0), (0, -1), 0), ("RIGHTPADDING", (0, 0), (0, -1), 0)]
    t.setStyle(TableStyle(estilo))
    out = [Paragraph(cfg.get("titulo", "Correlaciones con variables del panorama"), S["cajat"]), Spacer(1, 3), t]
    nota = cfg.get("nota", "Coeficiente de correlación de Pearson.")
    out += [Spacer(1, 3), Paragraph(menos(nota), S["small"])]
    return out

# ------------------------------------------------------------------ gráficas
def fmt_eje(v, dec):
    if abs(v) < 1e-9: v = 0.0
    s = f"{v:.{dec}f}"
    return menos(s if v <= 0 else "+" + s if dec > 0 and abs(v) < 1 else s)

def rango(vals, ceros=True):
    lo, hi = min(vals), max(vals)
    if ceros: lo, hi = min(lo, 0), max(hi, 0)
    if lo == hi: hi = lo + 1
    span = hi - lo
    import math
    paso = 10 ** math.floor(math.log10(span / 4))
    for m in (1, 2, 2.5, 5, 10):
        if span / (paso * m) <= 5: paso *= m; break
    lo = math.floor(lo / paso - 1e-9) * paso; hi = math.ceil(hi / paso + 1e-9) * paso
    if ceros and lo == 0 and min(vals) < 0: lo -= paso
    ticks = []; t = lo
    while t <= hi + paso / 2: ticks.append(round(t, 10)); t += paso
    dec = max(0, -int(math.floor(math.log10(paso)))) if paso < 1 else 0
    return lo, hi, ticks, dec

def grafica(g, ancho):
    tipo = g.get("tipo", "barras_h")
    series = g["series"]
    alto_extra = 26
    titulo = [Paragraph(g.get("titulo", ""), S["gt"])]
    if g.get("unidad"): titulo.append(Paragraph(g["unidad"], S["gu"]))
    if tipo == "barras_h":
        cats = g["categorias"]; n = len(series)
        fila = max(19, 10 + 9 * n)
        etq = g.get("ancho_etiquetas", 66)
        hgt = fila * len(cats) + 34
        d = Drawing(ancho, hgt)
        vals = [v for s in series for v in s["valores"]]
        lo, hi, ticks, dec = rango(vals)
        x0, x1 = etq, ancho - 22
        X = lambda v: x0 + (v - lo) / (hi - lo) * (x1 - x0)
        top = hgt - 4; bot = top - fila * len(cats)
        for t in ticks:
            d.add(Line(X(t), top, X(t), bot, strokeColor=GRIS if t == 0 else LINEA, strokeWidth=1 if t == 0 else 0.6))
            d.add(String(X(t), bot - 9, fmt_eje(t, dec), fontName="R", fontSize=6.5, fillColor=GRIS, textAnchor="middle"))
        for i, cat in enumerate(cats):
            yc = top - i * fila - fila / 2
            ls = str(cat).split("\n")
            for j, ln in enumerate(ls):
                d.add(String(x0 - 5, yc - 2 + ((len(ls) - 1) / 2 - j) * 8, ln, fontName="R", fontSize=7.3,
                             fillColor=TINTA, textAnchor="end"))
            for k, s in enumerate(series):
                v = s["valores"][i]
                yb = yc + (n / 2 - k - 1) * 9 + 1
                a, b = sorted([X(0), X(v)])
                if b - a < 1.2: b = a + 1.2
                d.add(Rect(a, yb, b - a, 7, fillColor=s.get("color") and HexColor(s["color"]) or SERIES[k], strokeColor=None))
                lab = menos(f"{v:+.{max(dec, 2) if dec else dec}f}" if g.get("signo", True) else f"{v}")
                if v < 0: d.add(String(a - 2, yb + 1, lab, fontName="B" if k == 0 else "R", fontSize=6.5, fillColor=TINTA, textAnchor="end"))
                else: d.add(String(b + 2, yb + 1, lab, fontName="B" if k == 0 else "R", fontSize=6.5, fillColor=TINTA))
        ly = bot - 24
    else:
        etqs = g["etiquetas"]; npt = len(etqs)
        hgt = g.get("alto", 120)
        d = Drawing(ancho, hgt + 4)
        vals = [v for s in series for v in s["valores"] if v is not None]
        lo, hi, ticks, dec = rango(vals, ceros=(tipo == "columnas") or min(vals) < 0 < max(vals))
        x0, x1 = 28, ancho - 6
        top, bot = hgt, 34
        Y = lambda v: bot + (v - lo) / (hi - lo) * (top - bot)
        for t in ticks:
            d.add(Line(x0, Y(t), x1, Y(t), strokeColor=GRIS if t == 0 else LINEA, strokeWidth=1 if t == 0 else 0.6))
            d.add(String(x0 - 4, Y(t) - 2.5, fmt_eje(t, dec).replace("+", ""), fontName="R", fontSize=6.5, fillColor=GRIS, textAnchor="end"))
        slot = (x1 - x0) / npt
        cada = max(1, int(round(npt / 8)))
        for i, e in enumerate(etqs):
            if i % cada == 0 or i == npt - 1:
                d.add(String(x0 + slot * (i + 0.5), bot - 10, str(e), fontName="R", fontSize=6.5, fillColor=GRIS, textAnchor="middle"))
        for k, s in enumerate(series):
            col = s.get("color") and HexColor(s["color"]) or SERIES[k]
            if tipo == "columnas":
                ns = len(series); bw = slot * 0.7 / ns
                for i, v in enumerate(s["valores"]):
                    if v is None: continue
                    xb = x0 + slot * i + slot * 0.15 + k * bw
                    a, b = sorted([Y(0), Y(v)])
                    d.add(Rect(xb, a, bw, max(b - a, 0.8), fillColor=col, strokeColor=None))
            else:
                pts = []
                for i, v in enumerate(s["valores"]):
                    if v is not None: pts += [x0 + slot * (i + 0.5), Y(v)]
                d.add(PolyLine(pts, strokeColor=col, strokeWidth=1.8,
                               strokeDashArray=[3, 2] if s.get("punteada") else None))
            # last value label
            ult = [v for v in s["valores"] if v is not None]
            if ult and k == 0:
                i = max(j for j, v in enumerate(s["valores"]) if v is not None)
                d.add(String(x0 + slot * (i + 0.5), Y(ult[-1]) + 4, menos(f"{ult[-1]:.{max(dec, 1)}f}"),
                             fontName="B", fontSize=6.8, fillColor=TINTA, textAnchor="middle"))
        ly = 6
    xl = 4 if tipo != "barras_h" else g.get("ancho_etiquetas", 66)
    for k, s in enumerate(series):
        col = s.get("color") and HexColor(s["color"]) or SERIES[k]
        d.add(Rect(xl, ly, 8, 6, fillColor=col, strokeColor=None))
        d.add(String(xl + 11, ly, s["nombre"], fontName="R", fontSize=7, fillColor=TINTA))
        xl += 22 + pdfmetrics.stringWidth(s["nombre"], "R", 7)
    return titulo + [Spacer(1, 4), d]

# ------------------------------------------------------------------ estilos
S = {}
def crear_estilos():
    S.update(
        body=st("body", alignment=4), bodyg=st("bodyg", font="I", color=GRIS, alignment=4),
        take=st("take", font="B", size=13, lead=16, color=NAVY),
        eyebrow=st("eye", font="B", size=8, lead=10, color=SKY),
        small=st("small", size=7.5, lead=9.5, color=GRIS),
        th=st("th", font="B", size=8, lead=9.5, color=white), thc=st("thc", font="B", size=8, lead=9.5, color=white, alignment=1),
        td=st("td", size=8.5, lead=10), tdc=st("tdc", size=8.5, lead=10, alignment=1),
        grp=st("grp", font="B", size=8.5, lead=10, color=NAVY),
        ind=st("ind", font="B", size=10, lead=13, color=NAVY),
        tema=st("tema", font="B", size=11.5, lead=14, color=NAVY), temasub=st("tsub", size=7.5, lead=9.5, color=GRIS),
        cajat=st("cajat", font="B", size=9, lead=13, color=NAVY),
        kpil=st("kpil", size=6.8, lead=8, color=GRIS), kpiv=st("kpiv", font="B", size=16, lead=19, color=NAVY),
        kpin=st("kpin", size=7.5, lead=9, color=GRIS),
        gt=st("gt", font="B", size=8.8, lead=11, color=NAVY), gu=st("gu", size=7.5, lead=9, color=GRIS),
        corri=st("corri", font="B", size=8.3, lead=10, color=NAVY), corrn=st("corrn", size=7.3, lead=8.8, color=TINTA),
        corrv=st("corrv", font="B", size=11, lead=13, color=NAVY), corrnd=st("corrnd", font="I", size=8.5, lead=13, color=GRIS),
    )

# ------------------------------------------------------------------ armado
def construir(datos, salida):
    registrar_fuentes(); crear_estilos()
    fecha = fecha_larga(datos["fecha"])
    titulo = datos.get("titulo", "Reunión diaria de indicadores")
    etiqueta = datos.get("etiqueta")
    fuente = datos.get("fuente", "Fuente: Valmex.")

    def pagina(c, doc):
        c.saveState()
        c.setFillColor(NAVY); c.rect(0, H - BANDA, W, BANDA, fill=1, stroke=0)
        c.setFillColor(SKY)
        p = c.beginPath(); p.moveTo(W - 70, H); p.lineTo(W - 40, H); p.lineTo(W - 70, H - BANDA); p.lineTo(W - 100, H - BANDA); p.close()
        c.drawPath(p, fill=1, stroke=0)
        dibujar_logo(c, "valmex-horizontal-fondo-navy.svg", M, H - BANDA + 18, 120)
        c.setFillColor(white); c.setFont("B", 14); c.drawRightString(W - 112, H - 28, titulo)
        c.setFillColor(SILVER); c.setFont("R", 10); c.drawRightString(W - 112, H - 44, fecha)
        c.setFillColor(SKY); c.rect(0, H - BANDA - 3, W, 3, fill=1, stroke=0)
        if etiqueta:
            c.setFont("B", 9); tw = c.stringWidth(etiqueta, "B", 9) + 16
            c.setFillColor(AMAR); c.rect(M, H - BANDA - 22, tw, 15, fill=1, stroke=0)
            c.setFillColor(NAVY); c.drawString(M + 8, H - BANDA - 18, etiqueta)
        c.setStrokeColor(SKY); c.setLineWidth(1.2); c.line(M, 46, W - M, 46)
        dibujar_logo(c, "valmex-horizontal-color.svg", M, 24, 78)
        c.setFillColor(GRIS); c.setFont("R", 7.5); c.drawString(M + 92, 30, fuente[:140])
        c.setFillColor(NAVY); c.setFont("B", 9); c.drawRightString(W - M, 30, str(doc.page))
        c.restoreState()

    top_pad = 28 if etiqueta else 10
    frame = Frame(M, 56, CW, H - BANDA - 3 - top_pad - 56, leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    doc = BaseDocTemplate(salida, pagesize=letter, title=f"{titulo} — {fecha}", author="Valmex — Análisis Económico")
    doc.addPageTemplates([PageTemplate(id="p", frames=[frame], onPage=pagina)])

    F = []
    if datos.get("mensaje"):
        F += [Paragraph("MENSAJE DEL DÍA", S["eyebrow"]), Spacer(1, 2),
              Paragraph(menos(datos["mensaje"]), S["take"]), Spacer(1, 9)]

    pubs = datos.get("publicaciones", [])
    if pubs:
        grupos = tuple(i for i, p in enumerate(pubs) if "grupo" in p)
        con_pais = not grupos
        filas = []
        for p in pubs:
            if "grupo" in p: filas.append([p["grupo"]]); continue
            ant = celda(p.get("anterior"))
            if p.get("anterior_nota"): ant += f"<br/><font size=7 color='#5B6670'>({menos(p['anterior_nota'])})</font>"
            obs = p.get("observado")
            sor = p.get("sorpresa") or sorpresa_auto(obs, p.get("estimado"))
            fila = [f"<b>{p['indicador']}</b>" if con_pais else p["indicador"], p.get("periodo", ""),
                    f"<b>{celda(obs)}</b>", celda(p.get("estimado")), ant, f"<b>{celda(sor)}</b>"]
            filas.append(([p.get("pais", "")] if con_pais else []) + fila)
        enc = ["Indicador", "Periodo", "Observado", "Estimado e*/", "Anterior", "Sorpresa"]
        anchos = [176, 52, 62, 66, 92, 84]
        if con_pais: enc = ["País"] + enc; anchos = [42] + [anchos[0] - 6] + [a - 6 for a in anchos[1:]]
        anchos[-1] += CW - sum(anchos)
        alin = (["L", "L"] if con_pais else ["L"]) + ["C"] * 6
        F += [Pleca("Publicaciones del día"), Spacer(1, 4),
              tabla(enc, anchos, filas, grupos, alin, pad=4 if len(pubs) <= 4 else 3)]
        F += [Spacer(1, 4), Paragraph(datos.get("nota_tabla",
              "Sorpresa = observado − estimado e*/, en puntos porcentuales (pp) para tasas y en puntos (pts) para índices."), S["small"])]
        F.append(Spacer(1, 9))

    temas = datos.get("temas", [])
    previo = []   # la pleca de la sección viaja con el primer tema para no quedar sola al pie de página
    if temas:
        previo = [Pleca(datos.get("titulo_lectura", "Lectura del dato" if len(temas) == 1 else "Lectura por tema")),
                  Spacer(1, 6)]
    for t in temas:
        derecha = []
        if t.get("kpis"): derecha += [kpis_tabla(t["kpis"], 190), Spacer(1, 8)]
        if t.get("grafica"): derecha += grafica(t["grafica"], 190)
        lw = CW - 206 if derecha else CW
        izq = []
        if t.get("nombre"):
            izq.append(Paragraph(t["nombre"], S["tema"]))
            if t.get("subtitulo"): izq.append(Paragraph(t["subtitulo"], S["temasub"]))
            izq.append(Spacer(1, 4))
        for ind in t.get("indicadores", []):
            bloque = [Paragraph(menos(ind["titulo"]), S["ind"]), Spacer(1, 2),
                      Paragraph(menos(ind.get("texto", "")), S["body"] if not ind.get("pendiente") else S["bodyg"]), Spacer(1, 7)]
            izq += bloque
        if t.get("interpretacion"):
            izq.append(caja([Paragraph(t["interpretacion"], S["body"] if not t.get("pendiente") else S["bodyg"])], lw))
        corr_izq = bool(derecha and t.get("correlaciones"))
        if corr_izq:   # con columna derecha, la tabla va bajo la interpretación para ahorrar espacio
            izq += [Spacer(1, 8)] + correlaciones_bloque(t["correlaciones"], lw)
        if derecha:
            tb = Table([[izq, derecha]], colWidths=[lw, CW - lw])
            tb.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                    ("RIGHTPADDING", (0, 0), (0, 0), 16), ("RIGHTPADDING", (1, 0), (1, 0), 0),
                                    ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
            F.append(KeepTogether(previo + [tb]))
        else:   # el tema y su tabla de correlaciones se mantienen juntos en la misma página
            corr = ([Spacer(1, 6)] + correlaciones_bloque(t["correlaciones"])) if t.get("correlaciones") else []
            F.append(KeepTogether(previo + izq + corr))
        previo = []
        if t.get("correlaciones") and derecha and not corr_izq:
            F.append(Spacer(1, 6)); F.append(KeepTogether(correlaciones_bloque(t["correlaciones"])))
        F.append(Spacer(1, 10))
    if datos.get("correlaciones"):   # alternativa: una sola tabla para todo el día
        F.append(KeepTogether([Pleca("Correlaciones"), Spacer(1, 6)] + correlaciones_bloque(datos["correlaciones"])))
        F.append(Spacer(1, 14))

    sig = datos.get("siguiente")
    reu = datos.get("reunion")
    hora_txt = (f"Reunión sugerida{(' ' + reu['cuando']) if reu.get('cuando') else ''}: {reu['hora']}") if reu else None
    if sig:
        filas = [[p.get("pais", ""), p["indicador"], p.get("periodo", ""),
                  celda(p.get("anterior")) + (f"<br/><font size=7 color='#5B6670'>({menos(p['anterior_nota'])})</font>" if p.get("anterior_nota") else ""),
                  celda(p.get("estimado")), p.get("hora", "")] for p in sig.get("publicaciones", [])]
        anchos = [42, 226, 56, 80, 70, 58]; anchos[1] += CW - sum(anchos)
        bloque = [Pleca(sig.get("titulo", "Lo que sigue"), hora_txt), Spacer(1, 4),
                  tabla(["País", "Indicador", "Periodo", "Anterior", "Estimado e*/", "Hora CDMX"], anchos, filas,
                        alineacion=["L", "L", "C", "C", "C", "C"], pad=3)]
        if not filas:
            bloque = [Pleca(sig.get("titulo", "Lo que sigue"), hora_txt), Spacer(1, 4), Paragraph(sig.get("nota", "Sin publicaciones."), S["body"])]
        F.append(KeepTogether(bloque)); F.append(Spacer(1, 4))
    if reu and reu.get("nota") and sig:   # la hora va en la pleca de "Lo que sigue"; la nota, en una línea discreta
        F.append(Paragraph(menos(reu["nota"]), S["small"]))
    elif reu:
        F.append(banda(hora_txt, reu.get("nota", "")))
    doc.build(F)
    return salida

def main():
    if len(sys.argv) < 2:
        print(__doc__); sys.exit(1)
    datos = json.load(open(sys.argv[1], encoding="utf-8"))
    salida = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(AQUI), f"reunion-{datos['fecha']}.pdf")
    print("PDF:", construir(datos, salida))

if __name__ == "__main__":
    main()
