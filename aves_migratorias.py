# -*- coding: utf-8 -*-
"""
Aves migratorias que llegan a República Dominicana: mapa animado de estelas.

Flujo:
  1. descargar_gbif(): cuántos registros de la especie y de todas las aves hay por lugar y semana del año,
     contados por GBIF (mapas de densidad, sin clave): entran todos los registros, no una muestra.
     presencia_rd(): reportes de la especie / reportes de todas las aves en RD, por mes.
  2. densidades_semanales(): rejilla semanal (52 semanas) corregida por dónde se observa más.
  3. trayectorias(): partículas que pasan de una semana a la siguiente siguiendo un transporte óptimo
     (Sinkhorn); cada una termina el año donde lo empezó y el video cierra el ciclo.
  4. render_video(): relieve gris (Natural Earth), estelas del color del ave, reloj, tarjeta de la especie,
     presencia en RD por mes, leyenda y créditos; salida MP4 con ffmpeg.

Créditos del mapa: "@elisaurysuárez".
"""
import io, math, os, random, subprocess, time, zipfile, datetime as dt
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage
import cv2
from pyproj import Transformer

# --------------------------------------------------------------------------
# Especies: aves que pasan el invierno (o pasan) por La Española
# nombre en pantalla -> (nombre científico, nombre en inglés)
# --------------------------------------------------------------------------
# nombre en pantalla -> (nombre científico, nombre en inglés, color de las estelas, de dónde sale el color)
# El color es el del ave cuando el ave tiene un color vivo; si es parda, gris o blanco y negro,
# se usa otro color vivo para que las estelas se lean sobre el fondo oscuro.
ESPECIES = {
    # Canoras y de bosque
    "Zorzal de Bicknell": ("Catharus bicknelli", "Bicknell's Thrush", "#FF4F7B", "alterno (el ave es parda)"),
    "Reinita azul": ("Setophaga caerulescens", "Black-throated Blue Warbler", "#3FA9FF", "azul del dorso del macho"),
    "Candelita": ("Setophaga ruticilla", "American Redstart", "#FF7A1A", "naranja de los parches del macho"),
    "Pegapalo": ("Mniotilta varia", "Black-and-white Warbler", "#B6FF3B", "alterno (el ave es blanca y negra)"),
    "Reinita tigrina": ("Setophaga tigrina", "Cape May Warbler", "#FFD21F", "amarillo del pecho"),
    "Reinita galana": ("Setophaga discolor", "Prairie Warbler", "#F5EE30", "amarillo limón del pecho"),
    "Reinita palmar": ("Setophaga palmarum", "Palm Warbler", "#FFB81C", "amarillo de la cola y el pecho"),
    "Pizpita dorada": ("Seiurus aurocapilla", "Ovenbird", "#FF9F2E", "naranja de la corona"),
    "Reinita pechidorada": ("Setophaga americana", "Northern Parula", "#FFCF3A", "amarillo de la garganta"),
    "Cigüita de garganta amarilla": ("Setophaga dominica", "Yellow-throated Warbler", "#FFDD1F", "amarillo de la garganta"),
    "Cigüita coronada": ("Setophaga coronata", "Yellow-rumped Warbler", "#FFE95C", "amarillo de la rabadilla y la corona"),
    "Reinita de capa negra": ("Setophaga striata", "Blackpoll Warbler", "#5CD6FF", "alterno (el ave es blanca y negra)"),
    "Reinita verde de garganta negra": ("Setophaga virens", "Black-throated Green Warbler", "#EAF23A", "amarillo de la cara"),
    "Reinita protonotaria": ("Protonotaria citrea", "Prothonotary Warbler", "#FFC400", "amarillo dorado de la cabeza y el pecho"),
    "Reinita gusanera": ("Helmitheros vermivorum", "Worm-eating Warbler", "#FF8FC0", "alterno (el ave es parda)"),
    "Turpial de Baltimore": ("Icterus galbula", "Baltimore Oriole", "#FF8412", "naranja del pecho del macho"),
    # Playeras
    "Playero pinto": ("Actitis macularius", "Spotted Sandpiper", "#2EE6D6", "alterno (el ave es parda)"),
    "Vuelvepiedras rojizo": ("Arenaria interpres", "Ruddy Turnstone", "#FF6B2C", "rojizo del dorso y naranja de las patas"),
    "Patamarilla menor": ("Tringa flavipes", "Lesser Yellowlegs", "#FFE52E", "amarillo de las patas"),
    "Patamarilla mayor": ("Tringa melanoleuca", "Greater Yellowlegs", "#FFCB1F", "amarillo de las patas"),
    "Playerito menudo": ("Calidris minutilla", "Least Sandpiper", "#B58CFF", "alterno (el ave es parda)"),
    "Chorlito semipalmado": ("Charadrius semipalmatus", "Semipalmated Plover", "#FF9233", "naranja del pico y las patas"),
    "Chorlito gris": ("Pluvialis squatarola", "Black-bellied Plover", "#5CD6FF", "alterno (el ave es gris, blanca y negra)"),
    "Playerito semipalmeado": ("Calidris pusilla", "Semipalmated Sandpiper", "#FF6FAE", "alterno (el ave es parda)"),
    "Playerito blanco": ("Calidris alba", "Sanderling", "#6FF0B0", "alterno (el ave es blanca y gris)"),
    "Playero solitario": ("Tringa solitaria", "Solitary Sandpiper", "#C8FF2E", "alterno (el ave es parda)"),
    "Agujeta piquilarga": ("Limnodromus griseus", "Short-billed Dowitcher", "#FF8A4C", "rojizo del plumaje de cría"),
    "Playerito occidental": ("Calidris mauri", "Western Sandpiper", "#8FA8FF", "alterno (el ave es parda)"),
    # Patos
    "Pato de la Florida": ("Spatula discors", "Blue-winged Teal", "#6EC1FF", "azul celeste del ala"),
    "Pato cuchara norteño": ("Spatula clypeata", "Northern Shoveler", "#2FD18B", "verde de la cabeza del macho"),
    "Porrón bola": ("Aythya affinis", "Lesser Scaup", "#7DB5FF", "azul del pico"),
    "Pato calvo americano": ("Mareca americana", "American Wigeon", "#3BE08A", "verde de la cara del macho"),
    "Pato de collar": ("Aythya collaris", "Ring-necked Duck", "#B58CFF", "brillo morado de la cabeza del macho"),
    # Rapaces
    "Águila pescadora": ("Pandion haliaetus", "Osprey", "#FFC93C", "amarillo de los ojos"),
    "Esmerejón": ("Falco columbarius", "Merlin", "#7FA6FF", "azul grisáceo del dorso del macho"),
    "Halcón peregrino": ("Falco peregrinus", "Peregrine Falcon", "#FFE03D", "amarillo de las patas"),
    # Garzas, gaviotas, martines y golondrinas
    "Garza azulada": ("Ardea herodias", "Great Blue Heron", "#7FA6FF", "azul grisáceo del plumaje"),
    "Martín pescador norteño": ("Megaceryle alcyon", "Belted Kingfisher", "#4F9BFF", "azul del dorso"),
    "Gaviota de Delaware": ("Larus delawarensis", "Ring-billed Gull", "#FFE14D", "amarillo del pico y las patas"),
    "Gaviota argéntea": ("Larus smithsonianus", "American Herring Gull", "#FF9EC4", "rosado de las patas"),
    "Golondrina común": ("Hirundo rustica", "Barn Swallow", "#3F7DFF", "azul metálico del dorso"),
}
# grupos del panel: cuántas especies seguidas de ESPECIES tiene cada uno
_TAMANOS = [("Canoras y de bosque", 16), ("Playeras", 12), ("Patos", 5), ("Rapaces", 3), ("Garzas, gaviotas, martines y golondrinas", 5)]
GRUPOS, _k = {}, 0
for _g, _n in _TAMANOS:
    GRUPOS[_g] = list(ESPECIES)[_k:_k + _n]; _k += _n
COLOR_OTRA = "#FFD21F"
POCOS_RD = 100        # con menos reportes en RD, el gráfico avisa que es aproximado; con menos de 30 no se dibuja


def color_rgb(hexa):
    hexa = hexa.lstrip("#")
    return np.array([int(hexa[i:i + 2], 16) for i in (0, 2, 4)], np.float32) / 255.0


MESES = ["ENE", "FEB", "MAR", "ABR", "MAY", "JUN", "JUL", "AGO", "SEP", "OCT", "NOV", "DIC"]
INICIALES = ["E", "F", "M", "A", "M", "J", "J", "A", "S", "O", "N", "D"]

# Capas de referencia (solo nombres y posiciones; las alturas de los picos se leen del DEM)
CIUDADES = [
    ("Santo Domingo", 18.486, -69.931), ("Santiago", 19.451, -70.697),
    ("Puerto Príncipe", 18.594, -72.307), ("San Juan", 18.466, -66.106),
    ("La Habana", 23.113, -82.366), ("Kingston", 17.997, -76.793),
    ("Nasáu", 25.048, -77.355), ("Miami", 25.762, -80.192),
    ("Atlanta", 33.749, -84.388), ("Washington", 38.907, -77.037),
    ("Nueva York", 40.713, -74.006), ("Boston", 42.360, -71.059),
    ("Montreal", 45.502, -73.567), ("Quebec", 46.813, -71.208),
    ("Toronto", 43.653, -79.383), ("Halifax", 44.649, -63.575),
    ("Chicago", 41.878, -87.630), ("Nueva Orleans", 29.951, -90.072),
    ("Houston", 29.760, -95.370), ("Mérida", 20.967, -89.592),
    ("Ciudad de México", 19.433, -99.133), ("Ciudad de Guatemala", 14.634, -90.507),
    ("Panamá", 8.983, -79.517), ("Caracas", 10.481, -66.904),
    ("Bogotá", 4.711, -74.072), ("San José", 9.928, -84.091),
    ("St. John's", 47.561, -52.713), ("Winnipeg", 49.895, -97.138),
]
PICOS = [
    ("Pico Duarte", 19.0228, -70.9981), ("Pic la Selle", 18.3600, -71.9800),
    ("Pico Turquino", 19.9897, -76.8364), ("Blue Mountain Peak", 18.0460, -76.5790),
    ("Cerro de Punta", 18.1722, -66.5917), ("Mount Washington", 44.2706, -71.3033),
    ("Mont Jacques-Cartier", 48.9875, -65.9478), ("Mount Mitchell", 35.7650, -82.2652),
    ("Mount Marcy", 44.1128, -73.9237), ("Pico de Orizaba", 19.0300, -97.2700),
]
MONTANAS = [
    ("Cordillera Central", 19.00, -70.75), ("Sierra de Bahoruco", 18.15, -71.45),
    ("Sierra Maestra", 20.00, -76.60), ("Montañas Azules", 18.08, -76.60),
    ("Apalaches", 37.50, -80.50), ("Montañas Blancas", 44.25, -71.45),
    ("Adirondacks", 44.10, -74.20), ("Montes Chic-Chocs", 48.95, -66.30),
    ("Sierra Madre Oriental", 23.50, -99.80),
]
MARES = [("OCÉANO ATLÁNTICO", 30.0, -62.0), ("MAR CARIBE", 14.8, -75.0), ("OCÉANO PACÍFICO", 12.0, -95.0),
         ("GOLFO DE MÉXICO", 25.3, -90.5)]



# ==========================================================================
# 1. Datos de GBIF
# ==========================================================================
VERSION = "2026-12-23g"
_SESION = None


def _get(url, params, tries=7, timeout=90):
    """GET con reintentos y espera creciente (2, 4, 8, 16, 30 s...)."""
    import requests
    global _SESION
    if _SESION is None:
        _SESION = requests.Session()
        _SESION.headers["User-Agent"] = "aves-migratorias-colab/1.1"
        ad = requests.adapters.HTTPAdapter(pool_connections=8, pool_maxsize=8)
        _SESION.mount("https://", ad)
    ultimo = ""
    for k in range(tries):
        try:
            r = _SESION.get(url, params=params, timeout=timeout)
            if r.status_code == 200:
                return r.json()
            ultimo = "HTTP %d" % r.status_code
            if r.status_code in (400, 404):
                break
        except Exception as e:
            ultimo = type(e).__name__
        time.sleep(min(30, 2 ** (k + 1)) * (0.75 + 0.5 * random.random()))
    raise RuntimeError("El servidor no respondió: %s (%s)" % (url, ultimo))


def taxon_key(cientifico):
    j = _get("https://api.gbif.org/v1/species/match", {"name": cientifico, "strict": "true"})
    if "usageKey" not in j:
        raise ValueError("GBIF no encontró la especie: " + cientifico)
    return j.get("acceptedUsageKey", j["usageKey"])


def _varint(b, i):
    r = k = 0
    while True:
        x = b[i]; i += 1
        r |= (x & 127) << k; k += 7
        if x < 128:
            return r, i


def _campos(b):
    """Campos (número, valor) de un mensaje protobuf."""
    i = 0
    while i < len(b):
        t, i = _varint(b, i)
        n, w = t >> 3, t & 7
        if w == 0:
            v, i = _varint(b, i)
        elif w == 2:
            l, i = _varint(b, i); v = b[i:i + l]; i += l
        elif w in (1, 5):
            l = 8 if w == 1 else 4; v = b[i:i + l]; i += l
        else:
            raise ValueError("tesela no válida")
        yield n, v


def _celdas_mvt(b):
    """[(x, y, total)] de una tesela de densidad de GBIF (centro de cada cuadrito, de 0 a 1 en la tesela)."""
    def empaquetados(v):
        out, i = [], 0
        while i < len(v):
            x, i = _varint(v, i); out.append(x)
        return out
    zz = lambda n: (n >> 1) ^ -(n & 1)
    sal = []
    for n, capa in _campos(b):
        if n != 3:
            continue
        claves, valores, feats, ext = [], [], [], 4096
        for m, v in _campos(capa):
            if m == 2: feats.append(v)
            elif m == 3: claves.append(bytes(v).decode())
            elif m == 4: valores.append(next((zz(x) if q == 6 else x for q, x in _campos(v) if q in (4, 5, 6)), None))
            elif m == 5: ext = v
        for f in feats:
            c = dict(_campos(f))
            tg = empaquetados(c.get(2, b"")); g = empaquetados(c.get(4, b""))
            total = next((valores[tg[k + 1]] for k in range(0, len(tg), 2) if claves[tg[k]] == "total"), None)
            if not total or len(g) < 3:
                continue
            xs, ys, x, y, i = [], [], 0, 0, 0
            while i < len(g):
                op, rep = g[i] & 7, g[i] >> 3; i += 1
                if op == 7:
                    continue
                for _ in range(rep):
                    x += zz(g[i]); y += zz(g[i + 1]); i += 2; xs.append(x); ys.append(y)
            px, py = (min(xs) + max(xs)) / 2.0 / ext, (min(ys) + max(ys)) / 2.0 / ext
            if 0 <= px < 1 and 0 <= py < 1:       # los de fuera son el margen de la tesela vecina
                sal.append((px, py, total))
    return sal


def _teselas_semana(params, k, z=1):
    """Registros por cuadrito (~0,18 grados) en la semana k (0-51) sobre las Américas: filas (lat, lon, semana, n)."""
    import requests
    d1, d2 = 7 * k + 1, (7 * k + 7 if k < 51 else 366)
    G = 180.0 / 2 ** z
    filas = []
    for x in range(2 ** z):                       # solo el hemisferio occidental
        for y in range(2 ** z):
            ultimo = ""
            for intento in range(6):
                try:
                    r = requests.get("https://api.gbif.org/v2/map/occurrence/adhoc/%d/%d/%d.mvt" % (z, x, y), timeout=120,
                                     params=dict(params, srs="EPSG:4326", bin="square", squareSize=8,
                                                 startDayOfYear="%d,%d" % (d1, d2), endDayOfYear="%d,%d" % (d1, d2)))
                    vacia = r.status_code == 400 and "missing the expected layer" in r.text    # así dice GBIF «sin registros»
                    if r.status_code in (200, 204) or vacia:
                        break
                    ultimo = "HTTP %d" % r.status_code
                except requests.RequestException as e:
                    ultimo = type(e).__name__
                time.sleep(min(30, 2 ** (intento + 1)) * (0.75 + 0.5 * random.random()))
            else:
                raise RuntimeError(ultimo)
            if r.status_code == 200 and r.content:
                filas += [(90 - (y + b) * G, -180 + (x + a) * G, k, n) for a, b, n in _celdas_mvt(r.content)]
    return np.array(filas, np.float64).reshape(-1, 4)


def _descargar_semanas(params, ruta, progreso, texto, hilos=6):
    """Las 52 semanas de una consulta. Se guarda en `ruta` solo si está completa."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    if ruta and os.path.exists(ruta):
        return np.load(ruta)["a"]
    hechas, pend = {}, list(range(52))
    for ronda in range(2):
        falla = []
        with ThreadPoolExecutor(hilos) as ex:
            fut = {ex.submit(_teselas_semana, params, k): k for k in pend}
            for f in as_completed(fut):
                try:
                    hechas[fut[f]] = f.result()
                except Exception as e:
                    falla.append(fut[f]); motivo = e
                if progreso:
                    progreso(len(hechas) / 52.0, "GBIF, %s: %d de 52 semanas" % (texto, len(hechas)))
        pend = falla
        if not pend:
            break
    if pend:
        raise RuntimeError("GBIF no entregó %d de 52 semanas (%s): %s. No se guarda nada incompleto; vuelve a intentarlo."
                           % (len(pend), texto, motivo))
    a = np.concatenate([hechas[k] for k in range(52)])
    if ruta:
        np.savez_compressed(ruta, a=a)
    return a


def descargar_gbif(cientifico, anio_ini=2018, anio_fin=2025, progreso=None, carpeta=None):
    """Registros de la especie y de todas las aves por lugar y semana del año, contados por GBIF.
    El esfuerzo (todas las aves) se guarda aparte: sirve para cualquier especie de los mismos años."""
    prog = progreso or (lambda f, t: None)
    key = taxon_key(cientifico)
    comun = {"hasGeospatialIssue": "false", "occurrenceStatus": "PRESENT", "basisOfRecord": "HUMAN_OBSERVATION",
             "year": "%d,%d" % (anio_ini, anio_fin)}
    if carpeta:
        os.makedirs(carpeta, exist_ok=True)
    ruta = lambda n: os.path.join(carpeta, "%s_%d_%d.npz" % (n, anio_ini, anio_fin)) if carpeta else None
    a = _descargar_semanas(dict(comun, taxonKey=key), ruta("semanas_" + cientifico.replace(" ", "_")),
                           lambda f, t: prog(0.5 * f, t), cientifico)
    e = _descargar_semanas(dict(comun, taxonKey=212), ruta("esfuerzo_aves"),
                           lambda f, t: prog(0.5 + 0.5 * f, t), "todas las aves (dónde se observa)")
    return {"lat": a[:, 0], "lon": a[:, 1], "sem": a[:, 2].astype(int), "n": a[:, 3],
            "esfuerzo": {"lat": e[:, 0], "lon": e[:, 1], "sem": e[:, 2].astype(int), "n": e[:, 3]},
            "taxonKey": key, "cientifico": cientifico, "anios": (anio_ini, anio_fin),
            "consultado": dt.date.today().isoformat()}


def presencia_rd(taxon, anio_ini, anio_fin):
    """Reportes de la especie / reportes de todas las aves en RD, por mes (1 = el mes más alto), y el número de
    reportes de la especie en RD. (None, None) si GBIF no responde o hay menos de 30 reportes."""
    cuentas = []
    try:
        for k in (taxon, 212):
            j = _get("https://api.gbif.org/v1/occurrence/search",
                     {"taxonKey": k, "country": "DO", "year": "%d,%d" % (anio_ini, anio_fin), "limit": 0,
                      "occurrenceStatus": "PRESENT", "basisOfRecord": "HUMAN_OBSERVATION", "facet": "month", "facetLimit": 12})
            c = {int(q["name"]): int(q["count"]) for q in j["facets"][0]["counts"]} if j.get("facets") else {}
            cuentas.append(np.array([c.get(m, 0) for m in range(1, 13)], float))
    except Exception as e:
        print("Sin la presencia en RD por mes:", e)
        return None, None
    n = int(cuentas[0].sum())
    if n < 30:
        return None, None
    r = cuentas[0] / np.maximum(cuentas[1], 1)
    return r / r.max(), n


def limpiar_datos(datos, lon_min=-170.0, lon_max=-20.0):
    """Quita lo que cae fuera de las Américas (aves extraviadas o errores) y en (0, 0)."""
    la, lo = np.asarray(datos["lat"], float), np.asarray(datos["lon"], float)
    ok = np.isfinite(la) & np.isfinite(lo) & (lo >= lon_min) & (lo <= lon_max)
    out = dict(datos)
    for k in ("lat", "lon", "sem", "n"):
        out[k] = np.asarray(datos[k])[ok]
    return out


# ==========================================================================
# 2. Encuadre, proyección y fondo
# ==========================================================================
class Encuadre:
    """Proyección azimutal de áreas iguales de Lambert y lienzo en píxeles."""

    def __init__(self, lon_c, lat_c, alto_km, W=1080, H=1920, dx_km=0.0, dy_km=0.0):
        self.W, self.H = W, H
        self.lon_c, self.lat_c = lon_c, lat_c
        self.alto_m = alto_km * 1000.0
        self.ancho_m = self.alto_m * W / H
        self.dx, self.dy = dx_km * 1000.0, dy_km * 1000.0
        crs = "+proj=laea +lat_0=%f +lon_0=%f +datum=WGS84 +units=m" % (lat_c, lon_c)
        self.fwd = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
        self.inv = Transformer.from_crs(crs, "EPSG:4326", always_xy=True)
        self.m_por_px = self.alto_m / H

    def a_px(self, lon, lat):
        x, y = self.fwd.transform(np.asarray(lon, float), np.asarray(lat, float))
        px = (x - self.dx + self.ancho_m / 2) / self.m_por_px
        py = (self.alto_m / 2 - (y - self.dy)) / self.m_por_px
        return px, py

    def px_a_m(self, px, py):
        x = px * self.m_por_px - self.ancho_m / 2 + self.dx
        y = self.alto_m / 2 - py * self.m_por_px + self.dy
        return x, y

    def px_a_lonlat(self, px, py):
        return self.inv.transform(*self.px_a_m(px, py))


ALTO_VISIBLE_MAX_KM = 6000.0   # alto máximo de la zona del mapa con datos (evita encuadres de medio planeta)


def encuadre_auto(datos, W=1080, H=1920, incluir=((-71.0, 19.0),), margen=0.10):
    """Elige centro y escala a partir de los registros (percentiles 3–97) e incluye RD.

    En vertical el 34 % de abajo queda para la tarjeta y el 9 % de arriba para el título. Si los registros cubren un área
    muy ancha (aves que crían de Alaska a Terranova), el alto se limita a ALTO_VISIBLE_MAX_KM
    y el encuadre se corre para que RD quede siempre dentro; lo que sobra a los lados se corta.
    Sin este límite, un mapa vertical de una especie de cría muy amplia pasaba de 20 000 km de
    alto, se salía del globo y el mapa quedaba vacío ("Ningún registro cae dentro del mapa")."""
    lon, lat = np.asarray(datos["lon"], float), np.asarray(datos["lat"], float)
    # solo cuenta la parte que tiene que ver con RD: Norteamérica al este de las Rocosas y el Caribe. Las aves que
    # también viven en la costa del Pacífico o en Sudamérica movían el mapa lejos de la isla.
    peso = np.asarray(datos["n"], float)
    zona = (lon > -100) & (lat > 8)
    if peso[zona].sum() >= 100:
        lon, lat, peso = lon[zona], lat[zona], peso[zona]

    def cuantiles(v):
        o = np.argsort(v); c = np.cumsum(peso[o]) / peso.sum()
        return np.interp([0.03, 0.97], c, v[o])
    lo1, lo2 = cuantiles(lon); la1, la2 = cuantiles(lat)
    for (x, y) in incluir:
        lo1, lo2 = min(lo1, x), max(lo2, x); la1, la2 = min(la1, y), max(la2, y)
    lon_c, lat_c = (lo1 + lo2) / 2, (la1 + la2) / 2
    e = Encuadre(lon_c, lat_c, 1000, W, H)
    bl = np.linspace(lo1, lo2, 25); bt = np.linspace(la1, la2, 25)
    xs, ys = e.fwd.transform(np.r_[bl, bl, np.full(25, lo1), np.full(25, lo2)],
                             np.r_[np.full(25, la1), np.full(25, la2), bt, bt])
    ancho, alto = (xs.max() - xs.min()), (ys.max() - ys.min())
    xc, yc = (xs.max() + xs.min()) / 2, (ys.max() + ys.min()) / 2
    reserva = 0.34 if H > W else 0.0           # abajo, para la tarjeta
    arriba = 0.09 if H > W else 0.0            # arriba, para el título y el reloj
    izq = 0.0 if H > W else 0.45               # en horizontal, la tarjeta ocupa la izquierda
    ancho_util = W * (1 - izq)
    alto_vis = max(alto, ancho * H / ancho_util) * (1 + 2 * margen)
    alto_vis = min(alto_vis, ALTO_VISIBLE_MAX_KM * 1000.0)
    ancho_vis = alto_vis * ancho_util / H
    # RD (u otro punto de `incluir`) dentro, con un margen del 15 %
    xr, yr = e.fwd.transform([float(p[0]) for p in incluir], [float(p[1]) for p in incluir])
    for a, b in zip(xr, yr):
        mx, my = ancho_vis * 0.35, alto_vis * 0.35
        xc = min(max(xc, a - mx), a + mx)
        yc = min(max(yc, b - my), b + my)
    alto_m = alto_vis / (1 - reserva - arriba)
    dy = yc - alto_m * (reserva - arriba) * 0.5
    return Encuadre(lon_c, lat_c, alto_m / 1000.0, W, H, (xc - alto_m * W / H * izq * 0.5) / 1000.0, dy / 1000.0)


def _ruta_basemap_data():
    import mpl_toolkits.basemap_data as bd
    return list(bd.__path__)[0]


def fondo(enc):
    """Relieve gris con sombreado y mar azul muy oscuro, al estilo del video de ejemplo.
    Sale de Natural Earth Shaded Relief (dominio público, incluido en basemap-data):
    se toma solo el sombreado del relieve y se pinta la tierra en gris."""
    ruta = os.path.join(_ruta_basemap_data(), "shadedrelief.jpg")
    Image.MAX_IMAGE_PIXELS = None
    im = Image.open(ruta)
    w, h = im.size
    py, px = np.mgrid[0:enc.H, 0:enc.W].astype(np.float64)
    lon, lat = enc.px_a_lonlat(px + 0.5, py + 0.5)
    fuera = ~(np.isfinite(lon) & np.isfinite(lat))
    lon = np.where(fuera, 0.0, lon); lat = np.where(fuera, 0.0, lat)
    fx = (lon + 180.0) / 360.0 * w - 0.5
    fy = (90.0 - lat) / 180.0 * h - 0.5
    x0, x1 = int(max(0, np.floor(fx.min()) - 2)), int(min(w, np.ceil(fx.max()) + 3))
    y0, y1 = int(max(0, np.floor(fy.min()) - 2)), int(min(h, np.ceil(fy.max()) + 3))
    sub = np.asarray(im.crop((x0, y0, x1, y1)).convert("RGB"), np.float32) / 255.0
    out = np.zeros((enc.H, enc.W, 3), np.float32)
    for c in range(3):
        out[..., c] = ndimage.map_coordinates(sub[..., c], [fy - y0, fx - x0], order=1, mode="nearest")
    r, g, b = out[..., 0], out[..., 1], out[..., 2]
    agua = np.clip((b - r - 0.10) * 6.0, 0, 1)                 # en el relieve el mar es azul
    agua = ndimage.gaussian_filter(agua, 0.8)
    tierra = 1 - agua
    lum = 0.30 * r + 0.55 * g + 0.15 * b
    # sombreado: diferencia con la media local (quita el color hipsométrico, deja las sombras)
    media = ndimage.gaussian_filter(lum, 6 * enc.W / 1080.0)
    sombra = np.clip((ndimage.gaussian_filter(lum, 0.9 * enc.W / 1080.0) - media) * 1.15, -0.16, 0.16)
    gris = 0.205 + sombra * 0.9 + 0.04 * (lum - 0.55)
    gris_rgb = np.stack([gris * 0.96, gris * 0.99, gris * 1.06], -1)
    # mar: más claro sobre la plataforma (cerca de la costa), muy oscuro en lo profundo
    prof = np.clip((0.80 - lum) * 1.6, 0, 1)
    mar = np.stack([0.045 + 0.05 * (1 - prof), 0.060 + 0.06 * (1 - prof), 0.092 + 0.08 * (1 - prof)], -1)
    agua = np.where(fuera, 1.0, agua); tierra = 1 - agua
    base = gris_rgb * tierra[..., None] + mar * agua[..., None]
    vy = np.linspace(-1, 1, enc.H)[:, None]; vx = np.linspace(-1, 1, enc.W)[None, :]
    vin = 1 - 0.30 * np.clip(vx ** 2 * 0.5 + vy ** 2 * 0.45, 0, 1)
    return np.clip(base * vin[..., None], 0, 1), tierra


def anillos_rd(carpeta):
    """Contorno de República Dominicana (Natural Earth 10 m, dominio público), para resaltarla. [] si no se puede bajar."""
    import requests
    z = os.path.join(carpeta, "ne_10m_admin_0_countries.zip")
    try:
        if not os.path.exists(z):
            r = requests.get("https://naturalearth.s3.amazonaws.com/10m_cultural/ne_10m_admin_0_countries.zip", timeout=120)
            r.raise_for_status()
            with open(z, "wb") as f:
                f.write(r.content)
        import shapefile
        with zipfile.ZipFile(z) as zf:
            b = [n[:-4] for n in zf.namelist() if n.endswith(".shp")][0]
            sf = shapefile.Reader(**{e: io.BytesIO(zf.read(b + "." + e)) for e in ("shp", "shx", "dbf")}, encoding="latin1")
        ia = [f[0] for f in sf.fields[1:]].index("ADM0_A3")
        for rec, shp in zip(sf.iterRecords(), sf.iterShapes()):
            if rec[ia] == "DOM":
                c = list(shp.parts) + [len(shp.points)]
                return [np.array(shp.points[c[k]:c[k + 1]]) for k in range(len(c) - 1)]
    except Exception as e:
        print("Sin el contorno de RD (Natural Earth):", repr(e)[:90])
    return []


def segmentos(enc, tipo="coast", res="i"):
    """Líneas de costa, fronteras o ríos de GSHHG/basemap-data, en píxeles."""
    from mpl_toolkits.basemap import Basemap
    lon, lat = enc.px_a_lonlat(np.array([0, enc.W, 0, enc.W, enc.W / 2, enc.W / 2, 0, enc.W]),
                                np.array([0, 0, enc.H, enc.H, 0, enc.H, enc.H / 2, enc.H / 2]))
    m = Basemap(projection="cyl", llcrnrlon=max(-180, lon.min() - 3), urcrnrlon=min(180, lon.max() + 3),
                llcrnrlat=max(-89, lat.min() - 3), urcrnrlat=min(89, lat.max() + 3), resolution=res)
    if tipo == "coast":
        segs = m.coastsegs
    elif tipo == "countries":
        segs, _ = m._readboundarydata("countries")
    elif tipo == "rivers":
        segs, _ = m._readboundarydata("rivers")
    else:
        raise ValueError(tipo)
    out = []
    for s in segs:
        a = np.asarray(s)
        if len(a) < 2:
            continue
        px, py = enc.a_px(a[:, 0], a[:, 1])
        out.append(np.c_[px, py])
    return out


# ==========================================================================
# 3. Densidad semanal y trayectorias
# ==========================================================================
def densidades_semanales(datos, enc, celda_px=None, sigma_celdas=1.0, tierra=None,
                         semanas_suavizado=(1, 2, 3, 2, 1), corregir=True):
    """Rejilla de densidad (52, ny, nx), normalizada por semana (cada semana suma 1). Con `corregir`, cada celda se
    divide entre los reportes de todas las aves en esas semanas: sin eso, Estados Unidos brilla más que el Caribe
    solo porque allí hay muchísimos más observadores."""
    s_ = min(enc.W, enc.H) / 1080.0
    celda_px = celda_px or max(6, int(round(20 * s_)))
    pad = 6
    nx = int(math.ceil(enc.W / celda_px)) + 2 * pad
    ny = int(math.ceil(enc.H / celda_px)) + 2 * pad
    w = np.array(semanas_suavizado, float); r = len(w) // 2

    def rejilla(d):
        px, py = enc.a_px(d["lon"], d["lat"])
        ok = np.isfinite(px) & np.isfinite(py)
        ix = np.floor(px[ok] / celda_px).astype(int) + pad; iy = np.floor(py[ok] / celda_px).astype(int) + pad
        v = (ix >= 0) & (ix < nx) & (iy >= 0) & (iy < ny)
        A = np.zeros((52, ny, nx))
        np.add.at(A, (d["sem"][ok][v], iy[v], ix[v]), d["n"][ok][v])
        conteo = A.sum(axis=(1, 2))
        At = sum(wk * np.roll(A, k - r, axis=0) for k, wk in enumerate(w)) / w.sum()
        return np.stack([ndimage.gaussian_filter(q, sigma_celdas) for q in At]), conteo

    Dt, conteo = rejilla(datos)
    t = np.ones((ny, nx))
    if tierra is not None:                           # parte de tierra de cada celda; las islas pequeñas cuentan
        g = np.zeros(((ny - 2 * pad) * celda_px, (nx - 2 * pad) * celda_px)); g[:enc.H, :enc.W] = tierra
        t[pad:-pad, pad:-pad] = g.reshape(ny - 2 * pad, celda_px, nx - 2 * pad, celda_px).mean(axis=(1, 3))
    if corregir and datos.get("esfuerzo") is not None:
        E, _ = rejilla(datos["esfuerzo"])
        # E0: esfuerzo típico donde vive la especie; evita que un ave suelta en un sitio casi sin visitas domine
        usadas = Dt.sum(0) > Dt.sum(0).max() * 1e-3
        E0 = 0.25 * np.median(E.mean(0)[usadas])
        Dt = Dt / (E + E0)
    Dt = Dt * np.clip(t * 1.5, 0.04, 1)[None]
    # lo que queda detrás de la tarjeta no se ve: esas celdas no cuentan, para que las aves que pasan el invierno
    # más al sur no dejen el mapa vacío justo cuando otras están en RD
    if enc.H > enc.W:
        tapa = int((_medidas_tarjeta(enc.W, enc.H)[4] - 40 * s_) / celda_px) + pad
        Dt[:, tapa:, :] = 0
    else:
        g = zona_grafico(enc.W, enc.H)
        Dt[:, :, :int((g[0] + g[2]) / celda_px) + pad] = 0
    suma = Dt.sum(axis=(1, 2))
    llenas = np.flatnonzero(suma > 0)
    if len(llenas) == 0:
        raise ValueError("Ningún registro cae dentro del mapa (%d celdas; centro del mapa %.1f, %.1f). "
                         "Prueba otros años u otra especie." % (len(datos["lat"]), enc.lat_c, enc.lon_c))
    Dt[llenas] /= suma[llenas][:, None, None]
    # quita las celdas más débiles hasta el 3 % del total (registros sueltos lejos del área)
    for s in llenas:
        v = np.sort(Dt[s].ravel()); corte = v[np.searchsorted(np.cumsum(v), 0.03)]
        Dt[s][Dt[s] < corte] = 0
    # semanas sin registros: mezcla de la semana con datos anterior y la siguiente (en ciclo)
    vacias = [k for k in range(52) if suma[k] <= 0]
    for k in vacias:
        ant = max((j for j in llenas if j < k), default=llenas[-1])
        sig = min((j for j in llenas if j > k), default=llenas[0])
        d_ant, d_sig = (k - ant) % 52 or 52, (sig - k) % 52 or 52
        f = d_ant / float(d_ant + d_sig)
        Dt[k] = (1 - f) * Dt[ant] + f * Dt[sig]
    Dt /= np.maximum(Dt.sum(axis=(1, 2), keepdims=True), 1e-12)
    return {"D": Dt, "celda": celda_px, "pad": pad, "nx": nx, "s": s_, "conteo": conteo, "semanas_rellenas": vacias}


def _lse(X, axis):
    m = X.max(axis=axis, keepdims=True)
    return (m + np.log(np.exp(X - m).sum(axis=axis, keepdims=True))).squeeze(axis)


def _sinkhorn(a, b, C, eps, iters=80):
    """Transporte óptimo entrópico en dominio logarítmico (float32 para ir rápido)."""
    loga, logb = np.log(a + 1e-30).astype(np.float32), np.log(b + 1e-30).astype(np.float32)
    f = np.zeros(len(a), np.float32); g = np.zeros(len(b), np.float32)
    M = (-C / eps).astype(np.float32)
    for _ in range(iters):
        f = loga - _lse(M + g[None, :], 1)
        g = logb - _lse(M + f[:, None], 0)
    return np.exp(M + f[:, None] + g[None, :]).astype(np.float64)


def _a_zona(p, centro, zona):
    """Acerca al centro de su celda los puntos que caen fuera de `zona` y, si no basta, los lleva a su píxel más cercano."""
    def fuera(q):
        x = np.clip((q[:, 0]).astype(int), 0, zona["m"].shape[1] - 1); y = np.clip((q[:, 1]).astype(int), 0, zona["m"].shape[0] - 1)
        cuadro = (q[:, 0] >= 0) & (q[:, 0] < zona["m"].shape[1]) & (q[:, 1] >= 0) & (q[:, 1] < zona["m"].shape[0])
        return ~zona["m"][y, x] & cuadro, y, x      # fuera del cuadro no hay máscara: se dejan donde están
    p = p.copy()
    d = p - centro
    for k in (0.6, 0.3, 0.0):
        f, y, x = fuera(p)
        if not f.any():
            return p
        p[f] = centro[f] + d[f] * k
    f, y, x = fuera(p)
    p[f] = np.c_[zona["ix"][y[f], x[f]] + 0.5, zona["iy"][y[f], x[f]] + 0.5]
    return p


def trayectorias(dens, n=6000, semana_ini=30, max_celdas=700, eps=0.004, semilla=2, progreso=None, zona_px=None):
    """Posiciones (53, n, 2) en píxeles del cuadro, una por semana (transporte óptimo entre semanas).
    Cada ave se sortea con la condición de volver a su celda de partida: pos[52] == pos[0] y el video cierra el ciclo.
    `zona_px`: máscara de tierra; las aves paran en tierra y cruzan el mar entre una semana y otra."""
    rng = np.random.default_rng(semilla)
    D, c, nx = dens["D"], dens["celda"], dens["nx"]
    escala = 1000.0 / c * dens["s"]
    zona = None
    if zona_px is not None:
        iy, ix = ndimage.distance_transform_edt(~zona_px, return_distances=False, return_indices=True)
        zona = {"m": zona_px, "iy": iy, "ix": ix}

    def soporte(s):
        v = D[s].ravel(); idx = np.flatnonzero(v > 0)
        if len(idx) > max_celdas:
            idx = np.sort(idx[np.argsort(v[idx])[::-1][:max_celdas]])
        p = v[idx] / v[idx].sum()
        yy, xx = np.divmod(idx, nx)
        return p, np.c_[xx, yy].astype(float)

    semanas = [(semana_ini + k) % 52 for k in range(53)]
    sop = [soporte(s) for s in semanas]
    def limpia(m):
        m[m < 1e-15] = 0                                 # los números diminutos frenan mucho las multiplicaciones
        return m

    # matrices de paso de una semana a la siguiente
    P = []
    for k in range(52):
        (pa, xa), (pb, xb) = sop[k], sop[k + 1]
        d2 = ((xa[:, None, :] - xb[None, :, :]) ** 2).sum(-1) / escala ** 2
        M = _sinkhorn(pa, pb, d2, eps)
        P.append(limpia((M / np.maximum(M.sum(1, keepdims=True), 1e-300)).astype(np.float32)))
        if progreso and k % 4 == 0:
            progreso((k + 1) / 52.0)
    # Cada ave debe volver a su celda x0 en la semana 52. V[k][x, x0] mide lo probable que es lograrlo desde x en la
    # semana k. Exigirlo cambia un poco el reparto de las semanas intermedias; phi[k] lo corrige por iteraciones
    # hasta que cada semana vuelve a tener su densidad.
    p0 = sop[0][0].astype(np.float32)
    phi = [np.ones(len(q[0]), np.float32) for q in sop]
    V = [None] * 53

    def atras():
        V[52] = np.eye(len(p0), dtype=np.float32)
        for k in range(51, -1, -1):
            v = P[k] @ (phi[k + 1][:, None] * V[k + 1])
            V[k] = limpia(v / np.maximum(v.max(0, keepdims=True), 1e-30))

    def adelante(corrige):
        """Reparto de cada semana con las condiciones puestas; devuelve su diferencia media con la densidad (0 a 1)."""
        A = np.eye(len(p0), dtype=np.float32)            # A[x0, x]: aves que salieron de x0 y van por x
        dif = 0.0
        for k in range(1, 52):
            A = (A @ P[k - 1]) * phi[k]
            q = A * V[k].T
            q = p0 @ (q / np.maximum(q.sum(1, keepdims=True), 1e-30))
            dif += 0.5 * np.abs(q - sop[k][0]).sum() / 51
            if corrige:
                r = np.clip(sop[k][0] / np.maximum(q, 1e-9), 0.05, 20).astype(np.float32)
                phi[k] = phi[k] * r / (phi[k] * r).max()
                A *= r
            A = limpia(A / np.maximum(A.max(1, keepdims=True), 1e-30))
        return dif

    # no siempre mejora en cada vuelta (hay grupos de sitios sin paso entre ellos): se guarda la mejor
    mejor = (np.inf, None)
    for vuelta in range(5):
        atras()
        dif = adelante(False)
        if dif < mejor[0]:
            mejor = (dif, [q.copy() for q in phi])
        if vuelta < 4:
            adelante(True)
    phi = mejor[1]
    atras()
    cel0 = rng.choice(len(p0), size=n, p=sop[0][0])
    cel = cel0.copy()
    off = np.clip(rng.normal(0, 0.40, size=(n, 2)), -1.0, 1.0)
    vaiven = rng.uniform(0, 2 * math.pi, size=(n, 2))        # para que las que van juntas no dibujen líneas paralelas
    pos = np.zeros((53, n, 2), np.float32)
    org = np.array([-dens["pad"] * c, -dens["pad"] * c], float)

    def poner(k, cel):
        centro = (sop[k][1][cel] + 0.5) * c + org
        q = centro + (off + 0.3 * np.sin(2 * math.pi * k / 52 * np.array([5, 7]) + vaiven)) * c
        return _a_zona(q, centro, zona) if zona else q

    pos[0] = poner(0, cel)
    for k in range(51):
        w = P[k][cel] * phi[k + 1] * V[k + 1][:, cel0].T
        cdf = np.cumsum(w, axis=1, dtype=np.float64)
        u = rng.random(n)[:, None] * cdf[:, -1:]
        cel = np.minimum((cdf <= u).sum(1), w.shape[1] - 1)
        pos[k + 1] = poner(k + 1, cel)
    pos[52] = pos[0]
    return {"pos": pos, "semanas": semanas, "diferencia": float(mejor[0])}


def _curva(p0, p1, p2, p3, t):
    """Curva suave de p1 a p2 que nunca se pasa de largo (Hermite monótona en cada eje): con Catmull-Rom, las aves
    que hacían un salto largo en una semana seguían de largo sobre el mar y volvían."""
    a, b, c = p1 - p0, p2 - p1, p3 - p2

    def pendiente(u, v):
        return np.where(u * v > 0, 2 * u * v / np.where(np.abs(u + v) < 1e-9, 1, u + v), 0)
    m1, m2 = pendiente(a, b), pendiente(b, c)
    t = np.asarray(t); t2, t3 = t * t, t * t * t
    return (2 * t3 - 3 * t2 + 1) * p1 + (t3 - 2 * t2 + t) * m1 + (3 * t2 - 2 * t3) * p2 + (t3 - t2) * m2


def posicion_en(tray, s, fase, desfase=0.0, amp=2.0):
    """Posición en el tiempo s (semanas). Es cíclica: s y s + 52 dan lo mismo. `desfase`: semanas de adelanto de cada
    ave, para que no salgan y lleguen todas a la vez."""
    P = tray["pos"]; n = P.shape[1]
    u = (s + np.broadcast_to(np.asarray(desfase, float), (n,))) % 52.0
    i = np.floor(u).astype(int) % 52; t = (u - np.floor(u))[:, None]
    k = np.arange(n)
    xy = _curva(P[(i - 1) % 52, k], P[i, k], P[(i + 1) % 52, k], P[(i + 2) % 52, k], t)
    w = 2 * math.pi / 52.0 * (s % 52.0)
    return xy + amp * np.c_[np.sin(52 * w + fase[:, 0]), np.cos(42 * w + fase[:, 1])]


# ==========================================================================
# 4. Dibujo
# ==========================================================================
def _fuente(dir_fuentes, peso, tam):
    nombres = {"black": ["Montserrat-ExtraBold.ttf", "Montserrat-Bold.ttf", "FiraSans-Bold.ttf", "FiraSans-Medium.ttf"],
               "bold": ["Montserrat-Bold.ttf", "FiraSans-Bold.ttf", "FiraSans-Medium.ttf"],
               "semibold": ["Montserrat-SemiBold.ttf", "FiraSans-Medium.ttf"],
               "medium": ["Montserrat-Medium.ttf", "FiraSans-Medium.ttf"],
               "regular": ["Montserrat-Regular.ttf", "FiraSans-Regular.ttf"],
               "light": ["Montserrat-Light.ttf", "FiraSans-Light.ttf"],
               "italic": ["Montserrat-Italic.ttf", "FiraSans-Italic.ttf", "FiraSans-Regular.ttf"]}
    for n in nombres.get(peso, []) + ["Montserrat-Regular.ttf", "FiraSans-Regular.ttf", "FiraSans-Medium.ttf"]:
        if os.path.exists(os.path.join(dir_fuentes, n)):
            return ImageFont.truetype(os.path.join(dir_fuentes, n), tam)
    return ImageFont.load_default(size=tam)


def _texto_sombra(dr, xy, txt, f, fill=(255, 255, 255, 235), sombra=(0, 0, 0, 170), anchor="la", r=2):
    x, y = xy
    for dx in (-r, 0, r):
        for dy in (-r, 0, r):
            if dx or dy:
                dr.text((x + dx, y + dy), txt, font=f, fill=sombra, anchor=anchor)
    dr.text((x, y), txt, font=f, fill=fill, anchor=anchor)


def _medidas_tarjeta(W, H):
    s = min(W, H) / 1080.0
    pw = int(min(0.41 * W, 0.30 * H / 0.75))
    ph = int(pw * 0.75)
    y_cient = int(H - 255 * s)
    fy = y_cient - int(14 * s) - ph
    y0 = fy - int(70 * s)
    return s, pw, ph, fy, y0, y_cient


def zona_grafico(W, H):
    """Rectángulo (x, y, ancho, alto) del gráfico de presencia en RD, a la derecha de la foto."""
    s, pw, ph, fy, _, _ = _medidas_tarjeta(W, H)
    x = int(36 * s) + pw + int(30 * s)
    return x, fy, (W - int(36 * s) - x) if H > W else int(430 * s), ph


def _sombra_paneles(W, H):
    """Oscurece suavemente la zona del título y la de la tarjeta: ahí el relieve y las estelas estorban al texto."""
    s, pw, ph, fy, y0, _ = _medidas_tarjeta(W, H)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    suave = lambda t: np.clip(t, 0, 1) ** 2 * (3 - 2 * np.clip(t, 0, 1))
    if H > W:
        a = 0.93 * suave((yy - (y0 - 70 * s)) / (90 * s))
        a = np.maximum(a, 0.80 * suave((250 * s - yy) / (130 * s)))
        a = np.maximum(a, 0.62 * suave((400 * s - yy) / (90 * s)) * suave((330 * s - xx) / (120 * s)))
    else:
        gx, _, gw, _ = zona_grafico(W, H)
        a = 0.93 * suave((gx + gw + 100 * s - xx) / (150 * s))
        a = np.maximum(a, 0.75 * suave((yy - (H - 90 * s)) / (40 * s)))
    im = np.zeros((H, W, 4), np.uint8); im[..., :3] = (8, 13, 22); im[..., 3] = (a * 255).astype(np.uint8)
    return Image.fromarray(im, "RGBA")


def capa_estatica(enc, opciones, info):
    """RGBA con líneas de referencia, etiquetas, tarjeta, leyenda y créditos."""
    W, H = enc.W, enc.H
    F = opciones["dir_fuentes"]
    s, pw, ph, fy, y0, y_cient = _medidas_tarjeta(W, H)
    x_t = int(36 * s)
    capa = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    lin = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dl = ImageDraw.Draw(lin)
    if opciones.get("costas", True):
        for a in segmentos(enc, "coast"):
            dl.line([tuple(p) for p in a], fill=(150, 160, 175, 60), width=max(1, int(1.0 * s)))
    if opciones.get("fronteras", True):
        for a in segmentos(enc, "countries"):
            dl.line([tuple(p) for p in a], fill=(150, 160, 175, 40), width=1)
    if opciones.get("rios", False):
        for a in segmentos(enc, "rivers"):
            dl.line([tuple(p) for p in a], fill=(110, 150, 200, 85), width=max(1, int(1.3 * s)))
    c = tuple(int(v * 255) for v in info.get("color", color_rgb(COLOR_OTRA)))
    for a in info.get("rd", []):                 # República Dominicana resaltada
        x, y = enc.a_px(a[:, 0], a[:, 1])
        dl.line(list(zip(x, y)), fill=(255, 255, 255, 230), width=max(2, int(2.0 * s)), joint="curve")
    capa = Image.alpha_composite(Image.alpha_composite(capa, lin), _sombra_paneles(W, H))
    dr = ImageDraw.Draw(capa)
    ocupado = []
    zona_tarjeta = y0 - 10 * s if H > W else H - 60 * s

    def dentro(px, py, margen=40):
        if not (margen < px < W - margen and 40 * s < py < zona_tarjeta - 20):
            return False
        if px < 320 * s and py < 430 * s:          # estación y reloj
            return False
        if H > W and py < 200 * s:                 # título
            return False
        gx, _, gw, _ = zona_grafico(W, H)
        if H <= W and px < gx + gw + 60 * s:   # tarjeta en horizontal
            return False
        return True

    def libre(caja):
        a0, b0, a1, b1 = caja
        if a1 > W - 6 or a0 < 6:                   # no cabe en el cuadro
            return False
        for (c0, d0, c1, d1) in ocupado:
            if a0 < c1 and c0 < a1 and b0 < d1 and d0 < b1:
                return False
        ocupado.append(caja)
        return True

    def caja_txt(x, y, txt, f, anchor):
        b = dr.textbbox((x, y), txt, font=f, anchor=anchor)
        return (b[0] - 5, b[1] - 4, b[2] + 5, b[3] + 4)

    # cabecera (arriba a la derecha del reloj)
    f1 = _fuente(F, "medium", int(17 * s)); f2 = _fuente(F, "semibold", int(27 * s))
    hx, hy = int(W * 0.40) if H > W else int(380 * s), int(118 * s)
    dr.text((hx, hy), " ".join("MAPA ANIMADO"), font=f1, fill=(200, 205, 215, 200), anchor="ls")
    t1 = "aves que llegan a "
    _texto_sombra(dr, (hx, hy + 38 * s), t1, f2, anchor="ls", r=1)
    ancho1 = dr.textlength(t1, font=f2)
    _texto_sombra(dr, (hx + ancho1, hy + 38 * s), "RD", f2, fill=c + (255,), anchor="ls", r=1)
    ocupado.append((hx - 10, hy - 30 * s, hx + ancho1 + 80 * s, hy + 50 * s))

    def etiqueta(px, py, txt, f, r):
        """Sitio libre a la derecha o, si no cabe, a la izquierda del punto."""
        for lado, anc in ((1, "lm"), (-1, "rm")):
            cj = caja_txt(px + lado * 10 * s, py, txt, f, anc)
            if libre((min(cj[0], px - r), cj[1], max(cj[2], px + r), cj[3])):
                return px + lado * 10 * s, anc
        return None

    def ciudad(n, la, lo):
        px, py = (float(v) for v in enc.a_px(lo, la)); f = _fuente(F, "semibold", int(23 * s))
        e = etiqueta(px, py, n, f, 7 * s) if dentro(px, py) else None
        if e:
            r = 4.0 * s
            dr.ellipse([px - r, py - r, px + r, py + r], outline=(255, 255, 255, 235), width=max(1, int(1.6 * s)))
            _texto_sombra(dr, (e[0], py), n, f, anchor=e[1], sombra=(0, 0, 0, 150))

    def pico(n, la, lo):
        px, py = (float(v) for v in enc.a_px(lo, la)); f = _fuente(F, "medium", int(18 * s))
        alturas = info.get("alturas_picos", {})
        txt = n + ("  %s m" % format(alturas[n], ",").replace(",", " ") if n in alturas else "")
        e = etiqueta(px, py, txt, f, 7 * s) if dentro(px, py) else None
        if e:
            t = 6 * s
            dr.polygon([(px, py - t), (px - t, py + t * 0.8), (px + t, py + t * 0.8)], fill=(240, 228, 205, 235))
            _texto_sombra(dr, (e[0], py), txt, f, fill=(240, 228, 205, 235), anchor=e[1], r=1)

    # lo primero es lo de RD (Santo Domingo y Pico Duarte); luego lo demás donde quede sitio
    ciudades = CIUDADES if opciones.get("ciudades", True) else []
    picos = PICOS if opciones.get("picos", False) else []
    for q in ciudades[:1]: ciudad(*q)
    for q in picos[:1]: pico(*q)
    for q in ciudades[1:]: ciudad(*q)
    for q in picos[1:]: pico(*q)
    if opciones.get("montanas", False):
        f = _fuente(F, "medium", int(16 * s))
        for n, la, lo in MONTANAS:
            px, py = enc.a_px(lo, la)
            t = " ".join(n.upper())
            if dentro(px, py, 90) and libre(caja_txt(float(px), float(py), t, f, "mm")):
                dr.text((float(px), float(py)), t, font=f, fill=(185, 175, 160, 150), anchor="mm")
    if opciones.get("mares", True):
        f = _fuente(F, "medium", int(17 * s))
        for n, la, lo in MARES:
            px, py = enc.a_px(lo, la)
            if dentro(px, py, 140) and libre(caja_txt(float(px), float(py), n, f, "mm")):
                dr.text((float(px), float(py)), n, font=f, fill=(150, 160, 175, 150), anchor="mm")

    # ---- tarjeta de la especie ----
    fT = _fuente(F, "black", int(54 * s))
    nombre = info["nombre"].upper()
    while dr.textlength(nombre, font=fT) > W - 2 * x_t and fT.size > 20:
        fT = _fuente(F, "black", fT.size - 2)
    _texto_sombra(dr, (x_t, y0), nombre, fT, anchor="la", r=2, sombra=(0, 0, 0, 140))
    borde = tuple(int(v) for v in (0.55 * np.array(c) + 0.45 * 255)) + (255,)
    foto = info.get("foto")
    if foto is not None:
        im = foto.convert("RGB")
        r_ = max(pw / im.width, ph / im.height)
        im = im.resize((int(im.width * r_ + 1), int(im.height * r_ + 1)), Image.LANCZOS)
        l, t = (im.width - pw) // 2, (im.height - ph) // 2
        im = im.crop((l, t, l + pw, t + ph))
        mask = Image.new("L", (pw, ph), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, pw - 1, ph - 1], int(12 * s), fill=255)
        capa.paste(im, (x_t, fy), mask)
    else:
        dr.rounded_rectangle([x_t, fy, x_t + pw, fy + ph], int(12 * s), fill=(22, 28, 38, 220))
        fc = _fuente(F, "light", int(21 * s))
        dr.text((x_t + pw / 2, fy + ph / 2), "foto de la especie", font=fc, fill=(190, 195, 205, 170), anchor="mm")
    dr.rounded_rectangle([x_t, fy, x_t + pw, fy + ph], int(12 * s), outline=borde, width=max(2, int(3 * s)))
    fi = _fuente(F, "regular", int(20 * s))
    dr.text((x_t + pw / 2, y_cient), info["cientifico"], font=fi, fill=(220, 222, 228, 235), anchor="ma")
    if info.get("foto_credito"):
        fc = _fuente(F, "light", int(13 * s))
        dr.text((x_t + pw / 2, y_cient + 28 * s), info["foto_credito"], font=fc, fill=(190, 192, 200, 170), anchor="ma")

    # ---- leyenda ----
    fL = _fuente(F, "bold", int(30 * s)); fl = _fuente(F, "regular", int(21 * s))
    ly = H - int(170 * s)
    dr.text((x_t, ly), info.get("leyenda", "Brillo: más reportes"), font=fL, fill=(255, 255, 255, 255), anchor="ls")
    dr.text((x_t, ly + 32 * s), "Líneas: cómo se mueven los reportes, no rutas de aves con GPS", font=fl, fill=(205, 208, 215, 230), anchor="ls")
    dr.text((x_t, ly + 58 * s), "%s reportes, semana a semana" % format(info["n_registros"], ",").replace(",", " "),
            font=fl, fill=(205, 208, 215, 230), anchor="ls")

    # ---- créditos ----
    fc = _fuente(F, "regular", int(15 * s))
    yc = H - int(62 * s)
    for k, linea in enumerate(info["creditos"]):
        while dr.textlength(linea, font=fc) > W - 30 * s and fc.size > 9:
            fc = _fuente(F, "regular", fc.size - 1)
        dr.text((W / 2, yc + k * int(21 * s)), linea, font=fc, fill=(185, 188, 198, 200), anchor="ma")
    if info.get("marca_prueba"):
        fm = _fuente(F, "bold", int(30 * s))
        dr.text((W * 0.62, H * 0.47), info["marca_prueba"], font=fm, fill=(255, 120, 100, 140), anchor="mm")
    return capa


def estacion(doy):
    if 80 <= doy < 172: return "PRIMAVERA"
    if 172 <= doy < 266: return "VERANO"
    if 266 <= doy < 355: return "OTOÑO"
    return "INVIERNO"


def capa_reloj(W, H, doy, F):
    """Estación + reloj anual con marcas de mes y la fecha (arriba a la izquierda)."""
    s = min(W, H) / 1080.0
    capa = Image.new("RGBA", (int(420 * s), int(420 * s)), (0, 0, 0, 0))
    dr = ImageDraw.Draw(capa)
    fE = _fuente(F, "black", int(50 * s))
    ancho = (int(W * 0.40) if H > W else int(380 * s)) - int(26 * s) - 24 * s     # hasta el título
    while dr.textlength("PRIMAVERA", font=fE) > ancho and fE.size > 12:
        fE = _fuente(F, "black", fE.size - 1)
    _texto_sombra(dr, (int(26 * s), int(118 * s)), estacion(doy), fE, anchor="ls", sombra=(0, 0, 0, 120))
    cx, cy, R = int(122 * s), int(268 * s), int(76 * s)
    dr.ellipse([cx - R, cy - R, cx + R, cy + R], outline=(205, 208, 215, 200), width=max(1, int(1.6 * s)))
    for k in range(12):                      # marcas en el límite de cada mes
        a = 2 * math.pi * k / 12 - math.pi / 2
        r1, r2 = R - 6 * s, R + 6 * s
        dr.line([(cx + r1 * math.cos(a), cy + r1 * math.sin(a)), (cx + r2 * math.cos(a), cy + r2 * math.sin(a))],
                fill=(205, 208, 215, 210), width=max(1, int(1.6 * s)))
    fi = _fuente(F, "medium", int(15 * s))
    for k, l in enumerate(INICIALES):
        a = 2 * math.pi * (k + 0.5) / 12 - math.pi / 2
        dr.text((cx + (R + 22 * s) * math.cos(a), cy + (R + 22 * s) * math.sin(a)), l, font=fi,
                fill=(200, 203, 210, 220), anchor="mm")
    a = 2 * math.pi * (doy - 1) / 365.0 - math.pi / 2
    px, py = cx + R * math.cos(a), cy + R * math.sin(a)
    qx, qy = cx + (R - 22 * s) * math.cos(a), cy + (R - 22 * s) * math.sin(a)
    dr.line([(px, py), (qx, qy)], fill=(255, 255, 255, 255), width=max(2, int(3 * s)))
    rr = 7.5 * s
    dr.ellipse([px - rr, py - rr, px + rr, py + rr], fill=(255, 255, 255, 255))
    fecha = dt.date(2021, 1, 1) + dt.timedelta(days=int(doy) - 1)
    fM = _fuente(F, "black", int(32 * s)); fD = _fuente(F, "semibold", int(30 * s))
    dr.text((cx, cy - 16 * s), MESES[fecha.month - 1], font=fM, fill=(255, 255, 255, 255), anchor="mm")
    dr.text((cx, cy + 22 * s), str(fecha.day), font=fD, fill=(255, 255, 255, 255), anchor="mm")
    return capa


def _salpicar(H, W, x, y, w):
    """Suma puntos con peso w en una imagen (H, W), repartidos entre los 4 píxeles vecinos."""
    ok = (x >= 0) & (x < W - 1) & (y >= 0) & (y < H - 1) & (w > 0)
    x, y, w = x[ok], y[ok], w[ok]
    x0 = x.astype(np.int32); y0 = y.astype(np.int32)
    fx, fy = x - x0, y - y0
    k = y0 * W + x0
    a, b = w * (1 - fy), w * fy
    A = np.bincount(np.concatenate([k, k + 1, k + W, k + W + 1]),
                    np.concatenate([a * (1 - fx), a * fx, b * (1 - fx), b * fx]), minlength=H * W)
    return A.reshape(H, W).astype(np.float32)


def grafico_rd(W, H, info, F):
    """Barras por mes: presencia de la especie en RD (reportes de la especie / reportes de todas las aves)."""
    _, _, gw, gh = zona_grafico(W, H); s = min(W, H) / 1080.0
    im = Image.new("RGBA", (gw, gh), (0, 0, 0, 0)); dr = ImageDraw.Draw(im)
    c = tuple(int(v * 255) for v in info["color"])
    dr.rounded_rectangle([0, 0, gw - 1, gh - 1], int(12 * s), fill=(14, 22, 34, 215), outline=(80, 92, 112, 190),
                         width=max(1, int(1.2 * s)))
    x0, x1, y1, y2 = 22 * s, gw - 22 * s, 96 * s, gh - 44 * s
    dr.text((x0, 18 * s), "Presencia en RD por mes", font=_fuente(F, "semibold", int(22 * s)), fill=(240, 243, 248, 245))
    ft = _fuente(F, "regular", int(15 * s))
    if info.get("presencia") is None:
        dr.text((gw / 2, gh / 2), "Pocos reportes en RD para medirla", font=ft, fill=(190, 196, 208, 225), anchor="mm")
        return im, None
    dr.text((x0, 50 * s), "reportes de la especie / todas las aves", font=ft, fill=(185, 190, 202, 225))
    pocos = info["n_rd"] < POCOS_RD
    dr.text((x0, 70 * s), "%s reportes en RD%s" % (format(info["n_rd"], ",").replace(",", " "),
                                                  ": pocos, solo orienta" if pocos else ""),
            font=ft, fill=(255, 205, 120, 240) if pocos else (185, 190, 202, 225))
    b = (x1 - x0) / 12.0
    for m in range(12):
        x = x0 + b * m; h = (y2 - y1) * float(info["presencia"][m])
        dr.rectangle([x + b * 0.12, y2 - h, x + b * 0.88, y2], fill=c + (225,))
        dr.text((x + b / 2, y2 + 18 * s), INICIALES[m], font=ft, fill=(190, 196, 208, 230), anchor="mm")
    dr.line([(x0, y2), (x1, y2)], fill=(130, 140, 158, 160), width=1)
    return im, (x0, x1, y1, y2)


def render_video(tray, enc, bg, estatica, salida, segundos=55, fps=30, estela=26,
                 dir_fuentes=".", intensidad=1.0, solo_frames=None, progreso=None,
                 crf=22, color=COLOR_OTRA, grafico=None):
    """Dibuja y codifica en MP4. `solo_frames`: lista de fotogramas que se devuelven como imágenes en lugar del video."""
    W, H = enc.W, enc.H
    s_ = min(W, H) / 1080.0
    n = tray["pos"].shape[1]
    azar = np.random.default_rng(7)
    fase = azar.uniform(0, 2 * math.pi, size=(n, 2)); desfase = azar.uniform(-0.5, 0.5, n)
    C = color_rgb(color) if isinstance(color, str) else np.asarray(color, np.float32)
    claro = C + (1 - C) * 0.35
    total = int(segundos * fps)
    paso = 52.0 / total
    doy0 = tray["semanas"][0] * 7 + 1
    graf, geo = (grafico if grafico else (None, None))
    gx, gy, _, _ = zona_grafico(W, H)
    est = np.asarray(estatica, np.float32) / 255.0
    est_a = est[..., 3:4]
    est_c = est[..., :3] * est_a
    # debajo de la tarjeta no se dibuja nada nuevo: solo se rehace el mapa, y el resto se compone una vez
    alto = min(H, _medidas_tarjeta(W, H)[4] + int(30 * s_)) if H > W else H
    base = Image.fromarray((np.clip(bg * (1 - est_a) + est_c, 0, 1) * 255).astype(np.uint8), "RGB")
    bg_m, est_a, est_c = bg[:alto].astype(np.float32), est_a[:alto], est_c[:alto]
    mh, mw = alto, W
    wk = (1 - np.arange(1, estela) / float(estela)) ** 1.6
    mitad = (mw // 4, mh // 4)

    cache = {}

    def luz(f):
        def pf(ff):
            if ff not in cache:
                cache[ff] = posicion_en(tray, (ff % total) * paso, fase, desfase)
            return cache[ff]
        for ff in [q for q in cache if not f - estela < q <= f]:
            del cache[ff]
        xy = np.stack([pf(f - k) for k in range(estela)])               # (estela, n, 2)
        cab = _salpicar(mh, mw, xy[0, :, 0], xy[0, :, 1], np.ones(n))
        # cada tramo lleva más puntos cuanto más rápido va el ave, para que la estela sea una línea y no puntos
        a, b = xy[:-1].reshape(-1, 2), xy[1:].reshape(-1, 2)
        m = np.clip(np.ceil(np.abs(b - a).max(1) / 1.2), 1, 40).astype(int)
        q = np.repeat(np.arange(len(m)), m)
        t = ((np.arange(len(q)) - np.repeat(np.cumsum(m) - m, m)) / m[q])[:, None]
        X = a[q] * (1 - t) + b[q] * t
        Wt = (np.repeat(wk, n) / m)[q]
        A = _salpicar(mh, mw, X[:, 0], X[:, 1], Wt)
        gain = intensidad * (6000.0 / n) * (W * H) / (1080.0 * 1920.0)
        S = (A + cab) * gain
        nube = cv2.GaussianBlur(cv2.resize(S, mitad, interpolation=cv2.INTER_AREA), (0, 0), 4.0)
        nube = cv2.resize(nube, (mw, mh), interpolation=cv2.INTER_LINEAR)
        halo = cv2.GaussianBlur(S, (0, 0), 1.3)
        # donde se juntan muchas aves se baja la exposición, para que se sigan viendo las líneas y el color
        v = ((A + 1.6 * cab) * gain * 2.4 + halo * 1.3 + nube * 0.45) / (1 + 1.3 * nube)
        return 1 - np.exp(-v)

    proc = err = None
    if solo_frames is None:
        import tempfile
        err = tempfile.TemporaryFile()
        proc = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                                 "-s", "%dx%d" % (W, H), "-r", str(fps), "-i", "-", "-c:v", "libx264",
                                 "-pix_fmt", "yuv420p", "-crf", str(crf), "-preset", "medium",
                                 "-movflags", "+faststart", salida], stdin=subprocess.PIPE, stderr=err)
    frames = solo_frames if solo_frames is not None else range(total)
    salidas = []
    doy_ant = None
    try:
        for i, f in enumerate(frames):
            L = luz(f)[..., None]
            col = C + (claro - C) * L ** 3
            img = bg_m + (col - bg_m) * (L * 0.96)
            img = img * (1 - est_a) + est_c
            out = base.copy()
            out.paste(Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8), "RGB"), (0, 0))
            doy = int((doy0 - 1 + f * paso * 7) % 365) + 1
            if doy != doy_ant:
                rel = capa_reloj(W, H, doy, dir_fuentes); doy_ant = doy
                g = None
                if graf is not None:
                    g = graf.copy()
                    if geo is not None:                    # línea del día
                        x = geo[0] + (geo[1] - geo[0]) * (doy - 1) / 365.0
                        ImageDraw.Draw(g).line([(x, geo[2] - 4 * s_), (x, geo[3])], fill=(255, 255, 255, 235),
                                               width=max(2, int(2 * s_)))
            out.paste(rel, (0, 0), rel)
            if g is not None:
                out.paste(g, (gx, gy), g)
            if proc is not None:
                proc.stdin.write(out.tobytes())
            else:
                salidas.append(out)
            if progreso and (i % 10 == 0):
                progreso((i + 1) / len(frames), "fotograma %d de %d" % (i + 1, len(frames)))
        if proc is None:
            return salidas
        proc.stdin.close()
    except (BrokenPipeError, OSError):
        if proc is None:
            raise                                # ffmpeg se cerró antes de tiempo: el motivo se lee abajo
    except BaseException:                        # detenido por el usuario u otro error: no dejar ffmpeg corriendo
        if proc is not None:
            proc.kill(); proc.wait()
        raise
    cod = proc.wait()
    if cod != 0 or not os.path.exists(salida) or os.path.getsize(salida) == 0:
        err.seek(0); motivo = err.read().decode("utf-8", "replace").strip()[-300:]; err.close()
        raise RuntimeError("ffmpeg no pudo hacer el video: %s" % (motivo or "código %d" % cod))
    err.close()
    return salida


def creditos_texto(datos, especie_cientifico, extra=None):
    a1, a2 = datos.get("anios", ("", ""))
    lineas = ["Datos: registros de %s vía GBIF.org (sobre todo eBird), %s–%s, consultados %s; CC0, CC BY y CC BY-NC" %
              (especie_cientifico, a1, a2, datos.get("consultado", "")),
              "Relieve y contorno de RD: Natural Earth · Costas y fronteras: GSHHG · @elisaurysuárez"]
    if extra:
        lineas.insert(1, extra)
    return lineas


# ==========================================================================
# 5. Foto de iNaturalist y alturas del DEM (Copernicus GLO-90)
# ==========================================================================
LICENCIAS_OK = {"cc0": "CC0", "cc-by": "CC BY", "cc-by-sa": "CC BY-SA", "cc-by-nc": "CC BY-NC",
                "cc-by-nc-sa": "CC BY-NC-SA"}


def foto_inat(cientifico):
    """Foto principal del taxón en iNaturalist, solo si su licencia es abierta.
    Devuelve (imagen PIL, crédito) o (None, None)."""
    import requests
    try:
        j = _get("https://api.inaturalist.org/v1/taxa", {"q": cientifico, "rank": "species", "per_page": 5})
        for t in j.get("results", []):
            if t.get("name", "").lower() != cientifico.lower():
                continue
            fotos = [{"photo": t.get("default_photo") or {}}]
            try:
                fotos += _get("https://api.inaturalist.org/v1/taxa/%d" % t["id"], {})["results"][0].get("taxon_photos", [])
            except Exception:
                pass
            for tp in fotos:
                ph = tp.get("photo") or {}
                lic = (ph.get("license_code") or "").lower()
                if lic in LICENCIAS_OK and ph.get("medium_url"):
                    url = ph.get("original_url") or ph["medium_url"].replace("medium", "large")
                    r = requests.get(url, timeout=60)
                    if r.status_code != 200:
                        r = requests.get(ph["medium_url"], timeout=60)
                    im = Image.open(io.BytesIO(r.content)).convert("RGB")
                    autor = (ph.get("attribution") or "").replace("(c) ", "© ").split(",")[0]
                    return im, "Foto: %s, %s, vía iNaturalist" % (autor, LICENCIAS_OK[lic])
    except Exception as e:
        print("Sin foto de iNaturalist:", e)
    return None, None


def alturas_dem(picos=PICOS, radio_m=1000):
    """Altura de cada pico leída del DEM Copernicus GLO-90 (AWS Open Data, sin clave):
    el valor máximo en un radio de ~1 km alrededor del punto."""
    import rasterio
    from rasterio.windows import from_bounds
    out = {}
    for n, la, lo in picos:
        flat, flon = int(math.floor(la)), int(math.floor(lo))
        tile = "Copernicus_DSM_COG_30_%s%02d_00_%s%03d_00_DEM" % ("N" if flat >= 0 else "S", abs(flat),
                                                                 "E" if flon >= 0 else "W", abs(flon))
        url = "https://copernicus-dem-90m.s3.amazonaws.com/%s/%s.tif" % (tile, tile)
        try:
            with rasterio.open(url) as src:
                d = radio_m / 111320.0
                dlon = d / max(0.2, math.cos(math.radians(la)))
                win = from_bounds(lo - dlon, la - d, lo + dlon, la + d, src.transform)
                a = src.read(1, window=win, boundless=True, fill_value=-9999)
                if (a > -1000).any():
                    out[n] = int(round(float(a[a > -1000].max())))
        except Exception as e:
            print("Sin DEM para", n, e)
    return out


# ==========================================================================
# 6. Todo junto
# ==========================================================================
def preparar(datos, nombre, cientifico, W=1080, H=1920, n=8000, semana_ini=30, capas=None,
             dir_fuentes=".", foto=None, foto_credito=None, marca_prueba=None, progreso=None,
             color=None, corregir=True, carpeta="."):
    capas = dict(capas or {})
    datos = limpiar_datos(datos)
    n_reg = int(datos["n"].sum())
    if n_reg < 300:
        raise ValueError("Quedan solo %d registros en las Américas; prueba otros años u otra especie." % n_reg)
    enc = encuadre_auto(datos, W, H)
    px_, py_ = enc.a_px(datos["lon"], datos["lat"])
    dentro = int(datos["n"][(px_ >= 0) & (px_ < W) & (py_ >= 0) & (py_ < H)].sum())
    diag = {"version": VERSION, "registros_validos": n_reg, "dentro_del_mapa": dentro,
            "centro": "%.1f, %.1f" % (enc.lat_c, enc.lon_c), "alto_km": int(enc.alto_m / 1000)}
    if progreso: progreso(0.05, "fondo")
    bg, tierra = fondo(enc)
    if progreso: progreso(0.15, "densidades semanales")
    dens = densidades_semanales(datos, enc, tierra=tierra, corregir=corregir)
    if progreso: progreso(0.25, "trayectorias (transporte óptimo, semana a semana)")
    tray = trayectorias(dens, n=n, semana_ini=semana_ini, zona_px=tierra > 0.4,
                        progreso=(lambda f: progreso(0.25 + 0.4 * f, "trayectorias: semana %d de 52" % int(f * 52))) if progreso else None)
    if progreso: progreso(0.8, "presencia en RD")
    pres, n_rd = presencia_rd(datos["taxonKey"], *datos["anios"]) if datos.get("taxonKey") else (None, None)
    if color is None:
        color = next((v[2] for v in ESPECIES.values() if v[0] == cientifico), COLOR_OTRA)
    info = {"nombre": nombre, "cientifico": cientifico, "n_registros": n_reg, "presencia": pres, "n_rd": n_rd,
            "rd": anillos_rd(carpeta), "leyenda": "Brillo: más reportes, corregido por esfuerzo" if corregir else "Brillo: más reportes",
            "color": color_rgb(color), "color_hex": color,
            "creditos": creditos_texto(datos, cientifico), "foto": foto,
            "foto_credito": foto_credito, "marca_prueba": marca_prueba}
    if capas.get("picos"):
        if progreso: progreso(0.9, "alturas de los picos (DEM Copernicus GLO-90)")
        info["alturas_picos"] = alturas_dem()
        info["creditos"][0] += " · Alturas: Copernicus GLO-90"
    capas["dir_fuentes"] = dir_fuentes
    est = capa_estatica(enc, capas, info)
    diag["semanas_rellenas"] = len(dens.get("semanas_rellenas", []))
    return {"enc": enc, "bg": bg, "tray": tray, "estatica": est, "info": info, "dens": dens, "color": color,
            "diag": diag, "grafico": grafico_rd(W, H, info, dir_fuentes)}


def mp4_a_gif(mp4, gif, ancho=480, fps=12, segundos=None, colores=128):
    """Convierte el MP4 en GIF con paleta propia (ffmpeg). `segundos` acelera el video
    para que el GIF dure eso (un GIF largo pesa mucho). Devuelve el tamaño en MB."""
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                "-of", "default=nw=1:nk=1", mp4], capture_output=True, text=True).stdout or 0)
    vel = (dur / float(segundos)) if (segundos and dur > segundos) else 1.0
    vf = ("setpts=PTS/%.4f,fps=%d,scale=%d:-2:flags=lanczos,split[a][b];"
          "[a]palettegen=max_colors=%d:stats_mode=diff[p];"
          "[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle") % (vel, fps, ancho, colores)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", mp4, "-vf", vf, "-loop", "0", gif], check=True)
    return os.path.getsize(gif) / 1e6
