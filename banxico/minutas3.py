"""
Análisis de minutas de política monetaria de Banxico.

Comandos:
    python minutas.py                        procesa PDFs + genera gráficas
    python minutas.py descargar --desde 2024 descarga PDFs del sitio de Banxico
    python minutas.py procesar               solo extrae texto y arma la base
    python minutas.py graficas               solo genera las gráficas
    python minutas.py todo --desde 2024      descarga + procesa + gráficas
"""
import argparse
import os
import re
import textwrap
import time
from pathlib import Path
from urllib.parse import urljoin

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Patch, Rectangle
import numpy as np
import pandas as pd
import pymupdf
import requests
from bs4 import BeautifulSoup
from scipy.optimize import linear_sum_assignment
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

# Todas las rutas relativas se resuelven desde la carpeta de este script
BASE = Path(__file__).resolve().parent
os.chdir(BASE)


# ──────────────────────────────────────────────────────────
# CONFIGURACIÓN  (editar aquí para ajustar el análisis)
# ──────────────────────────────────────────────────────────

SECCIONES = [
    "Entorno Externo",
    "Actividad Económica en México",
    "Inflación en México",
    "Entorno Macrofinanciero",
    "Política Monetaria",
]

PESOS = {"todos": 1.0, "mayoria": 0.7, "algunos": 0.4, "uno": 0.2}

UMBRAL_ATRIBUCION = 0.45

# Qué lámina armar:
#   "posturas" -> decisiones y votos, postura por miembro, voz oficial, temas por miembro
#   "consenso" -> decisiones y votos, división de la Junta, consenso por tema, balance de riesgos
PANEL = "posturas"

# SEMILLAS: minutas donde SABES quién es quién (nombre completo por posición del bloque).
# El algoritmo aprende el estilo de cada miembro a partir de aquí; si la semilla está mal,
# todo lo demás hereda el error. Pon al menos una minuta por cada composición de la Junta.
# {126: ["Victoria Rodríguez Ceja", "Galia Borja Gómez", ...]}
POSICIONES_MANUALES = {}

# Textos firmados por cada miembro (discursos, comparecencias, entrevistas, columnas) en .txt.
# Sirven de "huella" adicional, sobre todo para separar a miembros con estilo parecido.
# {"Victoria Rodríguez Ceja": "datos/referencias/rodriguez_ceja/*.txt", ...}
REFERENCIAS = {}

DECAIMIENTO = 0.85   # peso de la historia: <1 da más peso a las reuniones recientes
PESO_FIRMADO = 2.0   # peso de textos con autor conocido (votos disidentes, referencias)
MARGEN_ALTA, MARGEN_MEDIA = 0.04, 0.015   # ventaja sobre el 2.º candidato para cada nivel

TEMAS = {
    "actividad_general":     ["actividad económica", "pib", "igae", "crecimiento económico", "atonía", "debilidad económica"],
    "holgura_brecha":        ["holgura", "brecha del producto", "pib potencial", "capacidad"],
    "consumo":               ["consumo"],
    "inversion":             ["inversión"],
    "exportaciones":         ["exportaciones", "demanda externa", "envíos"],
    "mercado_laboral":       ["mercado laboral", "empleo", "desocupación", "desempleo", "participación laboral", "imss", "salario"],
    "inflacion_servicios":   ["servicios"],
    "inflacion_mercancias":  ["mercancías"],
    "no_subyacente":         ["no subyacente", "agropecuarios", "frutas y verduras", "jitomate", "pecuarios"],
    "energeticos":           ["energéticos", "petróleo", "gasolina", "gas ", "combustibles"],
    "expectativas":          ["expectativas"],
    "balance_riesgos":       ["balance de riesgos", "riesgos al alza", "riesgos a la baja", "riesgo"],
    "tipo_cambio":           ["tipo de cambio", "peso mexicano", "moneda nacional", "cambiari"],
    "fed_diferencial":       ["reserva federal", "fondos federales", "diferencial"],
    "tasas_renta_fija":      ["tasas de interés", "curva de rendimientos", "bonos", "primas"],
    "fiscal_ieps_aranceles": ["ieps", "arancel", "impuesto", "fiscal"],
    "comercio_tmec":         ["t-mec", "comercial", "tensiones comerciales"],
    "geopolitica":           ["medio oriente", "geopolític", "conflicto", "ormuz"],
    "credito":               ["crédito", "financiamiento", "morosidad"],
}


# ──────────────────────────────────────────────────────────
# IDENTIDADES Y CONSTANTES
# ──────────────────────────────────────────────────────────

def miembros(n):
    if n in (106, 107): return ['Rodríguez Ceja', 'Espinosa', 'Heath', 'Borja', 'Mejía']
    if 108 <= n <= 113: return ['Rodríguez Ceja', 'Espinosa', 'Borja', 'Heath', 'Mejía']
    # Respaldo por posición. La gobernadora siempre va primero; el resto es supuesto.
    return ['Rodríguez Ceja', 'Borja', 'Cuadra', 'Heath', 'Mejía']


CORTO = {
    'Victoria Rodríguez Ceja':        'Rodríguez Ceja',
    'Galia Borja Gómez':              'Borja',
    'Irene Espinosa Cantellano':      'Espinosa',
    'Jonathan Ernest Heath Constable':'Heath',
    'Omar Mejía Castelazo':           'Mejía',
    'José Gabriel Cuadra García':     'Cuadra',
}
ORDEN  = ['Heath', 'Borja', 'Espinosa', 'Rodríguez Ceja', 'Mejía', 'Cuadra']
COLOR  = {
    'Heath':         '#B2182B',
    'Borja':         '#E08214',
    'Espinosa':      '#8C6BB1',
    'Rodríguez Ceja':'#2166AC',
    'Mejía':         '#1B7837',
    'Cuadra':        '#35978F',
}
ETQ_TEMAS = {
    'actividad_general': 'Actividad', 'holgura_brecha': 'Holgura / brecha', 'consumo': 'Consumo',
    'inversion': 'Inversión', 'exportaciones': 'Exportaciones', 'mercado_laboral': 'Mercado laboral',
    'inflacion_servicios': 'Inflación servicios', 'inflacion_mercancias': 'Inflación mercancías',
    'no_subyacente': 'No subyacente', 'energeticos': 'Energéticos', 'expectativas': 'Expectativas',
    'balance_riesgos': 'Balance de riesgos', 'tipo_cambio': 'Tipo de cambio',
    'fed_diferencial': 'Fed / diferencial', 'tasas_renta_fija': 'Tasas / renta fija',
    'fiscal_ieps_aranceles': 'IEPS / aranceles', 'comercio_tmec': 'Comercio / T-MEC',
    'geopolitica': 'Geopolítica', 'credito': 'Crédito',
}
MES = ['ene','feb','mar','abr','may','jun','jul','ago','sep','oct','nov','dic']

HAWK = ['cautela','prudencia','persisten','riesgos al alza','sesgado al alza','sesgo al alza',
        'segundo orden','paciencia','contundente','apresura','prematur','tolerancia',
        'credibilidad','insuficiente','astringen','piso','no permite','nulo','estrecho',
        'deterioro','robusta','no ha tenido','no se ha observado','lento descenso']
DOVE = ['atonía','debilidad','precios relativos','transitori','acotad','focalizad',
        'apreciación','recorte','normaliz','margen para','espacio para','una sola vez',
        'mitigar','menores presiones','claramente restrictiva','ajuste fino',
        'desinflacionari','amplia holgura','condiciones de holgura continúan','ausencia de presiones']


# Propuestas explícitas de subir la tasa: pesan más que el tono general
ALZA = ['acoplamiento', 'ciclo de alzas', 'aumentar la tasa', 'incrementar la tasa',
        'incremento en la tasa', 'aumento de la tasa', 'alza en la tasa de referencia', 'endurec']
PESO_ALZA = 3
K_INDICE = 5   # evita que el índice se sature en ±1 con pocas menciones


def indice(t):
    t = t.lower()
    h = sum(t.count(w) for w in HAWK) + PESO_ALZA * sum(t.count(w) for w in ALZA)
    d = sum(t.count(w) for w in DOVE)
    return (h - d) / (h + d + K_INDICE)


def cargar(ruta=None):
    xl = str(ruta) if ruta is not None else str(BASE / 'datos/salida/base_minutas.xlsx')
    m = pd.read_excel(xl, sheet_name='minutas')
    b = pd.read_excel(xl, sheet_name='bloques')
    m.loc[m.minuta == 111, 'fecha_anuncio']   = pd.Timestamp('2024-09-26')
    m.loc[m.minuta == 111, 'disidentes_voto'] = 'Jonathan Ernest Heath Constable'
    m.loc[m.minuta == 114, 'disidentes_voto'] = 'Jonathan Ernest Heath Constable'
    m['etq'] = [f"{MES[d.month - 1]}-{str(d.year)[2:]}" for d in m.fecha_anuncio]
    # Usa la identidad que asignó el algoritmo; solo si falta, cae al orden fijo por posición.
    por_posicion = [miembros(n)[p - 1] if p - 1 < len(miembros(n)) else None
                    for n, p in zip(b.minuta, b.posicion)]
    asignado = b['miembro'].map(lambda s: CORTO.get(s, s) if isinstance(s, str) and s else None)
    b['miembro'] = [a if isinstance(a, str) and a else p for a, p in zip(asignado, por_posicion)]
    return m, b


# ──────────────────────────────────────────────────────────
# DESCARGA
# ──────────────────────────────────────────────────────────

URL_LISTADO = ("https://www.banxico.org.mx/publicaciones-y-prensa/"
               "minutas-de-las-decisiones-de-politica-monetaria/minutas-politica-monetaria-ta.html")
_HEADERS = {"User-Agent": "Mozilla/5.0 (analisis de minutas; uso interno)"}


def _enlaces_pdf(url):
    r = requests.get(url, headers=_HEADERS, timeout=30)
    r.raise_for_status()
    sopa = BeautifulSoup(r.text, "html.parser")
    salida, vistos = [], set()
    for a in sopa.find_all("a", href=True):
        href = a["href"]
        if ".pdf" not in href.lower():
            continue
        url_pdf = urljoin(url, href)
        if url_pdf in vistos:
            continue
        vistos.add(url_pdf)
        fila = a.find_parent("tr") or a.find_parent("li") or a.parent
        salida.append((url_pdf, " ".join(fila.get_text(" ").split()) if fila else ""))
    return salida


def _info_minuta_pdf(contenido):
    with pymupdf.open(stream=contenido, filetype="pdf") as doc:
        texto = doc[0].get_text()
    m = re.search(r"Minuta número (\d+)", texto)
    if not m:
        return None
    anio = re.search(r"anunciada el .*?(\d{4})", texto.replace("\n", " "))
    return int(m.group(1)), int(anio.group(1)) if anio else None


def main_descargar(urls, destino, desde):
    destino.mkdir(parents=True, exist_ok=True)
    existentes = {p.name for p in destino.glob("minuta_*.pdf")}
    nuevas = 0
    for url in urls:
        print("Revisando", url)
        enlaces = _enlaces_pdf(url)
        print(f"  {len(enlaces)} enlaces a PDF encontrados")
        for url_pdf, fila in enlaces:
            anios = [int(a) for a in re.findall(r"\b(20\d{2}|19\d{2})\b", fila)]
            if desde and anios and max(anios) < desde:
                continue
            try:
                r = requests.get(url_pdf, headers=_HEADERS, timeout=60)
                r.raise_for_status()
            except requests.RequestException as e:
                print("  [ERROR]", url_pdf, e)
                continue
            if not r.content.startswith(b"%PDF"):
                print("  [AVISO] La respuesta no es un PDF:", url_pdf)
                continue
            info = _info_minuta_pdf(r.content)
            if not info:
                continue
            numero, anio = info
            if desde and anio and anio < desde:
                continue
            nombre = f"minuta_{numero:03d}.pdf"
            if nombre in existentes:
                continue
            (destino / nombre).write_bytes(r.content)
            existentes.add(nombre)
            nuevas += 1
            print(f"  Guardada {nombre} ({anio})")
            time.sleep(1)
    print(f"Listo: {nuevas} minutas nuevas en {destino.resolve()}")


# ──────────────────────────────────────────────────────────
# PROCESAMIENTO
# ──────────────────────────────────────────────────────────

_MESES_NUM = {m: i for i, m in enumerate(
    ["enero","febrero","marzo","abril","mayo","junio","julio","agosto",
     "septiembre","octubre","noviembre","diciembre"], start=1)}

_RE_CUANT = re.compile(
    r"\b(todos|la mayoría|algunos|uno|otro)\s+(?:(?:también|además|no|ya)\s+)?"
    r"([a-záéíóúñ]+(?:ó|aron|ieron))\b", re.IGNORECASE)
_RE_VERBO = re.compile(r"^(?:[A-ZÁÉÍÓÚ][\w ]{0,25},\s*)?([A-ZÁÉÍÓÚ][a-záéíóúñ]+(?:ó|aron|ieron))\b")
_NORMALIZA = {"todos":"todos","la mayoría":"mayoria","algunos":"algunos","uno":"uno","otro":"uno"}


def _extraer_bloques_pdf(ruta):
    doc = pymupdf.open(ruta)
    salida = []
    for pagina in doc:
        mitad = pagina.rect.width / 2
        bloques = []
        for x0, y0, x1, y1, texto, *_ in pagina.get_text("blocks"):
            t = texto.strip()
            if not t or re.fullmatch(r"\d{1,3}", t):
                continue
            ancho_completo = x0 < mitad - 20 and x1 > mitad + 20
            columna = 0 if (ancho_completo or x0 < mitad) else 1
            bloques.append((columna if not ancho_completo else -1, y0, t))
        bloques.sort(key=lambda b: (b[0] if b[0] >= 0 else 0, b[1]))
        salida.extend(b[2] for b in bloques)
    return salida


def _limpiar(texto):
    texto = re.sub(r"(\w)-\n(\w)", r"\1\2", texto)
    texto = texto.replace("\n", " ").replace("Ɵ", "ti")
    return re.sub(r"\s+", " ", texto).strip()


def _fecha_es(texto):
    m = re.search(r"(\d{1,2}) de (\w+) de (\d{4})", texto or "")
    if not m or m.group(2).lower() not in _MESES_NUM:
        return None
    return pd.Timestamp(int(m.group(3)), _MESES_NUM[m.group(2).lower()], int(m.group(1)))


def _nombre_en_texto(nombre, texto):
    if nombre in texto:
        return True
    return any(p in texto for p in nombre.split() if len(p) >= 5)


def _parsear_minuta(ruta):
    bloques = _extraer_bloques_pdf(ruta)
    completo = _limpiar("\n".join(bloques))
    numero = int(re.search(r"Minuta número (\d+)", completo).group(1))

    m_anexo = re.search(r"\bANEXO\b", completo[completo.find("4. VOTACIÓN"):])
    cuerpo = completo[:completo.find("4. VOTACIÓN") + m_anexo.start()] if m_anexo else completo

    asist = cuerpo[cuerpo.find("Asistentes"):cuerpo.find("Se hace constar")]
    roles = [(m.group(1).strip(), m.group(2)) for m in re.finditer(
        r"•\s*([^,•]+?),\s*(Gobernador|Subgobernador)a?\b", asist)]
    junta = [nombre for nombre, _ in roles]
    gobernador = next((nombre for nombre, rol in roles if rol == "Gobernador"), None)

    ini = cuerpo.find("2. ANÁLISIS Y MOTIVACIÓN")
    fin = cuerpo.find("3. DECISIÓN DE POLÍTICA MONETARIA")
    analisis = cuerpo[ini:fin]
    posiciones, desde = [], 0
    for sec in SECCIONES:
        m = re.search(r"(?<![\w])" + re.escape(sec) + r"(?![\w])", analisis[desde:])
        if m:
            posiciones.append((sec, desde + m.start(), desde + m.end()))
            desde += m.end()
    secciones = {}
    for k, (sec, _, fin_enc) in enumerate(posiciones):
        corte = posiciones[k + 1][1] if k + 1 < len(posiciones) else len(analisis)
        secciones[sec] = analisis[fin_enc:corte].strip()

    pm = secciones.get("Política Monetaria", "")
    partes = re.split(r"(?=\b(?:Un|Otro) miembro\s)", pm)
    individuales = [p.strip() for p in partes[1:]]

    decision = cuerpo[fin:cuerpo.find("4. VOTACIÓN")]
    m_tasa = re.search(r"decidió por (unanimidad|mayoría)\s+(\w+)[^.]*?(\d+\.\d{2})%", decision)
    m5 = re.search(r"\b5\.\s+(?:OPINIONES|VOTOS DISIDENTES)", cuerpo)
    sec5_ini = m5.start() if m5 else None
    votacion  = cuerpo[cuerpo.find("4. VOTACIÓN"): sec5_ini]
    votos_txt = cuerpo[sec5_ini:] if sec5_ini else ""

    disidentes_voto, vistos_voto = [], set()
    if m_tasa and m_tasa.group(1) == "mayoría":
        for frase in re.split(r"(?<=\.)\s+", votacion):
            if "de la decisión" not in frase:
                for n in junta:
                    if _nombre_en_texto(n, frase) and n not in vistos_voto:
                        disidentes_voto.append(n)
                        vistos_voto.add(n)

    disidencias = [{"miembro": n, "tipo": "voto", "texto": ""} for n in disidentes_voto]
    for nombre in junta:
        m = re.search(r"(Voto|Opinión disidente sobre el comunicado)[.:]\s*" + re.escape(nombre), votos_txt)
        if not m:
            continue
        inicio = m.end()
        sig  = re.search(r"(Voto\.|Opinión disidente sobre el comunicado\.)", votos_txt[inicio:])
        text = votos_txt[inicio: inicio + sig.start()] if sig else votos_txt[inicio:]
        text = re.sub(r"Documento publicado.*", "", text).strip()
        tipo = "voto" if m.group(1) == "Voto" else "opinion_comunicado"
        ex   = [x for x in disidencias if x["miembro"] == nombre]
        if ex:
            ex[0]["texto"] = (ex[0]["texto"] + " " + text).strip()
        else:
            disidencias.append({"miembro": nombre, "tipo": tipo, "texto": text})

    return {
        "numero":            numero,
        "archivo":           Path(ruta).name,
        "fecha_anuncio":     _fecha_es(re.search(r"anunciada el ([^)]+?\d{4})", cuerpo).group(1)),
        "fecha_publicacion": _fecha_es((re.search(r"Documento publicado el (.+?\d{4})", completo) or [None, None])[1]),
        "junta":             junta,
        "gobernador":        gobernador,
        "secciones":         secciones,
        "bloques":           individuales,
        "decision_tipo":     m_tasa.group(1) if m_tasa else None,
        "decision_accion":   m_tasa.group(2) if m_tasa else None,
        "tasa":              float(m_tasa.group(3)) if m_tasa else None,
        "decision_texto":    decision.strip(),
        "disidencias":       disidencias,
    }


def _vec_denso(v):
    return np.asarray(v.todense()).ravel() if hasattr(v, "todense") else np.asarray(v).ravel()


def _asignar_identidades(minutas, X, idx, vec):
    """
    Asigna cada bloque de 'Política Monetaria' a un miembro comparándolo contra el
    PERFIL acumulado de cada miembro (todos sus bloques previos + textos firmados),
    no solo contra la minuta anterior. La asignación es uno a uno (húngaro) y se
    restringe a los miembros que asistieron a esa reunión.

    Devuelve:
      identidades[n] = [(nombre_completo | None, confianza), ...] por posición
      detalle[n]     = [{"margen": float, "sims": {corto: sim}}, ...] por posición
    """
    perfiles = {}   # nombre completo -> [suma de vectores, suma de pesos]

    def agregar(nombre, v, w):
        v = _vec_denso(v)
        if nombre in perfiles:
            perfiles[nombre][0] = perfiles[nombre][0] + w * v
            perfiles[nombre][1] += w
        else:
            perfiles[nombre] = [w * v, w]

    # Textos de referencia externos (discursos, etc.)
    for nombre, patron in REFERENCIAS.items():
        archivos = sorted(Path().glob(patron)) if not Path(patron).is_absolute() \
            else sorted(Path(patron).parent.glob(Path(patron).name))
        textos = [_limpiar(a.read_text(encoding="utf-8", errors="ignore")) for a in archivos]
        textos = [t for t in textos if t]
        if textos:
            for v in vec.transform(textos):
                agregar(nombre, v, PESO_FIRMADO)
            print(f"  Referencias de {nombre}: {len(textos)} textos")
        else:
            print(f"[AVISO] No se encontraron textos de referencia para {nombre} en {patron}")

    identidades, detalle = {}, {}
    for d in minutas:
        n, nb = d["numero"], len(d["bloques"])
        filas_n = idx.get(n, [])
        junta = list(d["junta"])

        # 1) La historia pierde peso con el tiempo
        for p in perfiles.values():
            p[0] = p[0] * DECAIMIENTO
            p[1] *= DECAIMIENTO

        # 2) Votos/opiniones disidentes firmados: texto con autor conocido
        firmados = [x for x in d["disidencias"] if x["texto"]]
        if firmados:
            for x, v in zip(firmados, vec.transform([x["texto"] for x in firmados])):
                agregar(x["miembro"], v, PESO_FIRMADO)

        if not nb:
            identidades[n], detalle[n] = [], []
            continue

        Xb = X[filas_n]

        # 3) Semilla manual
        if n in POSICIONES_MANUALES:
            ids = [(nombre, "manual") for nombre in POSICIONES_MANUALES[n]][:nb]
            ids += [(None, "sin datos")] * (nb - len(ids))
            identidades[n] = ids
            detalle[n] = [{"margen": None, "sims": {}} for _ in range(nb)]
            for k, (nombre, _) in enumerate(ids):
                if nombre:
                    agregar(nombre, Xb[k], 1.0)
            continue

        conocidos = [j for j in junta if j in perfiles]
        if not POSICIONES_MANUALES or len(junta) - len(conocidos) > 1:
            # Con más de un miembro sin perfil no se puede atribuir por estilo: solo la
            # gobernadora (posición 1) queda fija; el resto cae al orden por posición.
            gob = d.get("gobernador")
            ids = [(None, "sin datos")] * nb
            if gob in junta:
                ids[0] = (gob, "fija (gobernador/a)")
                agregar(gob, Xb[0], 1.0)
            if POSICIONES_MANUALES and conocidos:
                print(f"[AVISO] Minuta {n}: faltan perfiles de {len(junta) - len(conocidos)} miembros; "
                      f"agrega una semilla en POSICIONES_MANUALES.")
            identidades[n] = ids
            detalle[n] = [{"margen": None, "sims": {}} for _ in range(nb)]
            continue
        if not conocidos:
            print(f"[AVISO] Minuta {n}: ningún miembro tiene perfil todavía. "
                  f"Agrega una semilla en POSICIONES_MANUALES.")
            identidades[n] = [(None, "sin datos")] * nb
            detalle[n] = [{"margen": None, "sims": {}} for _ in range(nb)]
            continue

        # 4) Similitud bloque vs. perfil (miembros sin perfil = 0 → se asignan por descarte)
        C = np.vstack([perfiles[j][0] / perfiles[j][1] for j in conocidos])
        sim_c = cosine_similarity(C, Xb)
        M = np.zeros((len(junta), nb))
        for i, j in enumerate(junta):
            if j in perfiles:
                M[i] = sim_c[conocidos.index(j)]
        nuevos = [j for j in junta if j not in perfiles]

        ids = [(None, "sin datos")] * nb
        det = [{"margen": None, "sims": {}} for _ in range(nb)]

        # Restricción fija: el primer comentario siempre es del/la gobernador(a)
        gob = d.get("gobernador")
        filas_libres, cols_libres = list(range(len(junta))), list(range(nb))
        if gob in junta:
            g = junta.index(gob)
            ids[0] = (gob, "fija (gobernador/a)")
            det[0] = {"margen": None,
                      "sims": {CORTO.get(j, j): round(float(M[i, 0]), 4)
                               for i, j in enumerate(junta) if j in perfiles}}
            filas_libres.remove(g)
            cols_libres.remove(0)
        else:
            print(f"[AVISO] Minuta {n}: no se identificó al gobernador en la lista de asistentes.")

        sub = M[np.ix_(filas_libres, cols_libres)]
        f_sub, c_sub = linear_sum_assignment(-sub)
        for r, c in zip([filas_libres[i] for i in f_sub], [cols_libres[i] for i in c_sub]):
            nombre = junta[r]
            otros = np.array([M[i, c] for i in filas_libres if i != r])
            margen = float(M[r, c] - otros.max()) if len(otros) else 0.0
            if nombre in nuevos:
                nivel = "por descarte (miembro nuevo)" if len(nuevos) == 1 else "baja (varios miembros nuevos)"
            elif margen >= MARGEN_ALTA:
                nivel = "alta"
            elif margen >= MARGEN_MEDIA:
                nivel = "media"
            else:
                nivel = "baja"
            ids[c] = (nombre, nivel)
            det[c] = {"margen": round(margen, 4),
                      "sims": {CORTO.get(j, j): round(float(M[i, c]), 4)
                               for i, j in enumerate(junta) if j in perfiles}}

        # 5) Actualiza perfiles; lo dudoso pesa menos para no contaminar
        for c, (nombre, nivel) in enumerate(ids):
            if nombre:
                agregar(nombre, Xb[c], 0.5 if nivel.startswith("baja") else 1.0)

        identidades[n], detalle[n] = ids, det
    return identidades, detalle


def _dividir_oraciones(texto):
    return [o.strip() for o in re.split(r"(?<=\.)\s+(?=[A-ZÁÉÍÓÚÑ¿])", texto) if len(o.strip()) > 15]


def _clasificar_oraciones(texto):
    filas, previo = [], None
    for o in _dividir_oraciones(texto):
        m = _RE_CUANT.search(o[:160])
        if m:
            cuant, origen = _NORMALIZA[m.group(1).lower()], "explícito"
        else:
            cuant, origen = previo, "heredado"
        revisar = False
        if origen == "heredado" and cuant:
            v = _RE_VERBO.match(o)
            if v:
                plural  = v.group(1).endswith(("aron", "ieron"))
                revisar = plural != (cuant == "algunos") and cuant in ("uno", "algunos")
        filas.append({"oracion": o, "cuantificador": cuant, "origen_cuantificador": origen,
                      "peso": PESOS.get(cuant), "revisar": revisar})
        previo = cuant
    return filas


def _temas_de(oracion):
    t = oracion.lower()
    return ";".join(k for k, palabras in TEMAS.items() if any(p in t for p in palabras))


def main_procesar(carpeta_pdf, carpeta_salida):
    carpeta_salida.mkdir(parents=True, exist_ok=True)
    minutas = []
    for ruta in sorted(carpeta_pdf.glob("*.pdf")):
        try:
            minutas.append(_parsear_minuta(ruta))
        except Exception as e:
            print(f"[AVISO] No se pudo procesar {ruta.name}: {e}")
    minutas.sort(key=lambda d: d["numero"])
    if not minutas:
        raise SystemExit("No se encontraron minutas en " + str(carpeta_pdf))

    todos_bloques = [(d["numero"], i, b) for d in minutas for i, b in enumerate(d["bloques"])]
    vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True)
    X   = vec.fit_transform([b for *_, b in todos_bloques])
    S   = cosine_similarity(X)
    idx = {}
    for k, (n, i, _) in enumerate(todos_bloques):
        idx.setdefault(n, []).append(k)

    identidades, detalle = _asignar_identidades(minutas, X, idx, vec)

    emparejamiento = []
    for da, db in zip(minutas, minutas[1:]):
        na, nb = da["numero"], db["numero"]
        if not idx.get(na) or not idx.get(nb):
            continue
        M = S[np.ix_(idx[na], idx[nb])]
        filas, cols = linear_sum_assignment(-M)
        for r, c in zip(filas, cols):
            emparejamiento.append({
                "minuta_a": na, "minuta_b": nb, "posicion_a": r + 1, "posicion_b": c + 1,
                "misma_posicion": r == c, "similitud": round(M[r, c], 3),
                "cambio_composicion": da["junta"] != db["junta"]})

    validacion = []
    for d in minutas:
        dis = [x for x in d["disidencias"] if x["texto"]]
        if not d["bloques"] or not dis:
            continue
        V = vec.transform([x["texto"] for x in dis] + d["bloques"])
        M = cosine_similarity(V[:len(dis)], V[len(dis):])
        filas, cols = linear_sum_assignment(-M)
        ids_n = identidades.get(d["numero"], [])
        for r, c in zip(filas, cols):
            x = dis[r]
            pos_cadena = next(
                (pos + 1 for pos, (nm, _) in enumerate(ids_n) if nm == x["miembro"]), None)
            pos_asist = d["junta"].index(x["miembro"]) + 1 if x["miembro"] in d["junta"] else None
            validacion.append({
                "minuta": d["numero"], "miembro": x["miembro"], "tipo": x["tipo"],
                "posicion_asignada": int(c) + 1,
                "posicion_segun_cadena": pos_cadena,
                "posicion_segun_orden_asistentes": pos_asist,
                "coincide_cadena": int(c) + 1 == pos_cadena,
                "coincide": int(c) + 1 == pos_asist,
                "similitudes_por_posicion": ", ".join(f"{s:.2f}" for s in M[r])})

    t_minutas, t_bloques, t_afirm = [], [], []
    for d in minutas:
        n     = d["numero"]
        ids_n = identidades.get(n, [])
        t_minutas.append({
            "minuta": n, "fecha_anuncio": d["fecha_anuncio"], "fecha_publicacion": d["fecha_publicacion"],
            "decision": d["decision_accion"], "votacion": d["decision_tipo"], "tasa": d["tasa"],
            "disidentes_voto": "; ".join(x["miembro"] for x in d["disidencias"] if x["tipo"] == "voto"),
            "opiniones_disidentes_comunicado": "; ".join(
                x["miembro"] for x in d["disidencias"] if x["tipo"] == "opinion_comunicado"),
            "junta_orden_asistentes": "; ".join(d["junta"]),
            "n_bloques": len(d["bloques"]),
            "alerta": "" if len(d["bloques"]) == len(d["junta"]) else "N° de bloques distinto al de miembros",
            "archivo": d["archivo"]})

        det_n = detalle.get(n, [])
        for i, blk in enumerate(d["bloques"]):
            miembro, conf = ids_n[i] if i < len(ids_n) else (None, "sin datos")
            det = det_n[i] if i < len(det_n) else {"margen": None, "sims": {}}
            fila = {"minuta": n, "fecha_anuncio": d["fecha_anuncio"], "posicion": i + 1,
                    "miembro": miembro, "confianza": conf, "margen": det["margen"],
                    "palabras": len(blk.split()), "temas": _temas_de(blk), "texto": blk}
            fila.update({f"sim_{k}": v for k, v in det["sims"].items()})
            t_bloques.append(fila)

        oraciones_bloques = [(i, o) for i, blk in enumerate(d["bloques"]) for o in _dividir_oraciones(blk)]
        filas_sec = []
        for sec in SECCIONES:
            if sec == "Política Monetaria":
                continue
            for f in _clasificar_oraciones(d["secciones"].get(sec, "")):
                filas_sec.append({"minuta": n, "fecha_anuncio": d["fecha_anuncio"], "seccion": sec, **f})
        if oraciones_bloques and filas_sec:
            vw   = TfidfVectorizer(ngram_range=(1, 3), sublinear_tf=True)
            V    = vw.fit_transform([f["oracion"] for f in filas_sec] + [o for _, o in oraciones_bloques])
            sims = cosine_similarity(V[:len(filas_sec)], V[len(filas_sec):])
            for k, f in enumerate(filas_sec):
                j = int(sims[k].argmax())
                f["similitud_bloque"] = round(float(sims[k, j]), 3)
                if f["cuantificador"] == "uno" and sims[k, j] >= UMBRAL_ATRIBUCION:
                    pos = oraciones_bloques[j][0]
                    f["posicion_atribuida"] = pos + 1
                    f["miembro_atribuido"]  = ids_n[pos][0] if pos < len(ids_n) else None
        for f in filas_sec:
            f["temas"] = _temas_de(f["oracion"])
        t_afirm.extend(filas_sec)

    df_min = pd.DataFrame(t_minutas)
    df_blo = pd.DataFrame(t_bloques)
    df_afi = pd.DataFrame(t_afirm)
    df_emp = pd.DataFrame(emparejamiento)
    df_val = pd.DataFrame(validacion)

    exp    = df_afi.assign(tema=df_afi["temas"].str.split(";")).explode("tema")
    exp    = exp[exp["tema"].fillna("") != ""]
    df_cons = exp.pivot_table(index="tema", columns="minuta", values="peso",
                              aggfunc="sum", fill_value=0).round(1)

    vw_dist = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)
    t_dist  = []
    for d in minutas:
        dec = d.get("decision_texto", "").strip()
        if not dec or not d["bloques"]:
            continue
        ids_n = identidades.get(d["numero"], [])
        try:
            V    = vw_dist.fit_transform([dec] + d["bloques"])
            sims = cosine_similarity(V[0:1], V[1:])[0]
            for i, sim in enumerate(sims):
                miembro = ids_n[i][0] if i < len(ids_n) else None
                t_dist.append({"minuta": d["numero"], "posicion": i + 1,
                               "miembro": miembro, "sim": round(float(sim), 4)})
        except Exception:
            pass
    pd.DataFrame(t_dist).to_csv(carpeta_salida / "dist_comunicado.csv", index=False, encoding="utf-8-sig")

    with pd.ExcelWriter(carpeta_salida / "base_minutas.xlsx") as xw:
        for nombre, df in [("minutas", df_min), ("bloques", df_blo), ("afirmaciones", df_afi),
                           ("consenso_temas", df_cons), ("emparejamiento", df_emp), ("validacion", df_val)]:
            df.to_excel(xw, sheet_name=nombre, index=(nombre == "consenso_temas"))
    for nombre, df in [("minutas", df_min), ("bloques", df_blo), ("afirmaciones", df_afi),
                       ("emparejamiento", df_emp), ("validacion", df_val)]:
        df.to_csv(carpeta_salida / f"{nombre}.csv", index=False, encoding="utf-8-sig")

    print(f"Minutas procesadas: {len(minutas)} ({minutas[0]['numero']}–{minutas[-1]['numero']})")
    alertas = df_min[df_min["alerta"] != ""]
    if len(alertas):
        print("[REVISAR] Minutas con número de bloques distinto al de miembros:", list(alertas["minuta"]))
    if len(df_blo):
        print("Confianza de la atribución:", df_blo["confianza"].value_counts().to_dict())
        dudosos = df_blo[df_blo["confianza"].astype(str).str.startswith(("baja", "sin datos"))]
        if len(dudosos):
            print("  Bloques a revisar (minuta, posición, miembro):",
                  list(zip(dudosos.minuta, dudosos.posicion, dudosos.miembro.map(lambda s: CORTO.get(s, s)))))
    if len(df_emp):
        ok    = df_emp["misma_posicion"].mean()
        print(f"Emparejamiento entre minutas consecutivas: {ok:.0%} de los bloques quedan en la misma posición")
        rotos = df_emp[~df_emp["misma_posicion"]]
        if len(rotos):
            print("  Pares donde el orden cambia:", sorted(set(zip(rotos.minuta_a, rotos.minuta_b))))
    if len(df_val):
        col   = "coincide_cadena" if "coincide_cadena" in df_val.columns else "coincide"
        label = "(cadena)" if col == "coincide_cadena" else "(orden de asistentes)"
        print(f"Validación con disidentes {label}: {df_val[col].sum()} de {len(df_val)} coinciden")
    atrib = df_afi["miembro_atribuido"].notna().sum() if "miembro_atribuido" in df_afi else 0
    print(f"Oraciones de secciones atribuidas a un miembro: {atrib} de {(df_afi['cuantificador'] == 'uno').sum()} singulares")
    print("Resultados en:", carpeta_salida.resolve())


# ──────────────────────────────────────────────────────────
# GRÁFICAS
# ──────────────────────────────────────────────────────────

plt.rcParams.update({
    'font.family': 'DejaVu Sans', 'font.size': 10,
    'axes.spines.top': False, 'axes.spines.right': False,
})
_GRIS = '#6b6b6b'


def main_graficas(carpeta_salida=None):
    if carpeta_salida is None:
        carpeta_salida = BASE / 'datos/salida'
    carpeta = Path(carpeta_salida)
    destino = carpeta / 'graficas'
    destino.mkdir(parents=True, exist_ok=True)

    m, b = cargar(carpeta / 'base_minutas.xlsx')
    m    = m.sort_values('minuta').reset_index(drop=True)
    FUENTE = f'Fuente: minutas de Banxico ({m.minuta.min()}–{m.minuta.max()}); elaboración propia.'
    x   = np.arange(len(m))
    etq = list(m.etq)
    pos = {n: i for i, n in enumerate(m.minuta)}
    miembros_por_minuta = b.groupby('minuta')['miembro'].apply(set).to_dict()
    todos_miembros = [mb for mb in ORDEN if mb in b['miembro'].values]

    # 1. Votos y tasa
    fig = plt.figure(figsize=(12, 6.2))
    gs  = fig.add_gridspec(2, 1, height_ratios=[1, 1.35], hspace=0.08)
    ax  = fig.add_subplot(gs[0])
    ax.step(x, m.tasa, where='mid', color='#222', lw=2)
    for i, t in enumerate(m.tasa):
        ax.text(i, t + 0.12, f'{t:.2f}', ha='center', fontsize=7.5, color=_GRIS)
    ax.set_ylabel('Tasa objetivo (%)')
    ax.set_xticks([])
    ax.set_xlim(-0.6, len(m) - 0.4)
    ax.set_ylim(6, 12)
    ax.set_title('Banxico: decisiones de política monetaria y votos de la Junta de Gobierno',
                 loc='left', fontsize=13, fontweight='bold')
    ax2 = fig.add_subplot(gs[1])
    filas_voto = ['Rodríguez Ceja', 'Borja', 'Espinosa', 'Cuadra', 'Heath', 'Mejía']
    C = {'may': '#d9d9d9', 'res': '#B2182B', 'lax': '#2166AC', 'op': '#f4a582', 'na': 'white'}
    for i, r in m.iterrows():
        miembros_n = miembros_por_minuta.get(r.minuta, set())
        dis = [CORTO[s.strip()] for s in str(r.disidentes_voto).split(';') if s.strip() in CORTO]
        op  = [CORTO[s.strip()] for s in str(r.opiniones_disidentes_comunicado).split(';') if s.strip() in CORTO]
        for j, f in enumerate(filas_voto):
            if f not in miembros_n:           c = 'na'
            elif f in dis:                    c = 'res' if r.decision == 'reducir' else 'lax'
            elif f in op:                     c = 'op'
            else:                             c = 'may'
            ax2.add_patch(Rectangle((i - 0.45, j - 0.4), 0.9, 0.8, color=C[c],
                                    ec='white' if c != 'na' else '#eee', lw=0.8))
    ax2.set_xlim(-0.6, len(m) - 0.4)
    ax2.set_ylim(len(filas_voto) - 0.5, -0.5)
    ax2.set_yticks(range(len(filas_voto)))
    ax2.set_yticklabels(filas_voto)
    ax2.set_xticks(x)
    ax2.set_xticklabels(etq, rotation=90, fontsize=8.5)
    ax2.spines[:].set_visible(False)
    ax2.tick_params(length=0)
    ax2.legend(handles=[
        Patch(color=C['may'], label='Votó con la mayoría'),
        Patch(color=C['res'], label='Disidente: postura más restrictiva'),
        Patch(color=C['lax'], label='Disidente: postura más laxa'),
        Patch(color=C['op'],  label='Opinión disidente sobre el comunicado')],
        ncol=4, loc='upper center', bbox_to_anchor=(0.5, -0.24), frameon=False, fontsize=8.5)
    fig.text(0.01, -0.075, FUENTE, fontsize=7.5, color=_GRIS)
    fig.savefig(destino / '1_votos_y_tasa.png', dpi=200, bbox_inches='tight')
    plt.close()

    # 2. Espectro de posturas
    b['ind'] = b.texto.map(indice)
    suav     = {mb: b[b.miembro == mb].sort_values('minuta').set_index('minuta').ind.rolling(3, min_periods=1).mean()
                for mb in ORDEN}
    junta_med = b.groupby('minuta').ind.median().rolling(3, min_periods=1).mean()
    fig, axs  = plt.subplots(2, 3, figsize=(13, 6.8), sharex=True, sharey=True)
    for ax, mb in zip(axs.ravel(), ORDEN):
        ax.axhline(0, color='#ccc', lw=0.8)
        ax.plot([pos[n] for n in junta_med.index], junta_med.values,
                color='#999', lw=1.3, ls='--', label='Mediana de la Junta')
        sm = suav[mb]
        ax.plot([pos[n] for n in sm.index], sm.values, color=COLOR[mb], lw=2.6)
        crudo = b[b.miembro == mb].set_index('minuta').ind
        if len(crudo) and crudo.index.max() == m.minuta.max():
            ax.scatter(pos[crudo.index.max()], crudo.loc[crudo.index.max()], s=40,
                       color=COLOR[mb], zorder=6, marker='D')
        for i, r in m.iterrows():
            dis_r = [CORTO[s.strip()] for s in str(r.disidentes_voto).split(';') if s.strip() in CORTO]
            if mb in dis_r and r.minuta in sm.index:
                ax.scatter(i, sm[r.minuta], s=70, facecolor='white', edgecolor=COLOR[mb], lw=2, zorder=5)
        ax.set_title(mb, loc='left', color=COLOR[mb], fontweight='bold')
        ax.set_ylim(-1.05, 1.05)
        ax.set_yticks([-1, 0, 1])
        ax.set_yticklabels(['laxo', '0', 'restrictivo'])
        ax.set_xticks(x[::2])
        ax.set_xticklabels(etq[::2], rotation=90, fontsize=8)
        if 114 in pos:
            ax.axvline(pos[114] - 0.5, color='#eee', lw=6, zorder=0)
    fig.suptitle('Postura de cada miembro según el texto de sus comentarios',
                 x=0.01, ha='left', fontsize=13, fontweight='bold')
    fig.text(0.01, 0.935,
             'Índice preliminar (−1 a +1) basado en diccionario de términos, promedio móvil de 3 reuniones. '
             'Círculos: votó en contra de la mayoría. Línea punteada: mediana de la Junta. '
             'Franja: cambio de composición (feb-25). Rombo: valor de la última reunión sin suavizar.', fontsize=8.5, color=_GRIS)
    fig.tight_layout(rect=(0, 0.02, 1, 0.93))
    fig.text(0.01, -0.01,
             FUENTE + ' Gobernadora = primer comentario; resto de identidades por posición (supuesto).',
             fontsize=7.5, color=_GRIS)
    fig.savefig(destino / '2_espectro_posturas.png', dpi=200, bbox_inches='tight')
    plt.close()

    # 3a. Temas por miembro
    temas_sel = {
        'actividad_general':     'Actividad',
        'holgura_brecha':        'Holgura / brecha',
        'mercado_laboral':       'Mercado laboral',
        'inflacion_servicios':   'Inflación servicios',
        'inflacion_mercancias':  'Inflación mercancías',
        'no_subyacente':         'No subyacente',
        'expectativas':          'Expectativas',
        'energeticos':           'Energéticos',
        'fiscal_ieps_aranceles': 'IEPS / aranceles',
        'tipo_cambio':           'Tipo de cambio',
        'fed_diferencial':       'Fed / diferencial',
        'credito':               'Crédito',
        'geopolitica':           'Geopolítica',
    }
    cur      = b[b.minuta >= 114]
    filas_3a = [mb for mb in ['Heath','Borja','Rodríguez Ceja','Mejía','Cuadra'] if mb in cur.miembro.values]
    M_mat    = np.zeros((len(filas_3a), len(temas_sel)))
    for i, mb in enumerate(filas_3a):
        t_txt = ' '.join(cur[cur.miembro == mb].texto).lower()
        w     = max(1, len(t_txt.split()))
        for j, k in enumerate(temas_sel):
            M_mat[i, j] = 1000 * sum(t_txt.count(p) for p in TEMAS[k]) / w
    denom = np.where(M_mat.mean(0) == 0, 1, M_mat.mean(0))
    R     = M_mat / denom
    L     = np.log2(np.clip(R, 0.25, None))
    fig, ax = plt.subplots(figsize=(12, 4.3))
    ax.imshow(L, cmap='RdBu_r', vmin=-1.2, vmax=1.2, aspect='auto')
    for i in range(R.shape[0]):
        for j in range(R.shape[1]):
            ax.text(j, i, f'{R[i,j]:.1f}×', ha='center', va='center', fontsize=8.5,
                    color='black' if abs(L[i, j]) < 0.8 else 'white')
    ax.set_xticks(range(len(temas_sel)))
    ax.set_xticklabels(temas_sel.values(), rotation=35, ha='right')
    ax.set_yticks(range(len(filas_3a)))
    ax.set_yticklabels(filas_3a)
    ax.spines[:].set_visible(False)
    ax.tick_params(length=0)
    ax.set_title(f'¿De qué habla cada miembro? Énfasis relativo por tema (feb-25 a {m.etq.iloc[-1]})',
                 loc='left', fontsize=13, fontweight='bold', pad=24)
    ax.text(0, 1.03,
            'Menciones por cada mil palabras de sus comentarios individuales, '
            'relativo al promedio de la Junta (1.0× = promedio)',
            transform=ax.transAxes, fontsize=8.5, color=_GRIS)
    fig.text(0.01, -0.2, FUENTE, fontsize=7.5, color=_GRIS)
    fig.savefig(destino / '3a_temas_por_miembro.png', dpi=200, bbox_inches='tight')
    plt.close()

    # 3b. Narrativa 2026
    N = {
        122: {'Rodríguez Ceja':'IEPS y aranceles: impacto acotado; la pausa podría ser más corta',
              'Borja':         'Canales de transmisión responden de forma desigual; vigilar antes de recortar',
              'Cuadra':        'Pausa para evaluar cambios fiscales; efectos serían transitorios',
              'Heath':         '2025 sin avances; pide pausa prolongada, al menos el 1S26',
              'Mejía':         'La pausa robustece el pronóstico; hay espacio para más recortes'},
        123: {'Rodríguez Ceja':'IEPS fue choque de una vez; el recorte normaliza la postura',
              'Borja':         'Tres choques distintos; mantener y recabar evidencia',
              'Cuadra':        'Repunte por frutas y verduras; economía débil: recortar 25 pb',
              'Heath':         'Transmisión débil; pausa al menos en el 1S26',
              'Mejía':         'No reaccionar a la volatilidad; hay margen para otro ajuste'},
        124: {'Rodríguez Ceja':'Holgura se amplía; riesgos acotados; mantener tras el recorte',
              'Borja':         'Choques superpuestos; la postura ya es neutral: mantener',
              'Cuadra':        'Concluye el ciclo; tasa terminal sobre promedios históricos',
              'Heath':         'Piso inflacionario cerca de 4%; margen para recortar casi nulo',
              'Mejía':         '"Ajuste fino", no postura acomodaticia; la restricción sigue'},
        125: {'Rodríguez Ceja':'Determinantes mitigan presiones; mantener "por cierto tiempo"',
              'Borja':         'Servicios, el principal reto; postura robusta y cautela',
              'Cuadra':        'Choques de oferta; "balance delicado"; mantener sin cambio',
              'Heath':         'Paciencia de nueve meses; la holgura no justifica relajar',
              'Mejía':         'No seguir mecánicamente a la Fed; los canales siguen operando'},
        126: {'Rodríguez Ceja':'Economía anclada absorbe choques; mantener "por cierto tiempo"',
              'Borja':         'Pronóstico ajustado al alza; postura robusta ante riesgos',
              'Cuadra':        'No seguir mecánicamente a la Fed; determinantes ya restringen',
              'Heath':         'Servicios y expectativas; la guía debe descartar recortes',
              'Mejía':         'Precios relativos, no inflación generalizada; preservar flexibilidad'},
        127: {'Rodríguez Ceja':'Holgura y desinflación consolidan; próximas reuniones para evaluar recorte puntual',
              'Borja':         'Energéticos y geopolítica elevan riesgos; balance al alza, mantener con cautela',
              'Cuadra':        'Choques transitorios distintos a EE.UU.; podría valorarse recorte si condiciones lo permiten',
              'Heath':         'Tasa real pierde restricción; desacoplamiento del Fed viable solo si inflación cede',
              'Mejía':         'Precios se normalizan; hay elementos para discutir ajuste fino a la baja'},
    }
    cols_3b  = sorted(k for k in N if k >= 122)
    filas_3b = ['Heath', 'Borja', 'Rodríguez Ceja', 'Mejía', 'Cuadra']
    MESES_FULL = ['enero','febrero','marzo','abril','mayo','junio','julio','agosto',
                  'septiembre','octubre','noviembre','diciembre']
    mes_ult  = MESES_FULL[m[m.minuta == cols_3b[-1]].iloc[0].fecha_anuncio.month - 1]
    fig, ax  = plt.subplots(figsize=(2.2 * len(cols_3b) + 0.8, 7.2))
    ax.set_xlim(0, len(cols_3b))
    ax.set_ylim(len(filas_3b), -0.9)
    ax.axis('off')
    for j, n in enumerate(cols_3b):
        r   = m[m.minuta == n].iloc[0]
        dec = {'mantener': 'Mantiene', 'reducir': 'Recorta'}.get(r.decision, r.decision)
        ax.text(j + 0.5, -0.55, f'{r.etq}', ha='center', fontweight='bold', fontsize=11)
        ax.text(j + 0.5, -0.2,  f'{dec} · {r.tasa:.2f}%', ha='center', fontsize=9, color=_GRIS)
        dis = [CORTO[s.strip()] for s in str(r.disidentes_voto).split(';') if s.strip() in CORTO]
        op  = [CORTO[s.strip()] for s in str(r.opiniones_disidentes_comunicado).split(';') if s.strip() in CORTO]
        for i, mb in enumerate(filas_3b):
            fc = '#fbe3e3' if mb in dis else ('#fdebd9' if mb in op else '#f3f3f3')
            ax.add_patch(Rectangle((j + 0.04, i + 0.05), 0.92, 0.9, color=fc, ec='white'))
            ax.add_patch(Rectangle((j + 0.04, i + 0.05), 0.025, 0.9, color=COLOR[mb]))
            ax.text(j + 0.1, i + 0.5, '\n'.join(textwrap.wrap(N[n][mb], 26)), va='center', fontsize=8.6)
            if mb in dis:
                ax.text(j + 0.93, i + 0.15, 'vota en contra',    ha='right', fontsize=7, color='#B2182B', style='italic')
            if mb in op:
                ax.text(j + 0.93, i + 0.15, 'opinión disidente', ha='right', fontsize=7, color='#c26a1b', style='italic')
    for i, mb in enumerate(filas_3b):
        ax.text(-0.03, i + 0.5, mb, ha='right', va='center', fontweight='bold', color=COLOR[mb], fontsize=10)
    ax.set_title(f'La narrativa de cada miembro en 2026 (febrero a {mes_ult})',
                 loc='left', fontsize=13, fontweight='bold', x=-0.12)
    fig.text(0.02, 0.02,
             FUENTE + ' Resúmenes propios de los comentarios individuales. '
             'Gobernadora = primer comentario; resto por posición (supuesto).',
             fontsize=7.5, color=_GRIS)
    fig.savefig(destino / '3b_narrativa_2026.png', dpi=200, bbox_inches='tight')
    plt.close()

    # 3c. Distancia al comunicado
    d_raw = pd.read_csv(carpeta / 'dist_comunicado.csv')
    d_raw['miembro'] = d_raw['miembro'].map(CORTO).fillna(d_raw['miembro'])
    faltan = d_raw['miembro'].isna()
    d_raw.loc[faltan, 'miembro'] = d_raw[faltan].apply(
        lambda r: miembros(int(r.minuta))[int(r.posicion) - 1]
        if int(r.posicion) - 1 < len(miembros(int(r.minuta))) else None,
        axis=1)
    filas_3c = [f for f in todos_miembros if f in set(d_raw.miembro)]
    d_filt   = d_raw[d_raw.minuta >= d_raw.minuta.max() - 8]
    m_etq    = m.set_index('minuta')
    fig, ax  = plt.subplots(figsize=(11, 5))
    xx = {n: i for i, n in enumerate(sorted(d_filt.minuta.unique()))}
    for mb in filas_3c:
        s = d_filt[d_filt.miembro == mb].sort_values('minuta')
        if s.empty:
            continue
        ax.plot([xx[n] for n in s.minuta], s.sim, color=COLOR[mb], lw=2, marker='o')
    ult = sorted([(d_filt[d_filt.miembro == mb].sort_values('minuta').sim.iloc[-1], mb)
                  for mb in filas_3c if not d_filt[d_filt.miembro == mb].empty])
    ys = []
    for v, mb in ult:
        y = v if not ys or v - ys[-1] >= 0.006 else ys[-1] + 0.006
        ys.append(y)
        ax.text(len(xx) - 1 + 0.08, y, mb, color=COLOR[mb], va='center', fontsize=9, fontweight='bold')
    ax.set_xticks(range(len(xx)))
    ax.set_xticklabels([m_etq.etq[n] for n in xx])
    ax.set_xlim(-0.3, len(xx) - 0.2)
    ax.set_ylabel('Similitud con el texto de la decisión')
    ax.set_title('¿Quién se parece más a la voz oficial de la Junta?',
                 loc='left', fontsize=13, fontweight='bold', pad=22)
    ax.text(0, 1.02,
            'Similitud de vocabulario (TF-IDF, 0 a 1) entre el comentario de cada miembro '
            'y el apartado "Decisión de política monetaria"',
            transform=ax.transAxes, fontsize=8.5, color=_GRIS)
    fig.text(0.01, -0.03, FUENTE, fontsize=7.5, color=_GRIS)
    fig.savefig(destino / '3c_distancia_comunicado.png', dpi=200, bbox_inches='tight')
    plt.close()

    # ── Gráficas sin dependencia de identidades ─────────────────────────────
    try:
        af = pd.read_excel(carpeta / 'base_minutas.xlsx', sheet_name='afirmaciones')
    except Exception:
        af = pd.DataFrame(columns=['minuta', 'oracion', 'cuantificador', 'temas'])
    disid = {r.minuta: bool(str(r.disidentes_voto).strip()) and str(r.disidentes_voto) != 'nan'
             for r in m.itertuples()}

    # 4. ¿Qué tan dividida está la Junta?
    fig, ax = plt.subplots(figsize=(12, 5))
    ax.axhline(0, color='#ccc', lw=0.8, zorder=0)
    for i, n in enumerate(m.minuta):
        v = b.loc[b.minuta == n, 'ind'].dropna()
        if v.empty:
            continue
        c = '#f0a8a8' if disid.get(n) else '#d0d0d0'
        ax.plot([i, i], [v.min(), v.max()], color=c, lw=7, solid_capstyle='round', zorder=1)
        ax.scatter([i] * len(v), v, s=26, color='#333', zorder=3, edgecolor='white', lw=0.8)
        ax.scatter(i, v.median(), s=60, marker='_', color='#B2182B' if disid.get(n) else '#555',
                   lw=2.5, zorder=4)
    ax.set_xticks(x)
    ax.set_xticklabels(etq, rotation=90, fontsize=8.5)
    ax.set_xlim(-0.6, len(m) - 0.4)
    ax.set_ylim(-1.05, 1.05)
    ax.set_yticks([-1, 0, 1])
    ax.set_yticklabels(['laxo', '0', 'restrictivo'])
    ax.set_title('¿Qué tan dividida está la Junta?', loc='left', fontsize=13, fontweight='bold', pad=22)
    ax.text(0, 1.02, 'Índice de postura de cada comentario individual (puntos) y rango entre el más laxo '
            'y el más restrictivo (barra). Barra roja: hubo votos disidentes.',
            transform=ax.transAxes, fontsize=8.5, color=_GRIS)
    ax.legend(handles=[Patch(color='#d0d0d0', label='Decisión unánime'),
                       Patch(color='#f0a8a8', label='Con votos disidentes')],
              loc='upper center', bbox_to_anchor=(0.5, -0.2), ncol=2, frameon=False, fontsize=8.5)
    fig.text(0.01, -0.1, FUENTE + ' No requiere identificar a los miembros.', fontsize=7.5, color=_GRIS)
    fig.savefig(destino / '4_division_junta.png', dpi=200, bbox_inches='tight')
    plt.close()

    # 5. ¿En qué coincide la Junta? Consenso por tema en la última minuta
    n_ult = int(m.minuta.max())
    ORD_C = ['todos', 'mayoria', 'algunos', 'uno']
    ETQ_C = {'todos': 'Todos', 'mayoria': 'La mayoría', 'algunos': 'Algunos', 'uno': 'Uno'}
    COL_C = {'todos': '#08306B', 'mayoria': '#2171B5', 'algunos': '#6BAED6', 'uno': '#C6DBEF'}
    a5 = af[(af.minuta == n_ult) & af.cuantificador.isin(ORD_C)].copy()
    a5 = a5.assign(tema=a5.temas.fillna('').astype(str).str.split(';')).explode('tema')
    a5 = a5[a5.tema.isin(ETQ_TEMAS)]
    fig, ax = plt.subplots(figsize=(12, 5.4))
    if a5.empty:
        ax.text(0.5, 0.5, 'Sin afirmaciones clasificadas para la última minuta',
                ha='center', va='center', color=_GRIS, transform=ax.transAxes)
        ax.axis('off')
    else:
        t = a5.pivot_table(index='tema', columns='cuantificador', values='oracion',
                           aggfunc='count', fill_value=0).reindex(columns=ORD_C, fill_value=0)
        t = t[t.sum(1) >= 2]
        t = t.loc[t.sum(1).sort_values(ascending=False).index[:12]]
        p = t.div(t.sum(1), axis=0)
        p = p.loc[(p.todos + p.mayoria).sort_values().index]
        izq = np.zeros(len(p))
        for c in ORD_C:
            ax.barh(range(len(p)), p[c], left=izq, color=COL_C[c], edgecolor='white', lw=1.5,
                    height=0.72, label=ETQ_C[c])
            for k, (l, w) in enumerate(zip(izq, p[c])):
                if w >= 0.12:
                    ax.text(l + w / 2, k, f'{w:.0%}', ha='center', va='center', fontsize=8,
                            color='white' if c in ('todos', 'mayoria') else '#222')
            izq += p[c].values
        for k, tema in enumerate(p.index):
            ax.text(1.01, k, f'n={int(t.loc[tema].sum())}', va='center', fontsize=8, color=_GRIS)
        ax.set_yticks(range(len(p)))
        ax.set_yticklabels([ETQ_TEMAS[k] for k in p.index])
        ax.set_xlim(0, 1)
        ax.set_xticks([0, 0.5, 1])
        ax.set_xticklabels(['0%', '50%', '100%'])
        ax.spines[['left']].set_visible(False)
        ax.tick_params(axis='y', length=0)
        ax.legend(ncol=4, loc='upper center', bbox_to_anchor=(0.5, -0.1), frameon=False, fontsize=8.5)
    etq_ult = m.loc[m.minuta == n_ult, 'etq'].iloc[0]
    ax.set_title(f'¿En qué coincide la Junta? Consenso por tema ({etq_ult})',
                 loc='left', fontsize=13, fontweight='bold', pad=22)
    ax.text(0, 1.02, 'Distribución de las afirmaciones de cada tema según cuántos miembros las sostienen '
            '(secciones de análisis). Arriba: temas con más consenso.',
            transform=ax.transAxes, fontsize=8.5, color=_GRIS)
    fig.text(0.01, -0.06, FUENTE + ' No requiere identificar a los miembros.', fontsize=7.5, color=_GRIS)
    fig.savefig(destino / '5_consenso_temas.png', dpi=200, bbox_inches='tight')
    plt.close()

    # 6. Balance de riesgos para la inflación
    filas6 = []
    for n in m.minuta:
        textos = list(af.loc[af.minuta == n, 'oracion'].dropna().astype(str)) + \
                 list(b.loc[b.minuta == n, 'texto'].dropna().astype(str))
        alza = baja = 0
        for o in (s for tx in textos for s in re.split(r'(?<=\.)\s+', tx)):
            o = o.lower()
            if 'inflaci' in o and ('riesgo' in o or 'sesg' in o):
                alza += o.count('al alza')
                baja += o.count('a la baja')
        filas6.append((n, alza, baja))
    r6 = pd.DataFrame(filas6, columns=['minuta', 'alza', 'baja'])
    fig, ax = plt.subplots(figsize=(12, 5))
    ax.bar(x, r6.alza, color='#B2182B', width=0.7, edgecolor='white', lw=1, label='Riesgos al alza')
    ax.bar(x, -r6.baja, color='#2166AC', width=0.7, edgecolor='white', lw=1, label='Riesgos a la baja')
    ax.plot(x, r6.alza - r6.baja, color='#222', lw=2, marker='o', ms=5, label='Neto (alza − baja)')
    ax.axhline(0, color='#888', lw=0.8)
    ax.set_xticks(x)
    ax.set_xticklabels(etq, rotation=90, fontsize=8.5)
    ax.set_xlim(-0.6, len(m) - 0.4)
    ax.set_ylabel('Menciones en la minuta')
    ax.set_title('Balance de riesgos para la inflación en el texto de la minuta',
                 loc='left', fontsize=13, fontweight='bold', pad=22)
    ax.text(0, 1.02, 'Menciones de riesgos "al alza" y "a la baja" en oraciones que hablan de inflación '
            '(toda la minuta, incluidos comentarios individuales)',
            transform=ax.transAxes, fontsize=8.5, color=_GRIS)
    ax.legend(ncol=3, loc='upper center', bbox_to_anchor=(0.5, -0.2), frameon=False, fontsize=8.5)
    fig.text(0.01, -0.1, FUENTE + ' No requiere identificar a los miembros.', fontsize=7.5, color=_GRIS)
    fig.savefig(destino / '6_balance_riesgos.png', dpi=200, bbox_inches='tight')
    plt.close()

    lamina_resumen(destino, minuta_rango=(int(m.minuta.min()), int(m.minuta.max())))
    print('Gráficas guardadas en', destino.resolve())


def lamina_resumen(destino, minuta_rango=None):
    """Lámina 0: panel 2×2 con las cuatro gráficas principales (16:9, 200 dpi)."""
    from matplotlib.image import imread

    PANELES = {
        "posturas": ("Panel de seguimiento: decisiones, posturas y temas — Junta de Gobierno de Banxico",
                     ['1_votos_y_tasa.png', '2_espectro_posturas.png',
                      '3c_distancia_comunicado.png', '3a_temas_por_miembro.png']),
        "consenso": ("Panel de seguimiento: decisiones, consenso y riesgos — Junta de Gobierno de Banxico",
                     ['1_votos_y_tasa.png', '4_division_junta.png',
                      '5_consenso_temas.png', '6_balance_riesgos.png']),
    }
    TITULO, GRAFICAS = PANELES.get(PANEL, PANELES["posturas"])
    rango  = f" (minutas {minuta_rango[0]}–{minuta_rango[1]})" if minuta_rango else ""
    NOTA   = (
        f"Fuente: minutas de política monetaria de Banxico{rango}; elaboración propia. "
    )

    faltantes = [g for g in GRAFICAS if not (destino / g).exists()]
    if faltantes:
        print(f"[AVISO] Faltan gráficas para la lámina resumen: {faltantes}")
        return

    fig = plt.figure(figsize=(20, 11.25))
    fig.patch.set_facecolor('white')

    # ── Encabezado ──────────────────────────────────────────
    fig.text(0.015, 0.978, 'Lámina 0', fontsize=12, color=_GRIS, va='top', ha='left')
    fig.text(0.015, 0.956, TITULO, fontsize=20, fontweight='bold', va='top', ha='left')

    # ── Cuadrícula 2×2 ──────────────────────────────────────
    gs = fig.add_gridspec(
        2, 2,
        left=0.008, right=0.992,
        top=0.896, bottom=0.052,
        hspace=0.032, wspace=0.012,
    )
    for idx, nombre in enumerate(GRAFICAS):
        fila, col = divmod(idx, 2)
        ax = fig.add_subplot(gs[fila, col])
        img = imread(str(destino / nombre))
        ax.imshow(img, interpolation='lanczos')
        ax.axis('off')

    # ── Nota al pie ─────────────────────────────────────────
    fig.text(0.015, 0.016, NOTA, fontsize=9, color=_GRIS, va='bottom', ha='left')

    out = destino / '00_resumen_bdem.pdf'
    fig.savefig(out, format='pdf', dpi=200, facecolor='white')
    plt.close()
    print('Lámina resumen guardada en', out.resolve())


# ──────────────────────────────────────────────────────────
# PUNTO DE ENTRADA
# ──────────────────────────────────────────────────────────

if __name__ == '__main__':
    ap  = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd')

    p = sub.add_parser('descargar', help='Descarga PDFs del sitio de Banxico')
    p.add_argument('--url',     action='append', help='Página de listado (se puede repetir)')
    p.add_argument('--destino', default=BASE / 'datos/pdf', type=Path)
    p.add_argument('--desde',   type=int, help='Año mínimo')

    p = sub.add_parser('procesar', help='Extrae texto y arma la base de datos')
    p.add_argument('--pdf',    default=BASE / 'datos/pdf',    type=Path)
    p.add_argument('--salida', default=BASE / 'datos/salida', type=Path)

    p = sub.add_parser('graficas', help='Genera las gráficas estáticas')
    p.add_argument('--salida', default=BASE / 'datos/salida', type=Path)

    p = sub.add_parser('todo', help='Descarga + procesa + gráficas')
    p.add_argument('--url',    action='append')
    p.add_argument('--desde',  type=int, help='Año mínimo para la descarga')
    p.add_argument('--pdf',    default=BASE / 'datos/pdf',    type=Path)
    p.add_argument('--salida', default=BASE / 'datos/salida', type=Path)

    args = ap.parse_args()

    if args.cmd == 'descargar':
        main_descargar(args.url or [URL_LISTADO], args.destino, args.desde)
    elif args.cmd == 'procesar':
        main_procesar(args.pdf, args.salida)
    elif args.cmd == 'graficas':
        main_graficas(args.salida)
    elif args.cmd == 'todo':
        main_descargar(args.url or [URL_LISTADO], args.pdf, args.desde)
        main_procesar(args.pdf, args.salida)
        main_graficas(args.salida)
    else:
        # Sin subcomando: procesar + gráficas (PDFs ya en datos/pdf)
        main_procesar(BASE / 'datos/pdf', BASE / 'datos/salida')
        main_graficas(BASE / 'datos/salida')
