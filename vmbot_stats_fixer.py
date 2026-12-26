
# VMBOT-STATS FIXER - Ajustes y correcciones durante el repaso del bot

import pywikibot
from pywikibot import pagegenerators
import wikitextparser as wtp
import re
from datetime import date, datetime, timedelta, timezone
from vmbot_stats_t1_crawl import _param, _nombre_plantilla, leer_ediciones_con_etiqueta
from vmbot_stats_config import LOG_CIERRES, TAG_171

# _____________________________________ Prórrogas de consultas de borrado _____________________________________
# Cuando un bibliotecario prorroga una consulta se crea (por sust:) {{admin|nombre|_cdbext}}, etiquetado.
# Se leen las ediciones etiquetadas nuevas, de cambios recientes (desde la marca en en datalog).
# En cada consulta prorrogada, se hacen dos comprobaciones sobre {{ActualCDB}}, en UNA sola modificación del texto y UN guardado
#   1) fecha de cierre (parámetros 6, 7 y 8 = año, mes y día) = fecha de la prórroga (la de la edición etiquetada, en UTC)
#   2) fecha de apertura (parámetros 2, 3 y 4) = fecha de creación de la página (primera edición, en UTC)
# Si todo está ya como debe, la consulta no se toca. La marca solo avanza hasta donde se ha procesado todo.

MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre")
ARGS_APERTURA = ("2", "3", "4")
ARGS_CIERRE = ("6", "7", "8")
MARCA_PRORROGA = re.compile(r'<!--cdb-prórroga--(\d{14})-->')
RESUMEN_PRORROGA = "Bot: Realizando ajustes tras prórroga."
RESUMEN_MARCA = "Bot: Actualizando fecha de prórroga consultas."

class SinActualCDB(ValueError):
    pass

def _utc(ts):
    return ts.replace(tzinfo=timezone.utc) if ts.tzinfo is None else ts.astimezone(timezone.utc)

def _fecha_en(plantilla, pos_año, pos_mes, pos_día):
    """date de tres parámetros de la plantilla (año, mes en letra o en número, día); None si no se pueden interpretar."""
    año, mes, día = (re.sub(r'<!--[\s\S]*?-->|\[\[|\]\]|\'{2,}', '', _param(plantilla, n)).strip().casefold() for n in (pos_año, pos_mes, pos_día))
    if mes in MESES:
        mes = MESES.index(mes) + 1
    try:
        return date(int(año), int(mes), int(día))
    except (ValueError, TypeError):
        return None

def _poner_fecha(plantilla, posiciones, fecha):
    pos_año, pos_mes, pos_día = posiciones
    plantilla.set_arg(pos_año, str(fecha.year))
    plantilla.set_arg(pos_mes, MESES[fecha.month - 1])
    plantilla.set_arg(pos_día, str(fecha.day))

def _fecha_creación(page):
    """Función sin argumentos que da la fecha de creación (UTC) de la página. Solo consulta el historial al llamarla, y no lo consulta si la página tiene una sola edición (la creación es esa edición, que ya está cargada con la página)."""
    rev = page.latest_revision
    if getattr(rev, "parentid", None) == 0:        # sin "edición padre": la página tiene una sola edición
        return lambda: _utc(rev.timestamp).date()
    def creación():
        try:
            return _utc(page.oldest_revision.timestamp).date()       # una consulta (primera edición del historial)
        except Exception as e:
            print(f"-> AVISO [{page.title()}]: no se puede leer el historial ({e}); no se comprueba la fecha de apertura.")
            return None
    return creación

def aplicar_fecha_cierre(texto, fecha_prórroga, fecha_creación=None):
    """ texto_nuevo, o None si no hay nada que cambiar. Dos comprobaciones sobre {{ActualCDB}}, en UNA sola modificación del texto:
         1- fecha de cierre (parámetros 6, 7 y 8) distinta de fecha_prórroga -> se pone fecha_prórroga.
         2- si se da fecha_creación (funcion sin argumentos qu e devuelve la fecha de creación de la página, o None): si la fecha de apertura (param. 2, 3 y 4) no coincide con ella, se ajusta. fecha_creación solo se llama si la fech ade apertura se puede interpretar.
        Sin {{ActualCDB}} lanza SinActualCDB. """
    parsed = wtp.parse(texto)                # sin quitar comentarios: el texto se vuelve a escribir entero
    actual = next((t for t in parsed.templates if _nombre_plantilla(t) == "actualcdb"), None)
    if actual is None:
        raise SinActualCDB("sin {{ActualCDB}}")
    cambiado = False
    if _fecha_en(actual, *ARGS_CIERRE) != fecha_prórroga:
        _poner_fecha(actual, ARGS_CIERRE, fecha_prórroga)
        cambiado = True
    if fecha_creación is not None:
        apertura = _fecha_en(actual, *ARGS_APERTURA)
        creación = fecha_creación() if apertura is not None else None
        if creación is not None and creación != apertura:
            _poner_fecha(actual, ARGS_APERTURA, creación)
            cambiado = True
    return str(parsed) if cambiado else None

def _guardar_marca(backlog, marca):
    """ Pone la marca cdb-prórroga (se vuelve a leer la página para no pisar lo que haya cambiado entretanto). """
    try:
        texto = backlog.get(force=True)
    except pywikibot.exceptions.NoPageError:
        texto = ""
    línea = f"<!--cdb-prórroga--{marca}-->"
    if MARCA_PRORROGA.search(texto):
        nuevo = MARCA_PRORROGA.sub(línea, texto, count=1)
    else:
        nuevo = texto.rstrip("\n") + f"\n\n{línea}\n"
    if nuevo == texto:
        return
    backlog.text = nuevo
    backlog.save(summary=RESUMEN_MARCA, minor=True)

def fechar_consultas_prueba(site, *_):
    """ Lee las ediciones con la etiqueta de prórrogas desde la marca cdb-prórroga y aplica aplicar_fecha_cierre en cada consulta prorrogada (con la fecha de su prórroga más reciente). UN guardado por consulta y solo si algo cambia. Si una consulta falla, la marca no pasa de ella y se reintenta en la próxima pasada (los demás argumentos que pasa el principal ya no se usan). """
    backlog = pywikibot.Page(site, LOG_CIERRES)
    marca = MARCA_PRORROGA.search(backlog.text)
    desde = marca.group(1) if marca else ""
    if not desde:
        print(f"-> AVISO: falta la marca <!--cdb-prórroga--AAAAMMDDHHMMSS--> en [[{LOG_CIERRES}]]; no se revisan prórrogas.")
        return
    desde_dt = datetime.strptime(desde, "%Y%m%d%H%M%S")
    try:
        entradas = [(ts, t) for ts, t in leer_ediciones_con_etiqueta(site, TAG_171, desde, 4) if ts > desde_dt]
    except Exception as e:
        print(f"-> ERROR al leer las ediciones con la etiqueta «{TAG_171}»: {e}. La marca no cambia.")
        return
    if not entradas:
        print(f"-> Sin prórrogas nuevas (etiqueta «{TAG_171}») desde {desde}.")
        return
    última = {}                                    # título -> fecha de su prórroga más reciente (entradas de más antigua a más reciente)
    for ts, título in entradas:
        última[título] = ts
    print(f"-> {len(entradas)} edición(es) nueva(s) con la etiqueta «{TAG_171}» desde {desde}: {len(última)} consulta(s).")
    páginas = [pywikibot.Page(site, t) for t in última]
    fecha_de = {p.title(): última[t] for p, t in zip(páginas, última)}
    n, fallo = 0, None
    for page in pagegenerators.PreloadingGenerator(páginas):
        título = page.title()
        ts = fecha_de[título]
        try:
            if not page.exists():
                print(f"-> AVISO [{título}]: la página ya no existe; se omite.")
                continue
            nuevo = aplicar_fecha_cierre(page.text, ts.date(), _fecha_creación(page))
            if nuevo is None:
                continue
            page.text = nuevo
            page.save(summary=RESUMEN_PRORROGA, minor=True)
            print(f"-> [{título}]: {RESUMEN_PRORROGA}")
            n += 1
        except SinActualCDB:
            print(f"-> AVISO [{título}]: prorrogada pero sin " + "{{ActualCDB}}" + "; se omite.")
        except Exception as e:
            print(f"Error en {título}: {e}. Se reintentará en la próxima pasada.")
            fallo = ts if fallo is None else min(fallo, ts)
    hasta = fallo - timedelta(seconds=1) if fallo is not None else max(ts for ts, _ in entradas)
    if hasta > desde_dt:
        try:
            _guardar_marca(backlog, hasta.strftime("%Y%m%d%H%M%S"))
        except Exception as e:
            print(f"-> ERROR al guardar la marca en [[{LOG_CIERRES}]]: {e}. Se repetirá el trabajo en la próxima pasada (sin efectos duplicados).")
    if not n:
        print("-> Sin cambios.")