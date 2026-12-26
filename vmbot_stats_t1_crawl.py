
# 1. MOTOR BARRIDO DE CATEGORÍAS EN CURSO - PASOS 2 (CDB) y 3 (CAB)
# 1a. Se compara con las páginas de control en el espacio del bot (ausencia vs. presencia).
# 2. Función de repaso de historiales con etiquetas generadas por el filtro.

# He cambiado el formao en backlog - ajustar (borrar este comentario más adelante)

import pywikibot
from pywikibot import pagegenerators
import wikitextparser as wtp
import re
from datetime import datetime
from pywikibot.data import api
import vmbot_stats_t1_sysop as so
import vmbot_stats_t1_archv as ar

def _param(plantilla, nombre):
    for a in plantilla.arguments:
        if a.name.strip() == nombre:
            return a.value.strip()
    return ""

def _nombre_plantilla(t):
    """'ActualCDB' / 'Plantilla:ActualCDB' -> 'actualcdb'."""
    n = t.name.replace("_", " ").strip().lower()
    return re.sub(r'^(plantilla|template)\s*:\s*', '', n)

#_________________________ Página de control compartida: un bloque de comentario por barrido y UN solo guardado _________________________
# Usuario:VMBot-Stats/backlog tiene {{../AvisoLog|tipo=log}} arriba (a mano; el bot no lo toca) y, para cada barrido, un bloque de comentario
# Los barridos NO guardan nada: apuntan en PáginaControl las líneas de su bloque y main llam a guardar()  una sola vez.

def _bloque(texto, título):
    """(inicio, fin) del cuerpo del bloque <!-- título -- ... --> (lo que hay entre los marcadors), o None si no existe."""
    m = re.search(r'<!--[ \t]*' + re.escape(título) + r'[ \t]*--[ \t]*\n(.*?)-->', texto, re.S)
    return (m.start(1), m.end(1)) if m else None

def _líneas_bloque(cuerpo):
    """Una página por línea. Se acepta '*' delante (formato anterior)."""
    return [re.sub(r'^\*\s*', '', ln.strip()) for ln in cuerpo.split('\n') if ln.strip()]

def leer_viñetas(texto, título, prefijo_ruta):
    """Títulos completos de las páginas del bloque (lo que había abierto en la ejecución anterior)."""
    sec = _bloque(texto, título)
    return {prefijo_ruta + ln for ln in _líneas_bloque(texto[sec[0]:sec[1]])} if sec else set()

def _sin_cierre(líneas):
    return [ln for ln in líneas if '-->' not in ln]

def contar_cambios(texto, título, líneas):
    """ Líneas añadidas + líneas quitadas en el bloque respecto a lo que hay en "texto".
        Si una línea sale y otra entra son dos cambios (no uno, como mostraría una diff). """
    sec = _bloque(texto, título)
    antes = set(_líneas_bloque(texto[sec[0]:sec[1]])) if sec else set()
    después = set(_sin_cierre(líneas))
    return len(después - antes) + len(antes - después)

def poner_viñetas(texto, título, líneas):
    """Texto con las líneas del bloque cambiadas (el resto de la página no se toca). None si no hay nada que cambiar."""
    líneas = _sin_cierre(líneas)
    sec = _bloque(texto, título)
    if sec:
        if set(_líneas_bloque(texto[sec[0]:sec[1]])) == set(líneas):    # solo cambiar el orden no merece un guardado
            return None
        return texto[:sec[0]] + "".join(ln + "\n" for ln in líneas) + texto[sec[1]:]
    if not líneas:
        return None
    return texto.rstrip("\n") + f"\n\n<!-- {título} --\n" + "".join(ln + "\n" for ln in líneas) + "-->\n"

MARCHA_LENTA = re.compile(r'<!--marcha-lenta--(\d{10})-->')

class PáginaControl:
    """ La página de control se  lee una vez al empezar;
        cada barrido consulta su bloque con abiertas() y anota con apuntar() lo que quiere dejar en él.
        guardar() hace el único guardado de tods la ejecución. """
    def __init__(self, site, título):
        self.pag = pywikibot.Page(site, título)
        self.texto = self.pag.text                    # una página inexistente da "": no hace falta exists() (otra consulta)
        self.pendientes = {}                          # {nombre del bloque: [líneas]}
        self.marca = None                             # AAAAMMDDHH de la pasada lenta

    def abiertas(self, título_sección, prefijo_ruta):
        return leer_viñetas(self.texto, título_sección, prefijo_ruta)

    def apuntar(self, título_sección, viñetas):
        self.pendientes[título_sección] = viñetas

    def apuntar_marca(self, marca):
        self.marca = marca

    def guardar(self):
        """ Un único guardado. Se vuelve a leer la página y los cambios de cada sección se aplican sobre ese texto, así no se pisa lo que haya podido editar otro proceso mientras tanto.
            Devuelve True sí ha guardado. """
        if not self.pendientes and not self.marca:
            return False
        try:
            texto = self.pag.get(force=True)
        except pywikibot.exceptions.NoPageError:
            texto = ""
        nuevo, cambios = texto, 0
        for título, viñetas in self.pendientes.items():
            cambiado = poner_viñetas(nuevo, título, viñetas)
            if cambiado is not None:
                cambios += contar_cambios(nuevo, título, viñetas)      # líneas añadidas + quitadas (antes de sustituir el texto)
                nuevo = cambiado
        self.pendientes = {}
        if self.marca:
            línea = f"<!--marcha-lenta--{self.marca}-->"
            if línea not in nuevo:
                if MARCHA_LENTA.search(nuevo):
                    nuevo = MARCHA_LENTA.sub(línea, nuevo, count=1)
                else:
                    nuevo = nuevo.rstrip("\n") + f"\n\n{línea}\n"
                cambios += 1
            self.marca = None
        if not cambios:
            return False
        palabra = "cambio realizado" if cambios == 1 else "cambios realizados"
        self.pag.text = nuevo
        self.pag.save(summary=f"Bot: Actualizando control de procesos en curso: {cambios} {palabra}.", minor=True)
        return True

#_________________________ Multiconsultas: al cerrar una CdB con consultas adicionales en {{aCdb}} _________________________
# Si {{aCdb}} tiene parámetros sin nombre o con nombre numérico (1, 2, 3...), la consulta es una multiconsulta y, al cerrarse:
#   - si no existe la categoría "Categoría:Wikipedia:Multiconsulta/nombre de la consulta", se crea con {{Categoría de multiconsulta}} como único contenido;
#   - por cada parámetro adicional, si no existe prefijo de CdB o texto del parámetro, se crea con {{sust:multicdb|<nombre de la consulta>}};
#   - la propia consulta se guarda una sola vez (repaso_cierre): con los ajustes del texo, si los hay, o sin cambios (edición nula) si no, para que se actualicen sus categorías y enlaces.
# Cualquier otro parámetro con nombre de {{aCdb}} se ignora. Un fallo no interrumpe el barrido ni los recuentos: imprime en el log (no se reintenta - lo he eliminado).
PREFIJO_CAT_MULTI = "Categoría:Wikipedia:Multiconsulta/"      # pywikibot.Category exige el prefijo "Categoría:" en el título
TEXTO_CAT_MULTI = "{{Categoría de multiconsulta}}"

def parámetros_multiconsulta(parsed):
    """ Valores de los parámetros sin nombre o con nombre numérico de {{aCdb}}, por orden numérico y sin repetir ('_' -> espacio).
        wikitextparser d a los parámetros sin nombre su posición como nombre, así que basta mirar que el nombre sean digitos. """
    acdb = next((t for t in parsed.templates if _nombre_plantilla(t) == "acdb"), None)
    if acdb is None:
        return []
    pares = []
    for a in acdb.arguments:
        nombre = a.name.strip()
        if nombre.isdigit():
            valor = re.sub(r'\s+', ' ', a.value.replace("_", " ")).strip()
            if valor:
                pares.append((int(nombre), valor))
    out = []
    for _, valor in sorted(pares, key=lambda x: x[0]):
        if valor not in out:
            out.append(valor)
    return out

def _crear_página(pág, texto, resumen):
    """Crea la página (createonly: si alguien la crea mientras tanto, no se pisa). Los fallos solo se avisan."""
    try:
        pág.text = texto
        pág.save(summary=resumen, minor=False, createonly=True)
        print(f"   creada [[{pág.title()}]].")
    except Exception as e:
        print(f"   ERROR al crear [[{pág.title()}]]: {e}. Revisar a mano.")

def crear_multiconsulta(site, page, prefijo_ruta, parsed):
    """ Crea la categoría de la multiconsulta y las consultas adicionales que falten (otras páginas). NO guarda la propia consulta:
        eso lo hace repaso_cierre, en un único guardado. Devuelve True si {{aCdb}} tiene consultas adicionales (aunque algo falle al crearlas).
        page: la consulta recién cerrada; parsed: su texto ya analiado (sin comentarios)."""
    título = page.title()
    extras = []
    try:
        extras = parámetros_multiconsulta(parsed)
        if not extras:
            return False
        nombre = título[len(prefijo_ruta):] if título.startswith(prefijo_ruta) else título
        print(f"-> [{título}] es una multiconsulta: {len(extras)} consulta(s) adicional(es) en {{{{aCdb}}}}: {extras}")
        cat = pywikibot.Category(site, PREFIJO_CAT_MULTI + nombre)
        páginas = [pywikibot.Page(site, prefijo_ruta + e) for e in extras]
        list(pagegenerators.PreloadingGenerator([cat] + páginas))      # existencia de todas en una consulta
        if not cat.exists():
            _crear_página(cat, TEXTO_CAT_MULTI, f"Bot: Creando la categoría de la multiconsulta [[{título}]].")
        for pág in páginas:
            if not pág.exists():
                _crear_página(pág, "{{sust:multicdb|" + nombre + "}}", f"Bot: Creando consulta vinculada a [[{título}]].")
    except Exception as e:
        print(f"   ERROR en la multiconsulta de [[{título}]]: {e}. Revisar a mano (no se reintenta).")
    return bool(extras)

def procesar_multiconsulta(site, page, prefijo_ruta, parsed):
    """Para usar sola (script auxiliar): crea lo que falte y guarda sin cambios la consulta (edición nula)."""
    if crear_multiconsulta(site, page, prefijo_ruta, parsed):
        try:
            page.touch()
            print(f"   [[{page.title()}]] guardada sin cambios.")
        except Exception as e:
            print(f"   ERROR al guardar sin cambios [[{page.title()}]]: {e}. Revisar a mano.")

#_________________________ Ajustes del texto de la consulta cerrada (se guardan junto con el resto, en UN solo guardado) _________________________
# Código de cierre (parámetro 9 de {{ActualCDB}}): si es uno de CÓDIGOS_CDB pero no está todo en mayúsculas, se pasa a mayúsculas.
RESUMEN_AJUSTES = "Bot: Ajustes de cierre."
CÓDIGOS_CDB = ("MANTENER", "BORRAR", "NEUTRALIZAR", "FUSIONAR", "TRASLADAR", "SUSPENDIDA", "CANCELADA", "ARCHIVADA", "BORRARX")

def ajustar_texto_cierre(texto):
    """ (texto_nuevo, ajustes): los ajustes hechos. (None, []) si no hay nada que cambiar.
        Se trabaja sobre el texto completo (con comentarios), porque se vuelve a escribir entero. """
    parsed = wtp.parse(texto)
    ajustes = []
    actual = next((t for t in parsed.templates if _nombre_plantilla(t) == "actualcdb"), None)
    if actual is not None:
        arg = next((a for a in actual.arguments if a.name.strip() == "9"), None)
        if arg is not None:
            valor = arg.value.strip()
            if valor.upper() in CÓDIGOS_CDB and valor != valor.upper():
                arg.value = arg.value.replace(valor, valor.upper(), 1)           # conserva los espacios y saltos de línea de alrededor
                ajustes.append(f"código «{valor}» -> {valor.upper()}")
    return (str(parsed), ajustes) if ajustes else (None, [])

def repaso_cierre(site, page, prefijo_ruta, parsed):
    """ Todo lo que se hace sobre una consulta recién cerrada, con UN solo guardado de la propia consulta:
          - ajustes del texo (ajustar_texto_cierre): si hay alguno, la consulta se guarda una vez, con el resumen RESUMEN_AJUSTES;
          - multiconsulta ({{aCdb}} con parámetros adicionales): las otras páginas (categoría y consultas adicionales) se crean ANTED de ese guardado, que así también actualiza
            las categorías y enlaces de la consulta;
          - si no hay ajustes pero es una multiconsulta, el guardado es la edición nula (sin cambios, sin revisión nueva).
        Solo para consultas de borrado. Si la página no tiene {{ActualCDB}} con código por corregir ni {{aCdb}} con parámetros adicionales, no hace nada: ni lee ni escribe. """
    título = page.title()
    texto_nuevo, lista = None, []
    try:
        texto_nuevo, lista = ajustar_texto_cierre(page.text)
    except Exception as e:
        print(f"-> ERROR al ajustar el cierre de [[{título}]]: {e}. Revisar a mano.")
    es_multi = crear_multiconsulta(site, page, prefijo_ruta, parsed)
    try:
        if texto_nuevo is not None:
            page.text = texto_nuevo
            page.save(summary=RESUMEN_AJUSTES, minor=True)
            print(f"-> [[{título}]] guardada una vez con los ajustes ({'; '.join(lista)}).")
        elif es_multi:
            page.touch()
            print(f"   [[{título}]] guardada sin cambios.")
    except Exception as e:
        print(f"-> ERROR al guardar [[{título}]]: {e}. Revisar a mano (no se reintenta).")

def barrido_categoría(site, nombre_categoría, control, título_sección, prefijo_ruta, plantilla_cierre, diccionario_totales, diccionario_ediciones=None, año_actual=None,
                      totales_prev=None, ediciones_prev=None, códigos_almacén=None):
    """ control: PáginaControl. Este barrido no guarda la página, solo anota su seccion (el guardado lo hace main).
        códigos_almacén (opcional, solo CDB): {código: n} con el parámetro 9 de {{ActualCDB}} de cada consulta cerrada del año actual;
        main lo suma en el almacen. Las del año anterior no cuentan.
        Solo para consultas de borrado (plantilla_cierre == CierreCDB, sin distinguir mayúsculas): al cerrarse cada una se hace siempre el repaso de cierre
        (repaso_cierre): código de cierre en mayúsculas y multiconsulta ({{aCdb}} con parámetros adicionales), con un solo guardado. """
    títulos_ayer = control.abiertas(título_sección, prefijo_ruta)

    cat_page = pywikibot.Category(site, nombre_categoría)
    títulos_hoy = {t for t in (p.title() for p in pagegenerators.CategorizedPageGenerator(cat_page)) if t.startswith(prefijo_ruta)}
    
    páginas_cerradas = títulos_ayer - títulos_hoy
    
    if not páginas_cerradas and títulos_ayer == títulos_hoy:
        print("-> Sin cambios. [8]")
        return

    conteos_locales_cierre = {}

    # Las páginas cerradas se leen en lotes (una consulta por cada 50); tras precargarlas, exists() no hace otra consulta
    for page in pagegenerators.PreloadingGenerator([pywikibot.Page(site, t) for t in sorted(páginas_cerradas)]):
        tit_cerrado = page.title()
        if not page.exists(): continue

        parsed = wtp.parse(re.sub(r'<!--[\s\S]*?-->', '', page.text))
        cierres = [t for t in parsed.templates if t.name.strip().lower() == plantilla_cierre.lower()]
        cerrador = so.normalizar(_param(cierres[-1], "2")) if cierres else ""
        if not cerrador:
            print(f"-> Sin plantilla de cierre reconocible en [{tit_cerrado}].")
            continue

        año_cierre = ar.año_de_marca(_param(cierres[-1], "1"))
        clase = ar.clasificar_año(año_cierre, año_actual, totales_prev is not None)
        if clase == "descartar":
            print(f"-> [{tit_cerrado}] cerrada en {año_cierre}: no corresponde a la tabla actual ni a la del año anterior. Se omite.")
            continue
        if clase == "previo":
            print(f"-> [{tit_cerrado}] cerrada en {año_cierre} (año anterior): se sumará a la tabla archivada.")
            dic_tot, dic_loc, dic_edi = totales_prev, {}, ediciones_prev
        else:
            dic_tot, dic_loc, dic_edi = diccionario_totales, conteos_locales_cierre, diccionario_ediciones

        dic_tot[cerrador] = dic_tot.get(cerrador, 0) + 1
        dic_loc[cerrador] = dic_loc.get(cerrador, 0) + 1

        if códigos_almacén is not None and clase != "previo":
            actual_cdb = next((t for t in parsed.templates if _nombre_plantilla(t) == "actualcdb"), None)
            if actual_cdb is None:
                print(f"-> [{tit_cerrado}] sin {{{{ActualCDB}}}}: no se cuenta en el almacén.")
            else:
                cód = _param(actual_cdb, "9")
                códigos_almacén[cód] = códigos_almacén.get(cód, 0) + 1

        if dic_edi is not None:
            for t in parsed.templates:
                if t.name.strip().lower() == "admin":
                    usr = so.normalizar(_param(t, "1"))
                    if usr:
                        dic_edi[usr] = dic_edi.get(usr, 0) + 1

        if plantilla_cierre.lower() == "cierrecdb":
            repaso_cierre(site, page, prefijo_ruta, parsed)

    if conteos_locales_cierre:
        print("-> cambios detectados: [9]")
        for biblio, cuenta_acciones in conteos_locales_cierre.items():
            palabra_acción = "caso resuelto" if cuenta_acciones == 1 else "casos resueltos"
            print(f"-> Se han sumado {cuenta_acciones} {palabra_acción} de [{biblio}]. [10]")
    else:
        print("-> Sin cambios. [11]")

    control.apuntar(título_sección, [t[len(prefijo_ruta):] for t in sorted(títulos_hoy)])

#_________________________ Repaso de ediciones con una etiqueta del filtro _________________________
def leer_ediciones_con_etiqueta(site, etiqueta, desde, espacio=None):
    """ Obtener datetime y título de las ediciones etiquetadas, comparado con el correspondiente timestamp (de más antigua a más reciente).
        STATS: Desbloqueos / f: 175 / py: utalk / ts: almacén
        FIXER: Prórrogas   / f: 171 / py: fixer / ts: datalog """
    params = {"action": "query", "list": "recentchanges", "rctag": etiqueta, "rcstart": desde, "rcdir": "newer", "rclimit": "max",
              "rctype": "edit|new", "rcprop": "title|timestamp|ids"}
    if espacio is not None:
        params["rcnamespace"] = str(espacio)
    entradas = []
    while True:
        datos = api.Request(site=site, parameters=params).submit()
        for e in datos.get("query", {}).get("recentchanges", []):
            if e.get("title") and e.get("timestamp"):
                entradas.append((datetime.strptime(e["timestamp"], "%Y-%m-%dT%H:%M:%SZ"), e["title"]))
        if "continue" not in datos:
            break
        params.update(datos["continue"])
    return sorted(entradas)