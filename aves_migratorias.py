# -*- coding: utf-8 -*-
"""
Aves migratorias que llegan a República Dominicana: mapa animado de estelas.

Flujo:
  1. descargar_gbif(): registros de GBIF (sin clave) de una especie, por año y mes,
     con muestreo aleatorio de páginas para no sesgar hacia un solo conjunto de datos.
  2. densidades_semanales(): rejilla semanal (52 semanas) suavizada en espacio y tiempo.
  3. trayectorias(): partículas que pasan de una semana a la siguiente siguiendo un
     transporte óptimo (Sinkhorn) entre densidades consecutivas.
  4. render_video(): relieve gris (Natural Earth), estelas brillantes del color del ave, reloj,
     estación, tarjeta de la especie, leyenda y créditos; salida MP4 con ffmpeg.

Créditos del mapa: "@elisaurysuárez".
"""
import io, math, os, random, subprocess, time, json, datetime as dt
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from scipy import ndimage
from pyproj import Transformer

# --------------------------------------------------------------------------
# Especies: aves que pasan el invierno (o pasan) por La Española
# nombre en pantalla -> (nombre científico, nombre en inglés)
# --------------------------------------------------------------------------
# nombre en pantalla -> (nombre científico, nombre en inglés, color de las estelas, de dónde sale el color)
# El color es el del ave cuando el ave tiene un color vivo; si es parda, gris o blanco y negro,
# se usa otro color vivo para que las estelas se lean sobre el fondo oscuro.
ESPECIES = {
    "Zorzal de Bicknell": ("Catharus bicknelli", "Bicknell's Thrush", "#FF4F7B", "alterno (el ave es parda)"),
    "Reinita azul": ("Setophaga caerulescens", "Black-throated Blue Warbler", "#3FA9FF", "azul del dorso del macho"),
    "Candelita": ("Setophaga ruticilla", "American Redstart", "#FF7A1A", "naranja de los parches del macho"),
    "Pegapalo": ("Mniotilta varia", "Black-and-white Warbler", "#B6FF3B", "alterno (el ave es blanca y negra)"),
    "Reinita tigrina": ("Setophaga tigrina", "Cape May Warbler", "#FFD21F", "amarillo del pecho"),
    "Reinita galana": ("Setophaga discolor", "Prairie Warbler", "#F5EE30", "amarillo limón del pecho"),
    "Reinita palmar": ("Setophaga palmarum", "Palm Warbler", "#FFB81C", "amarillo de la cola y el pecho"),
    "Pizpita dorada": ("Seiurus aurocapilla", "Ovenbird", "#FF9F2E", "naranja de la corona"),
    "Reinita pechidorada": ("Setophaga americana", "Northern Parula", "#FFCF3A", "amarillo de la garganta"),
    "Reinita de Swainson": ("Limnothlypis swainsonii", "Swainson's Warbler", "#2EE6D6", "alterno (el ave es parda)"),
}
COLOR_OTRA = "#FFD21F"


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
VERSION = "2026-12-23d"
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


def _semanas_de_anio(anio):
    """52 intervalos (inicio, fin) de 7 días; la semana 52 llega al 31 de diciembre."""
    ini = dt.date(anio, 1, 1)
    out = []
    for k in range(52):
        a = ini + dt.timedelta(days=7 * k)
        b = (ini + dt.timedelta(days=7 * k + 6)) if k < 51 else dt.date(anio, 12, 31)
        out.append((a.isoformat(), b.isoformat()))
    return out


def descargar_gbif(cientifico, anio_ini=2018, anio_fin=2025, por_mes=4000,
                   progreso=None, semilla=1, carpeta_parcial=None, hilos=6):
    """Registros de GBIF por año y semana del año.

    - Una consulta por (año, semana), con una página de 300 registros tomada en una
      posición al azar entre los primeros miles (las páginas profundas son lentas en GBIF).
    - Varias consultas a la vez (`hilos`), con reintentos y espera creciente.
    - Lo descargado se guarda por partes en `carpeta_parcial`: si se corta, al volver
      a correr solo baja lo que falta.
    - Las semanas que fallan se reintentan al final; si aun así fallan, se saltan."""
    import threading
    from concurrent.futures import ThreadPoolExecutor, as_completed
    key = taxon_key(cientifico)
    base = "https://api.gbif.org/v1/occurrence/search"
    comun = {"taxonKey": key, "hasCoordinate": "true", "hasGeospatialIssue": "false",
             "occurrenceStatus": "PRESENT", "basisOfRecord": "HUMAN_OBSERVATION", "limit": 300}
    anios = list(range(anio_ini, anio_fin + 1))
    por_celda = max(100, int(math.ceil(por_mes * 12 / 52.0 / len(anios))))
    paginas = max(1, int(math.ceil(por_celda / 300.0)))
    tareas = [(a, k, r) for a in anios for k, r in enumerate(_semanas_de_anio(a))]
    hechas = {}
    if carpeta_parcial:
        os.makedirs(carpeta_parcial, exist_ok=True)
        for (a, k, _) in tareas:
            f = os.path.join(carpeta_parcial, "%d_%02d.npy" % (a, k))
            if os.path.exists(f):
                hechas[(a, k)] = np.load(f)
    pendientes = [t for t in tareas if (t[0], t[1]) not in hechas]
    candado = threading.Lock()
    datasets = {}
    n_total = len(tareas)

    def bajar(t):
        a, k, (d1, d2) = t
        rng = random.Random(hash((semilla, a, k)))
        filas = []
        j = _get(base, dict(comun, eventDate="%s,%s" % (d1, d2), offset=0))
        n = j.get("count", 0)
        resultados = [j.get("results", [])]
        if n > 300:
            tope = max(0, min(n, 3000) - 300)
            offs = sorted(set(rng.randrange(0, tope + 1, 50) for _ in range(paginas)))
            resultados = []          # cambia la página 0 por páginas al azar
            for off in offs:
                if off == 0 and not resultados:
                    resultados.append(j.get("results", []))
                else:
                    resultados.append(_get(base, dict(comun, eventDate="%s,%s" % (d1, d2), offset=off))
                                      .get("results", []))
        vistos = set()
        for res in resultados:
            for r in res:
                if r.get("key") in vistos:
                    continue
                vistos.add(r.get("key"))
                d, m = r.get("day"), r.get("month")
                if d is None or m is None:
                    continue
                try:
                    doy = dt.date(2021, int(m), int(d)).timetuple().tm_yday
                except ValueError:
                    continue
                la, lo = r.get("decimalLatitude"), r.get("decimalLongitude")
                if la is None or lo is None:
                    continue
                filas.append((la, lo, doy))
                kd = r.get("datasetKey")
                with candado:
                    datasets[kd] = datasets.get(kd, 0) + 1
        arr = np.array(filas, np.float32).reshape(-1, 3)
        if carpeta_parcial:
            np.save(os.path.join(carpeta_parcial, "%d_%02d.npy" % (a, k)), arr)
        return arr

    t0 = time.time()
    for ronda in range(2):
        fallidas = []
        if not pendientes:
            break
        with ThreadPoolExecutor(max_workers=hilos) as ex:
            fut = {ex.submit(bajar, t): t for t in pendientes}
            for f in as_completed(fut):
                t = fut[f]
                try:
                    hechas[(t[0], t[1])] = f.result()
                except Exception:
                    fallidas.append(t)
                if progreso:
                    n_ok = len(hechas)
                    trans = time.time() - t0
                    falta = (trans / max(1, n_ok - (n_total - len(pendientes)))) * (n_total - n_ok)
                    progreso(n_ok / n_total, "GBIF %s: %d de %d semanas (%d registros, faltan ~%d s)%s" %
                             (cientifico, n_ok, n_total, sum(len(v) for v in hechas.values()), falta,
                              "  reintentando %d" % len(fallidas) if ronda else ""))
        pendientes = fallidas
        if fallidas and ronda == 0:
            time.sleep(20)
    if pendientes:
        print("Aviso: GBIF no respondió para %d de %d semanas; se saltaron. "
              "Vuelve a correr para bajarlas (lo demás ya está guardado)." % (len(pendientes), n_total))
    todo = np.concatenate([v for v in hechas.values() if len(v)] or [np.zeros((0, 3), np.float32)])
    return {"lat": todo[:, 0].astype(float), "lon": todo[:, 1].astype(float), "doy": todo[:, 2].astype(int),
            "taxonKey": key, "datasets": datasets, "anios": (anio_ini, anio_fin),
            "consultado": dt.date.today().isoformat(), "fuente": "GBIF",
            "semanas_faltantes": len(pendientes)}


def limpiar_datos(datos, lon_min=-170.0, lon_max=-20.0):
    """Quita registros sin coordenadas (NaN), con coordenadas imposibles o en (0, 0), y los que
    caen fuera de las Américas (aves extraviadas en Europa o Asia, o errores), que no son parte de
    la ruta hacia RD y deforman el encuadre. Devuelve los datos limpios."""
    la = np.asarray(datos["lat"], float); lo = np.asarray(datos["lon"], float)
    doy = np.asarray(datos["doy"], float)
    ok = np.isfinite(la) & np.isfinite(lo) & np.isfinite(doy)
    ok &= (np.abs(la) <= 90) & (lo >= -180) & (lo <= 180) & ~((la == 0) & (lo == 0))
    n_malas = int((~ok).sum())
    ok &= (lo >= lon_min) & (lo <= lon_max)
    n_fuera = int((~ok).sum()) - n_malas
    out = dict(datos)
    out.update(lat=la[ok], lon=lo[ok], doy=doy[ok].astype(int))
    if n_malas or n_fuera:
        print("Limpieza: se quitaron %d registros sin coordenadas válidas y %d fuera de las Américas; quedan %d."
              % (n_malas, n_fuera, int(ok.sum())))
    return out


def guardar_datos(datos, ruta):
    np.savez_compressed(ruta, lat=datos["lat"], lon=datos["lon"], doy=datos["doy"],
                        meta=json.dumps({k: v for k, v in datos.items() if k not in ("lat", "lon", "doy")}))


def cargar_datos(ruta):
    z = np.load(ruta, allow_pickle=False)
    d = json.loads(str(z["meta"]))
    d.update(lat=z["lat"], lon=z["lon"], doy=z["doy"])
    return d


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

    En vertical el 34 % de abajo queda para la tarjeta. Si los registros cubren un área
    muy ancha (aves que crían de Alaska a Terranova), el alto se limita a ALTO_VISIBLE_MAX_KM
    y el encuadre se corre para que RD quede siempre dentro; lo que sobra a los lados se corta.
    Sin este límite, un mapa vertical de una especie de cría muy amplia pasaba de 20 000 km de
    alto, se salía del globo y el mapa quedaba vacío ("Ningún registro cae dentro del mapa")."""
    lon, lat = np.asarray(datos["lon"], float), np.asarray(datos["lat"], float)
    ok = np.isfinite(lon) & np.isfinite(lat)
    lon, lat = lon[ok], lat[ok]
    lo1, lo2 = np.percentile(lon, [3, 97]); la1, la2 = np.percentile(lat, [3, 97])
    for (x, y) in incluir:
        lo1, lo2 = min(lo1, x), max(lo2, x); la1, la2 = min(la1, y), max(la2, y)
    lon_c, lat_c = (lo1 + lo2) / 2, (la1 + la2) / 2
    e = Encuadre(lon_c, lat_c, 1000, W, H)
    bl = np.linspace(lo1, lo2, 25); bt = np.linspace(la1, la2, 25)
    xs, ys = e.fwd.transform(np.r_[bl, bl, np.full(25, lo1), np.full(25, lo2)],
                             np.r_[np.full(25, la1), np.full(25, la2), bt, bt])
    ancho, alto = (xs.max() - xs.min()), (ys.max() - ys.min())
    xc, yc = (xs.max() + xs.min()) / 2, (ys.max() + ys.min()) / 2
    reserva = 0.34 if H > W else 0.0
    alto_vis = max(alto, ancho * H / W) * (1 + 2 * margen)
    alto_vis = min(alto_vis, ALTO_VISIBLE_MAX_KM * 1000.0)
    ancho_vis = alto_vis * W / H
    # RD (u otro punto de `incluir`) dentro, con un margen del 15 %
    xr, yr = e.fwd.transform(np.array([p[0] for p in incluir]), np.array([p[1] for p in incluir]))
    for a, b in zip(xr, yr):
        mx, my = ancho_vis * 0.35, alto_vis * 0.35
        xc = min(max(xc, a - mx), a + mx)
        yc = min(max(yc, b - my), b + my)
    alto_m = alto_vis / (1 - reserva)
    dy = yc - alto_m * reserva * 0.5
    return Encuadre(lon_c, lat_c, alto_m / 1000.0, W, H, xc / 1000.0, dy / 1000.0)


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
def semana_de(doy):
    return np.clip(((np.asarray(doy) - 1) / 7.0).astype(int), 0, 51)


def densidades_semanales(datos, enc, celda_px=28, sigma_celdas=1.3, tierra=None,
                         semanas_suavizado=(1, 2, 3, 2, 1)):
    """Rejilla de densidad (52, ny, nx), normalizada por semana (cada semana suma 1)."""
    px, py = enc.a_px(datos["lon"], datos["lat"])
    sem = semana_de(datos["doy"])
    pad = 6
    nx = int(math.ceil(enc.W / celda_px)) + 2 * pad
    ny = int(math.ceil(enc.H / celda_px)) + 2 * pad
    ix = np.floor(px / celda_px).astype(int) + pad
    iy = np.floor(py / celda_px).astype(int) + pad
    ok = (ix >= 0) & (ix < nx) & (iy >= 0) & (iy < ny)
    D = np.zeros((52, ny, nx), np.float64)
    np.add.at(D, (sem[ok], iy[ok], ix[ok]), 1.0)
    conteo = D.sum(axis=(1, 2))
    # suavizado temporal circular
    w = np.array(semanas_suavizado, float); r = len(w) // 2
    Dt = np.zeros_like(D)
    for k, wk in enumerate(w):
        Dt += wk * np.roll(D, k - r, axis=0)
    # suavizado espacial
    for s in range(52):
        Dt[s] = ndimage.gaussian_filter(Dt[s], sigma_celdas)
    # quita ruido: celdas muy débiles (registros aislados lejos del área)
    for s in range(52):
        m = Dt[s].max()
        if m > 0:
            Dt[s][Dt[s] < m * 0.01] = 0
    if tierra is not None:  # las aves "paran" en tierra; las islas pequeñas cuentan
        t = ndimage.zoom(tierra.astype(float), 1.0 / celda_px, order=1)
        tt = np.zeros((ny, nx)); tt[pad:pad + t.shape[0], pad:pad + t.shape[1]] = t[:ny - 2 * pad, :nx - 2 * pad]
        tt = ndimage.maximum_filter(tt, 2)
        tt = np.nan_to_num(tt, nan=0.0)
        Dt *= (0.08 + 0.92 * np.clip(tt * 1.6, 0, 1))[None]
    suma = Dt.sum(axis=(1, 2))
    llenas = np.flatnonzero(suma > 0)
    if len(llenas) == 0:
        dentro = np.isfinite(px) & np.isfinite(py) & (px >= 0) & (px < enc.W) & (py >= 0) & (py < enc.H)
        raise ValueError("Ningún registro cae dentro del mapa (%d registros, %d dentro del cuadro; "
                         "centro del mapa %.1f, %.1f). Prueba otros años u otra especie."
                         % (len(px), int(dentro.sum()), enc.lat_c, enc.lon_c))
    Dt[llenas] /= suma[llenas][:, None, None]
    # Semanas sin registros dentro del mapa: se rellenan mezclando la semana con datos
    # anterior y la siguiente (en ciclo), para que las aves no desaparezcan ni falle el video.
    vacias = [k for k in range(52) if suma[k] <= 0]
    for k in vacias:
        ant = max((j for j in llenas if j < k), default=llenas[-1])
        sig = min((j for j in llenas if j > k), default=llenas[0])
        d_ant = (k - ant) % 52 or 52
        d_sig = (sig - k) % 52 or 52
        t = d_ant / float(d_ant + d_sig)
        Dt[k] = (1 - t) * Dt[ant] + t * Dt[sig]
    if vacias:
        print("Aviso: %d semana(s) sin registros dentro del mapa (%s); se rellenaron con las semanas vecinas."
              % (len(vacias), ", ".join(str(k + 1) for k in vacias)))
    Dt /= np.maximum(Dt.sum(axis=(1, 2), keepdims=True), 1e-12)
    return {"D": Dt, "celda": celda_px, "pad": pad, "conteo": conteo, "semanas_rellenas": vacias}


def _sinkhorn(a, b, C, eps, iters=400):
    """Transporte óptimo entrópico en dominio logarítmico."""
    loga, logb = np.log(a + 1e-300), np.log(b + 1e-300)
    f = np.zeros(len(a)); g = np.zeros(len(b))
    M = -C / eps
    from scipy.special import logsumexp
    for _ in range(iters):
        f = loga - logsumexp(M + g[None, :], axis=1)
        g = logb - logsumexp(M + f[:, None], axis=0)
    return np.exp(M + f[:, None] + g[None, :])


def trayectorias(dens, n=6000, semana_ini=30, max_celdas=1400, eps=0.004, semilla=2):
    """Posiciones (53, n, 2) en píxeles: una por semana, siguiendo el transporte óptimo
    entre la densidad de cada semana y la siguiente (cadena de Markov por partícula)."""
    rng = np.random.default_rng(semilla)
    D, c, pad = dens["D"], dens["celda"], dens["pad"]
    ny, nx = D.shape[1:]
    escala = 1000.0 / c  # distancias en unidades de ~1000 px

    def soporte(s):
        v = D[s].ravel()
        idx = np.flatnonzero(v > 0)
        if len(idx) == 0:          # no debería pasar (las semanas vacías se rellenan), pero por si acaso
            v = D.sum(0).ravel()
            idx = np.flatnonzero(v > 0)
        if len(idx) > max_celdas:
            idx = idx[np.argsort(v[idx])[::-1][:max_celdas]]
        p = v[idx] / v[idx].sum()
        yy, xx = np.divmod(idx, nx)
        return idx, p, np.c_[xx, yy].astype(float)

    semanas = [(semana_ini + k) % 52 for k in range(53)]
    idx0, p0, xy0 = soporte(semanas[0])
    cel = rng.choice(len(idx0), size=n, p=p0)
    off = np.clip(rng.normal(0, 0.45, size=(n, 2)), -1.2, 1.2)   # posición dentro de la celda (fija)
    pos = np.zeros((53, n, 2), np.float32)
    pos[0] = (xy0[cel] + 0.5 + off - pad) * c
    for k in range(52):
        idxb, pb, xyb = soporte(semanas[k + 1])
        d2 = ((xy0[:, None, :] - xyb[None, :, :]) ** 2).sum(-1) / escala ** 2
        P = _sinkhorn(p0, pb, d2, eps)
        P /= np.maximum(P.sum(1, keepdims=True), 1e-300)
        # muestreo vectorizado de la celda destino para cada partícula
        cdf = np.cumsum(P[cel], axis=1)
        u = rng.random(n)[:, None]
        nuevo = np.minimum((cdf < u).sum(1), len(idxb) - 1)
        cel = nuevo
        idx0, p0, xy0 = idxb, pb, xyb
        pos[k + 1] = (xy0[cel] + 0.5 + off - pad) * c
    return {"pos": pos, "semanas": semanas}


def _catmull(p0, p1, p2, p3, t):
    t2, t3 = t * t, t * t * t
    return 0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2 +
                  (-p0 + 3 * p1 - 3 * p2 + p3) * t3)


def posicion_en(tray, s, fase):
    """Posición continua en el tiempo s (en semanas desde el inicio, 0..52)."""
    P = tray["pos"]; K = P.shape[0] - 1
    i = int(np.floor(s)); t = s - i
    i = min(max(i, 0), K - 1)
    p = [P[min(max(j, 0), K)] for j in (i - 1, i, i + 1, i + 2)]
    xy = _catmull(p[0], p[1], p[2], p[3], t)
    # pequeño vaivén para que las aves quietas no sean puntos muertos
    xy = xy + 2.2 * np.c_[np.sin(s * 6.3 + fase[:, 0]), np.cos(s * 5.1 + fase[:, 1])]
    return xy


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
    capa = Image.alpha_composite(capa, lin)
    dr = ImageDraw.Draw(capa)
    ocupado = []
    zona_tarjeta = y0 - 10 * s if H > W else H - 60 * s

    def dentro(px, py, margen=40):
        if not (margen < px < W - margen and 40 * s < py < zona_tarjeta - 20):
            return False
        if px < 320 * s and py < 430 * s:          # estación y reloj
            return False
        if H <= W and px < x_t + pw + 60 * s and py > y0 - 20 * s:   # tarjeta en horizontal
            return False
        return True

    def libre(caja):
        a0, b0, a1, b1 = caja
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
    c = tuple(int(v * 255) for v in info.get("color", color_rgb(COLOR_OTRA)))
    _texto_sombra(dr, (hx + ancho1, hy + 38 * s), "RD", f2, fill=c + (255,), anchor="ls", r=1)
    ocupado.append((hx - 10, hy - 30 * s, hx + ancho1 + 80 * s, hy + 50 * s))

    if opciones.get("ciudades", True):
        f = _fuente(F, "semibold", int(23 * s))
        for n, la, lo in CIUDADES:
            px, py = enc.a_px(lo, la)
            if dentro(px, py):
                px, py = float(px), float(py)
                cj = caja_txt(px + 10 * s, py, n, f, "lm")
                if not libre((px - 7 * s,) + cj[1:]):
                    continue
                r = 4.0 * s
                dr.ellipse([px - r, py - r, px + r, py + r], outline=(255, 255, 255, 235), width=max(1, int(1.6 * s)))
                _texto_sombra(dr, (px + 10 * s, py), n, f, anchor="lm", sombra=(0, 0, 0, 150))
    if opciones.get("picos", False):
        f = _fuente(F, "medium", int(18 * s))
        alturas = info.get("alturas_picos", {})
        for n, la, lo in PICOS:
            px, py = enc.a_px(lo, la)
            if dentro(px, py):
                px, py = float(px), float(py)
                txt = n + ("  %d m" % alturas[n] if n in alturas else "")
                cj = caja_txt(px + 10 * s, py, txt, f, "lm")
                if not libre((px - 7 * s,) + cj[1:]):
                    continue
                t = 6 * s
                dr.polygon([(px, py - t), (px - t, py + t * 0.8), (px + t, py + t * 0.8)], fill=(240, 228, 205, 225))
                _texto_sombra(dr, (px + 10 * s, py), txt, f, fill=(240, 228, 205, 225), anchor="lm", r=1)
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
    ly = H - int(178 * s)
    dr.text((x_t, ly), info.get("leyenda", "Brillo: muchos reportes"), font=fL, fill=(255, 255, 255, 255), anchor="ls")
    dr.text((x_t, ly + 32 * s), "Líneas: por dónde vuelan", font=fl, fill=(205, 208, 215, 230), anchor="ls")
    dr.text((x_t, ly + 58 * s), "según %s reportes, semana a semana" % format(info["n_registros"], ",").replace(",", " "),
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
    capa = Image.new("RGBA", (int(320 * s), int(420 * s)), (0, 0, 0, 0))
    dr = ImageDraw.Draw(capa)
    fE = _fuente(F, "black", int(50 * s))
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


def _salpicar(A, x, y, w):
    """Suma w en A en (x, y) con reparto bilineal (antialiasing)."""
    H, W = A.shape
    x0 = np.floor(x).astype(np.int64); y0 = np.floor(y).astype(np.int64)
    fx, fy = x - x0, y - y0
    for dx, dy, ww in ((0, 0, (1 - fx) * (1 - fy)), (1, 0, fx * (1 - fy)),
                       (0, 1, (1 - fx) * fy), (1, 1, fx * fy)):
        xi, yi = x0 + dx, y0 + dy
        ok = (xi >= 0) & (xi < W) & (yi >= 0) & (yi < H)
        np.add.at(A.ravel(), yi[ok] * W + xi[ok], (w * ww)[ok])


def render_video(tray, enc, bg, estatica, salida, segundos=55, fps=30, estela=26,
                 dir_fuentes=".", intensidad=1.0, solo_frames=None, progreso=None,
                 crf=18, rango=None, color=COLOR_OTRA):
    """Dibuja y codifica. `solo_frames`: lista de índices para guardar fotogramas sueltos
    (devuelve las imágenes) en lugar de hacer el video."""
    W, H = enc.W, enc.H
    n = tray["pos"].shape[1]
    total = int(segundos * fps)
    rng = np.random.default_rng(7)
    fase = rng.uniform(0, 2 * math.pi, size=(n, 2))
    est_np = np.asarray(estatica, np.float32) / 255.0
    est_rgb, est_a = est_np[..., :3], est_np[..., 3:4]
    paso = 52.0 / total
    sub = 3
    doy0 = tray["semanas"][0] * 7 + 1
    gain = 1.15 * intensidad * (6000.0 / n) * (W * H) / (1080.0 * 1920.0)   # misma luz a cualquier tamaño
    C = color_rgb(color) if isinstance(color, str) else np.asarray(color, np.float32)
    C_claro = C + (1 - C) * 0.55          # núcleos de las zonas densas, casi blancos
    proc = None
    if solo_frames is None:
        proc = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                                 "-s", "%dx%d" % (W, H), "-r", str(fps), "-i", "-",
                                 "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", str(crf),
                                 "-preset", "medium", "-movflags", "+faststart", salida],
                                stdin=subprocess.PIPE)
    frames = solo_frames if solo_frames is not None else (range(*rango) if rango else range(total))
    salidas = []
    cache = {}

    def pos_frame(f):
        if f not in cache:
            cache[f] = posicion_en(tray, max(f, 0) * paso, fase)
            if len(cache) > estela + 4:
                cache.pop(min(cache))
        return cache[f]

    for i, f in enumerate(frames):
        A = np.zeros((H, W), np.float32)
        cabeza = np.zeros((H, W), np.float32)
        prev = pos_frame(f)
        _salpicar(cabeza, prev[:, 0], prev[:, 1], np.ones(n, np.float32))
        for k in range(1, estela):
            cur = pos_frame(f - k)
            wk = (1 - k / float(estela)) ** 1.6
            for j in range(sub):
                t = j / float(sub)
                p = prev * (1 - t) + cur * t
                _salpicar(A, p[:, 0], p[:, 1], np.full(n, wk / sub, np.float32))
            prev = cur
        brillo = (A * 1.0 + cabeza * 1.6)
        halo = ndimage.gaussian_filter(A + cabeza, 1.4) * 1.3
        nube = ndimage.zoom(ndimage.gaussian_filter(ndimage.zoom(A + cabeza, 0.25, order=1), 5.0),
                            4, order=1)[:H, :W] * 1.1
        if nube.shape != (H, W):
            nube = np.pad(nube, ((0, H - nube.shape[0]), (0, W - nube.shape[1])))
        L = 1 - np.exp(-(brillo * 2.2 + halo + nube) * gain)
        Lb = 1 - np.exp(-(brillo * 0.12 + nube * 0.30) * gain * 0.35)
        col = L[..., None] * C + Lb[..., None] * (C_claro - C)
        img = bg + (1 - bg) * np.clip(col, 0, 1)
        img = img * (1 - est_a) + est_rgb * est_a
        out = Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8), "RGB")
        doy = int((doy0 - 1 + f * paso * 7) % 365) + 1
        rel = capa_reloj(W, H, doy, dir_fuentes)
        out.paste(rel, (0, 0), rel)
        if proc is not None:
            proc.stdin.write(out.tobytes())
        else:
            salidas.append(out)
        if progreso and (i % 10 == 0):
            progreso((i + 1) / len(frames), "fotograma %d de %d" % (i + 1, len(frames)))
    if proc is not None:
        proc.stdin.close(); proc.wait()
        return salida
    return salidas


def creditos_texto(datos, especie_cientifico, extra=None):
    a1, a2 = datos.get("anios", ("", ""))
    lineas = ["Datos: registros de %s vía GBIF.org (sobre todo eBird), %s–%s, consultados %s; CC0, CC BY y CC BY-NC" %
              (especie_cientifico, a1, a2, datos.get("consultado", "")),
              "Relieve: Natural Earth · Costas y fronteras: GSHHG · @elisaurysuárez"]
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


def alturas_dem(picos=PICOS, radio_m=300):
    """Altura de cada pico leída del DEM Copernicus GLO-90 (AWS Open Data, sin clave):
    el valor máximo en un radio de ~300 m alrededor del punto."""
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
             color=None):
    capas = dict(capas or {})
    datos = limpiar_datos(datos)
    if len(datos["lat"]) < 300:
        raise ValueError("Quedan solo %d registros con coordenadas válidas en las Américas; "
                         "prueba otros años u otra especie." % len(datos["lat"]))
    enc = encuadre_auto(datos, W, H)
    px_, py_ = enc.a_px(datos["lon"], datos["lat"])
    dentro = int((np.isfinite(px_) & np.isfinite(py_) & (px_ >= 0) & (px_ < W) & (py_ >= 0) & (py_ < H)).sum())
    diag = {"version": VERSION, "registros_validos": int(len(datos["lat"])), "dentro_del_mapa": dentro,
            "centro": (round(enc.lat_c, 2), round(enc.lon_c, 2)), "alto_km": int(enc.alto_m / 1000)}
    print("Diagnóstico (v%s): %d registros válidos, %d dentro del mapa; centro %.1f, %.1f; alto del mapa %d km"
          % (VERSION, diag["registros_validos"], dentro, enc.lat_c, enc.lon_c, diag["alto_km"]))
    if progreso: progreso(0.05, "fondo")
    bg, tierra = fondo(enc)
    if progreso: progreso(0.15, "densidades semanales")
    dens = densidades_semanales(datos, enc, tierra=tierra)
    if progreso: progreso(0.25, "trayectorias (transporte óptimo, semana a semana)")
    tray = trayectorias(dens, n=n, semana_ini=semana_ini)
    if color is None:
        color = next((v[2] for v in ESPECIES.values() if v[0] == cientifico), COLOR_OTRA)
    info = {"nombre": nombre, "cientifico": cientifico, "n_registros": int(len(datos["lat"])),
            "color": color_rgb(color), "color_hex": color,
            "creditos": creditos_texto(datos, cientifico), "foto": foto,
            "foto_credito": foto_credito, "marca_prueba": marca_prueba}
    if capas.get("picos"):
        if progreso: progreso(0.3, "alturas de los picos (DEM Copernicus GLO-90)")
        info["alturas_picos"] = alturas_dem()
        info["creditos"][0] += " · Alturas: Copernicus GLO-90"
    capas["dir_fuentes"] = dir_fuentes
    est = capa_estatica(enc, capas, info)
    diag["semanas_rellenas"] = len(dens.get("semanas_rellenas", []))
    return {"enc": enc, "bg": bg, "tray": tray, "estatica": est, "info": info, "dens": dens, "color": color,
            "diag": diag}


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
