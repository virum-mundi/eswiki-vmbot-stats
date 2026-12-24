
# Procedimientos en páginas de discusión de usuario (de momento, el paso 3 de t1)

import re
from datetime import datetime, timedelta
import pywikibot
from pywikibot import pagegenerators
from vmbot_stats_t1_crawl import leer_ediciones_con_etiqueta
from vmbot_stats_config import TAG_175
import wikitextparser as wtp

# Oeticiones de desbloqueo resueltas, a partir del etiquetado en el historial:
# Se leen ediciones etiquetadas desd ela marca, se lee la página (no la diff) de cada entrada y se cuenta cada plantilla cuya marca (parámetro 5) cae en la ventana.
# Hay 2 marcas, una por cada página que se escribe, para que ningua cuente dos veces aunque falle el guardado de la otra:
#   - tabla de estadísticas: /Fechas (DESBLOQ), que ya se guarda en la misa edición que los puntos de la tabla;
#   - almacén: el comentario que se guarda en la misma edición que los contadores {{/datos}}.
# así una edición que está guardándose justo ahora (la etiqueta se aplica al guardar) cae siempre en la ejecución siguiente.

SOLAPE_REGISTRO = timedelta(hours=1)       # las ediciones etiquetadas se leen desde una hora antes de la marca, pero el filtro real es siempre "marca de la plantilla" >= "marca"
FORMATO = "%Y%m%d%H%M%S"
MARCA_ALMACÉN = re.compile(r"<!--Fecha--(\d{14})-->")


def leer_marca_almacén(texto):
    """Marca (14 dígitos) del comentario <!--Fecha--...--> del almacén, o None si falta."""
    m = MARCA_ALMACÉN.search(texto or "")
    return m.group(1) if m else None


def poner_marca_almacén(texto, marca):
    return MARCA_ALMACÉN.sub(f"<!--Fecha--{marca}-->", texto, count=1)


def contar_desbloqueos(site, desde_tabla, desde_almacén, hasta, años, normalizar, clave_resolución):
    """ Devuelve (t_desb_reg, p_desb, recuentos_almacén):
          t_desb_reg / p_desb: {administrador: n} del año actual / del año anterior (van a la tabla actual / a la archivada), solo plantillas con marca >= desde_tabla
          recuentos_almacén: {resolución: n} de ambos años, solo plantillas con marca >= desde_almacen
        desde_tabla, desde_almacén: marcas AAAAMMDDHHMMSS (None = esa página no cuenta nada). hasta: AAAAMMDDHHMMSS, exclusivo.
        años: (año actual, año anterior) como str; el año de cada desbloque es el de su marca. normalizar: so.normalizar. clave_resolución: la delscript principal.
        Si las ediciones etiquetadas no se pueden leer, devuelve todo vacio (y las marcas no avanzan, porque no se guarda nada)."""
    t_reg, p_prev, almacén = {}, {}, {}
    if not TAG_175:
        print("-> AVISO: TAG_175 sin definir en vmbot_stats_t1_utalk.py; se omite el paso 3.")
        return t_reg, p_prev, almacén
    marcas = [m for m in (desde_tabla, desde_almacén) if m]
    if not marcas:
        print("-> AVISO: ni /Fechas (DESBLOQ) ni el almacén tienen marca válida; se omite el paso 3.")
        return t_reg, p_prev, almacén
    desde = min(marcas)
    inicio = datetime.strptime(desde, FORMATO) - SOLAPE_REGISTRO
    try:
        entradas = leer_ediciones_con_etiqueta(site, TAG_175, inicio.strftime(FORMATO), 3)
    except Exception as e:
        print(f"-> ERROR al leer las ediciones con la etiqueta «{TAG_175}»: {e}. Se omite el paso 3.")
        return t_reg, p_prev, almacén
    páginas = {}                                   # título -> (página, fecha de su edición etiquetada más reciente)
    for ts, título in entradas:
        p = pywikibot.Page(site, título)
        if p.namespace().id == 3:                  # solo "Usuario discusión" (cubre también "Usuaria discusión" y otros alias)
            páginas[p.title()] = (p, ts)
    if not páginas:
        print(f"-> Sin ediciones con la etiqueta «{TAG_175}» desde {inicio.strftime(FORMATO)}.")
        return t_reg, p_prev, almacén
    print(f"-> {len(entradas)} edición(es) con la etiqueta «{TAG_175}»: {len(páginas)} página(s) de usuario.")
    for page in pagegenerators.PreloadingGenerator([p for p, _ in páginas.values()]):
        tit = page.title()
        try:
            n_pág = 0
            for t in wtp.parse(page.text).templates:
                if t.name.strip().lower() != "desbloqueo revisado":
                    continue
                args = {a.name.strip(): a.value.strip() for a in t.arguments}      # solo por nombre: sin depende del orden de escritura
                p3, p4, p5 = args.get("3", ""), args.get("4", ""), args.get("5", "")
                # una marca que no sean 14 dígitos (p.ej. un _regstatX antiguo) no cuenta
                if not (p4 and re.fullmatch(r"\d{14}", p5) and p5[:4] in años and p5 < hasta):
                    continue
                contó = False
                if desde_tabla and p5 >= desde_tabla:
                    adm = normalizar(p4)
                    destino = t_reg if p5[:4] == años[0] else p_prev
                    destino[adm] = destino.get(adm, 0) + 1
                    contó = True
                if desde_almacén and p5 >= desde_almacén:
                    clave = clave_resolución(p3)
                    if clave:
                        almacén[clave] = almacén.get(clave, 0) + 1
                    contó = True
                if contó:
                    n_pág += 1
            if n_pág:
                print(f"-> {tit}: {n_pág} desbloqueo(s) puntuado(s). [1]")
        except Exception as e:
            print(f"Error en {tit}: {e}. PUNTOS PENDIENTES (edición etiquetada {páginas[tit][1]:%Y-%m-%d %H:%M:%S}): añadir a mano.")
    return t_reg, p_prev, almacén