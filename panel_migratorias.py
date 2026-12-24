#@title 3. Panel: elige la especie y genera el video { display-mode: "form" }
import os, sys, io, time, importlib
import ipywidgets as w
from IPython.display import display, Video, Image as IImage, clear_output
sys.path.insert(0, "/content")
import aves_migratorias as am
importlib.reload(am)
print("aves_migratorias versión", am.VERSION)

CARPETA = "/content/aves_migratorias"
os.makedirs(CARPETA, exist_ok=True)
FUENTES = "/content/fuentes"
OTRA = "Otra especie (escribe el nombre científico)"
INICIOS = {"1 de julio": 26, "1 de agosto": 30, "1 de septiembre": 35, "1 de octubre": 39,
           "1 de enero": 0, "1 de abril": 13}
FORMATOS = {"Vertical 1080 × 1920 (reels)": (1080, 1920), "Horizontal 1920 × 1080": (1920, 1080),
            "Vertical 720 × 1280 (rápido)": (720, 1280)}

est = {"description_width": "150px"}
lay = w.Layout(width="520px")
TODAS = "Todos los grupos (%d especies)" % len(am.ESPECIES)
grupo = w.Dropdown(options=[TODAS] + list(am.GRUPOS), description="Grupo", style=est, layout=lay)
especie = w.Dropdown(options=list(am.ESPECIES) + [OTRA], value="Zorzal de Bicknell",
                     description="Especie", style=est, layout=lay)
otra_cient = w.Text(placeholder="p. ej. Setophaga petechia", description="Nombre científico", style=est, layout=w.Layout(width="520px"))
otra_nombre = w.Text(placeholder="p. ej. Canario de manglar", description="Nombre en el mapa", style=est, layout=w.Layout(width="520px"))
anios = w.IntRangeSlider(value=(2018, 2025), min=2000, max=2026, description="Años de registros", style=est, layout=lay)
corregir = w.Checkbox(value=True, description="Corregir por dónde se observa más (reportes de todas las aves en GBIF)",
                      layout=w.Layout(width="600px"))
formato = w.Dropdown(options=list(FORMATOS), description="Formato", style=est, layout=lay)
inicio = w.Dropdown(options=list(INICIOS), value="1 de agosto", description="Empieza el", style=est, layout=lay)
duracion = w.IntSlider(value=55, min=15, max=90, description="Duración (s)", style=est, layout=lay)
particulas = w.IntSlider(value=8000, min=2000, max=12000, step=500, description="Aves dibujadas", style=est, layout=lay)
estela = w.IntSlider(value=26, min=6, max=40, description="Largo de la estela", style=est, layout=lay)
salida_tipo = w.Dropdown(options=["MP4", "GIF", "MP4 y GIF"], value="MP4", description="Salida", style=est, layout=lay)
gif_ancho = w.IntSlider(value=480, min=320, max=720, step=20, description="Ancho del GIF (px)", style=est, layout=w.Layout(width="520px"))
gif_fps = w.IntSlider(value=12, min=8, max=20, description="Cuadros/s del GIF", style=est, layout=w.Layout(width="520px"))
gif_seg = w.IntSlider(value=20, min=8, max=90, description="Duración del GIF (s)", style=est, layout=w.Layout(width="520px"))
gif_nota = w.HTML("<small>El GIF pesa mucho más que el MP4: unos 7 MB por cada 10 s a 480 px y 12 cuadros/s. "
                  "Si dura menos que el video, la animación va más rápida.</small>")
color_estela = w.ColorPicker(concise=False, value=am.ESPECIES["Zorzal de Bicknell"][2], description="Color de las estelas",
                             style=est, layout=w.Layout(width="360px"))
nota_color = w.HTML()
intensidad = w.FloatSlider(value=1.0, min=0.4, max=2.5, step=0.1, description="Brillo", style=est, layout=lay)
c_pueblos = w.Checkbox(value=True, description="Pueblos y ciudades")
c_picos = w.Checkbox(value=True, description="Picos (altura del DEM)")
c_montanas = w.Checkbox(value=True, description="Montañas")
c_rios = w.Checkbox(value=True, description="Ríos")
c_fronteras = w.Checkbox(value=True, description="Fronteras")
c_mares = w.Checkbox(value=True, description="Nombres de mares")
c_foto = w.Checkbox(value=True, description="Foto de iNaturalist (licencia abierta)")
subir = w.FileUpload(accept="image/*", multiple=False, description="O sube tu foto")
credito_foto = w.Text(placeholder="Foto: tu nombre", description="Crédito de tu foto", style=est, layout=lay)
b_vista = w.Button(description="Vista previa (3 fotogramas)", button_style="info", layout=w.Layout(width="250px"))
b_video = w.Button(description="Generar video", button_style="success", layout=w.Layout(width="250px"))
barra = w.FloatProgress(value=0, min=0, max=1, layout=w.Layout(width="520px"))
estado = w.Label("Listo.")
salida = w.Output()


def avisar(frac, txt):
    barra.value = min(max(frac, 0), 1)
    estado.value = txt


def elegir():
    if especie.value == OTRA:
        c = otra_cient.value.strip()
        if not c:
            raise ValueError("Escribe el nombre científico.")
        return (otra_nombre.value.strip() or c), c
    return especie.value, am.ESPECIES[especie.value][0]


_prep = {}


def preparar_todo():
    """Prepara el mapa; si nada cambió desde la vista previa, reutiliza lo ya calculado."""
    foto_subida = b""
    if subir.value:
        v = subir.value[0] if isinstance(subir.value, (list, tuple)) else list(subir.value.values())[0]
        foto_subida = bytes(v["content"])
    llave = (elegir(), anios.value, corregir.value, formato.value, inicio.value, particulas.value, color_estela.value,
             c_pueblos.value, c_picos.value, c_montanas.value, c_rios.value, c_fronteras.value, c_mares.value,
             c_foto.value, hash(foto_subida), credito_foto.value)
    if _prep.get("llave") != llave:
        _prep.clear()
        _prep["p"] = _preparar(foto_subida); _prep["llave"] = llave
    return _prep["p"]


def _preparar(foto_subida):
    nombre, cient = elegir()
    W, H = FORMATOS[formato.value]
    datos = am.descargar_gbif(cient, anios.value[0], anios.value[1], carpeta=CARPETA,
                              progreso=lambda f, t: avisar(0.3 * f, t))
    total = int(datos["n"].sum())
    print("%s: %d registros en las Américas (%d-%d)" % (cient, total, anios.value[0], anios.value[1]))
    foto, cred = None, None
    if foto_subida:
        from PIL import Image
        foto = Image.open(io.BytesIO(foto_subida))
        cred = credito_foto.value.strip() or None
    elif c_foto.value:
        avisar(0.32, "Buscando foto en iNaturalist")
        foto, cred = am.foto_inat(cient)
    capas = {"ciudades": c_pueblos.value, "picos": c_picos.value, "montanas": c_montanas.value,
             "rios": c_rios.value, "fronteras": c_fronteras.value, "mares": c_mares.value}
    p = am.preparar(datos, nombre, cient, W=W, H=H, n=particulas.value, semana_ini=INICIOS[inicio.value],
                    capas=capas, dir_fuentes=FUENTES, foto=foto, foto_credito=cred, color=color_estela.value,
                    corregir=corregir.value, carpeta=CARPETA,
                    progreso=lambda f, t: avisar(0.3 + 0.2 * f, t))
    p["nombre"], p["cient"] = nombre, cient
    dg = p["diag"]
    print("Diagnóstico v%s: %d válidos, %d dentro del mapa, centro %s, alto %d km, %d semanas rellenas"
          % (dg["version"], dg["registros_validos"], dg["dentro_del_mapa"], dg["centro"], dg["alto_km"],
             dg["semanas_rellenas"]))
    return p


def vista(_):
    with salida:
        clear_output()
        try:
            p = preparar_todo()
            total = duracion.value * 30
            frs = [int(total * x) for x in (0.15, 0.30, 0.80)]
            ims = am.render_video(p["tray"], p["enc"], p["bg"], p["estatica"], None, segundos=duracion.value,
                                  estela=estela.value, dir_fuentes=FUENTES, intensidad=intensidad.value,
                                  solo_frames=frs, color=p["color"], grafico=p["grafico"], progreso=lambda f, t: avisar(0.5 + 0.5 * f, t))
            from PIL import Image
            ww, hh = ims[0].size
            k = 360.0 / max(ww, hh) * (1.6 if hh > ww else 1.0)
            hoja = Image.new("RGB", (int(ww * k) * 3, int(hh * k)))
            for i, im in enumerate(ims):
                hoja.paste(im.resize((int(ww * k), int(hh * k))), (i * int(ww * k), 0))
            ruta = os.path.join(CARPETA, "vista_previa_%s.jpg" % p["cient"].replace(" ", "_"))
            hoja.save(ruta, quality=90)
            avisar(1, "Vista previa lista: %s" % ruta)
            display(IImage(ruta))
        except Exception as e:
            avisar(0, "Error: %s" % e)
            raise


def video(_):
    with salida:
        clear_output()
        try:
            p = preparar_todo()
            W, H = FORMATOS[formato.value]
            ruta = os.path.join(CARPETA, "migracion_%s_%d_%d_%dx%d.mp4" % ((p["cient"].replace(" ", "_"),) + tuple(anios.value) + (W, H)))
            ruta_gif = ruta[:-4] + ".gif"
            t0 = time.time()
            am.render_video(p["tray"], p["enc"], p["bg"], p["estatica"], ruta, segundos=duracion.value,
                            estela=estela.value, dir_fuentes=FUENTES, intensidad=intensidad.value, color=p["color"], grafico=p["grafico"],
                            progreso=lambda f, t: avisar(0.5 + 0.5 * f, t + "  (%.0f s)" % (time.time() - t0)))
            listos = []
            if salida_tipo.value in ("GIF", "MP4 y GIF"):
                avisar(0.99, "Haciendo el GIF")
                mb = am.mp4_a_gif(ruta, ruta_gif, gif_ancho.value, gif_fps.value, gif_seg.value)
                listos.append(ruta_gif)
                display(IImage(ruta_gif))
                print("GIF: %s (%.1f MB)" % (ruta_gif, mb))
            if salida_tipo.value in ("MP4", "MP4 y GIF"):
                listos.append(ruta)
                display(Video(ruta, embed=True, width=360 if H > W else 640))
            elif os.path.exists(ruta):
                os.remove(ruta)
            avisar(1, "Listo: " + ", ".join(os.path.basename(x) for x in listos))
            try:
                from google.colab import files
                for x in listos:
                    files.download(x)
            except Exception:
                pass
        except Exception as e:
            avisar(0, "Error: %s" % e)
            raise


b_vista.on_click(vista)
b_video.on_click(video)


def ver_otra(*_):
    otra_cient.layout.display = otra_nombre.layout.display = ("" if especie.value == OTRA else "none")
    if especie.value == OTRA:
        color_estela.value = am.COLOR_OTRA
        nota_color.value = "<small>Elige un color vivo, de ser posible el del ave.</small>"
    else:
        color_estela.value = am.ESPECIES[especie.value][2]
        nota_color.value = "<small>Color: %s. Puedes cambiarlo.</small>" % am.ESPECIES[especie.value][3]


especie.observe(ver_otra, "value"); ver_otra()


def cambiar_grupo(*_):
    especie.options = (list(am.ESPECIES) if grupo.value == TODAS else am.GRUPOS[grupo.value]) + [OTRA]
    especie.value = especie.options[0]


grupo.observe(cambiar_grupo, "value")


def ver_gif(*_):
    v = "" if salida_tipo.value != "MP4" else "none"
    for x in (gif_ancho, gif_fps, gif_seg, gif_nota):
        x.layout.display = v


salida_tipo.observe(ver_gif, "value"); ver_gif()

display(w.VBox([
    w.HTML("<h3 style='margin:4px 0'>Aves migratorias que llegan a República Dominicana</h3>"),
    grupo, especie, otra_cient, otra_nombre, anios, corregir,
    w.HTML("<b>Video</b>"), formato, inicio, duracion, particulas, estela, w.HBox([color_estela, nota_color]), intensidad,
    salida_tipo, gif_ancho, gif_fps, gif_seg, gif_nota,
    w.HTML("<b>Capas del mapa</b>"),
    w.HBox([c_pueblos, c_picos, c_montanas]), w.HBox([c_rios, c_fronteras, c_mares]),
    w.HTML("<b>Foto de la tarjeta</b>"), c_foto, w.HBox([subir, credito_foto]),
    w.HBox([b_vista, b_video]), barra, estado, salida]))

