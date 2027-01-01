#-----------------------------------------------#
#         PANEL DE CONTROL (Dashboard)          #
#-----------------------------------------------#

# He cambiado el formato, sigue así (luego compensar con .css).
# Después de la confusión entre dos variables distintas, he modificado en dos nombres totalmente distintos: marca y estampa (el nuevo nombre de param.) - comprobar en los comentarios que se entiende bien.

import re
import sys
import time
from datetime import datetime, timedelta
import pywikibot
import wikitextparser as wtp
from vmbot_stats_panel_arch import archivar_si_procede, poner_año_título
import vmbot_stats_t2 as t2
from vmbot_stats_config import (PANEL, TABLA_STATS, LOG_CIERRES, PAGINA_VEC, LOG_TOTALES, CATEGORIA_CDB, PREFIJO_CDB, CATEGORIA_CAB, PREFIJO_CAB, COLUMNA_VBETA)

# Tras las modificaciones para ahorrar recursos:
# - añado otra modificación del 28.12 para reducir aún más el número de llamadas y guardados:

# Tarjetas superiores: el bot escribe 4 (TAB, VEC, CDB, MAS) en el #switch de backlog, junto con la tabla del tablón ($tabla2), en UN solo guardado.
# Las demás son fórmulas de la wiki dentro del panel y no se tocan desde aquí.
# !!!Importante: He eliminado DASHLOG, ahora todo se hace directamente, ahorra en save.
# Como esas fórmulas solo se actualizan al renderizar el panel, el bot purga el panel (con forcelinkupdate=True), salvo cuando guarda el propio panel.
# {{/Totales|...}} con acciones de los registros del año: borr, ocul, bloq, prot, flag. Se lee solo lo nuevo y cada plantilla lleva su propia time stamp.
# {{/Totales|...}} con ediciones administrativas: tabv, rcdb, desb, otro (se recalculan cada vez).
# {{/Usuario|...}}: top 3 de biblios: año (u11-13), 30 días (u21-23), manuales (u31-33).

site = pywikibot.Site()

# Ahorro de consultas a Wikimedia (todo en memoria, por ejecución):
LEÍDAS = {}      # título -> texto ya leído por quien llama (vmbot_stats_t1 pone aquí VEC, leído al calcular los hilos vivos, y la tabla de estadísticas)
_hora = {"t": None}
_catinfo = {}    # título de categoría -> datos de la API (prop=categoryinfo), precargados en UNA consulta

def _texto_de(título):
    """ Texto de una página: el que ya se ha leído en esta ejecucion, si lo hay, y si no, lo lee."""
    return LEÍDAS[título] if título in LEÍDAS else pywikibot.Page(site, título).text

def _hora_servidor():
    """ Hora del servidor (UTC), pedida UNA vez por ejecución (site.server_time() fuerza una consulta nueva cada vez que se llama). """
    if _hora["t"] is None:
        _hora["t"] = site.server_time()
    return _hora["t"]

def _precargar_categorías(títulos):
    """Una sola consulta (prop=categoryinfo) para todas las categorías del panel. Si falla, contar_categoría usa el método anterior."""
    _catinfo.clear()
    try:
        datos = site.simple_request(action="query", prop="categoryinfo", titles="|".join(títulos), formatversion=2).submit()
        páginas = datos.get("query", {}).get("pages", [])
        if isinstance(páginas, dict):
            páginas = páginas.values()
        _catinfo.update({p.get("title"): p for p in páginas})
    except Exception as e:
        print(f"   AVISO: no se pudieron precargar las categorías ({e}); se consultan una a una.")

SECCION_RANKING = "30d-botones"

CATEGORIAS = {      # clave del #switch de LOG_CIERRES -> (categoría, prefijo)
    "MAS": (CATEGORIA_CAB, PREFIJO_CAB),
}
BARRIDO_CDB = (CATEGORIA_CDB, PREFIJO_CDB)
PLANTILLA_CDB = "Plantilla:Recordatorio CDB"

# Acciones de los registros del año. Cada plantilla de la página del panel tiene un contador por grupo de acciones y, al final, la stamp del momento hasta el que se ha leído el registro (sin los bloqueos de EXCLUIR_BLOQUEOS y acciones como move_prot y autopromote). Si la estampa no es de este año, se cuenta desde el 1 de enero.
EXCLUIR_BLOQUEOS = {"blockbot-es"}
EXCLUIR_USUARIOS = {"filtro antiabusos"}
PREFIJOS_EXCLUIDOS = ("metawiki>", "metawiki:")
REGISTROS = {
    "borr": ("delete",  [("delete",), ("restore",)], set()),
    "ocul": ("delete",  [("revision",), ("event",)], set()),
    "bloq": ("block",   [("block",), ("reblock",), ("unblock",)], EXCLUIR_BLOQUEOS),
    "prot": ("protect", [("protect",), ("modify",), ("unprotect",)], set()),
    "flag": ("rights",  [("rights",)], set()),
}
MARGEN_SEGUNDOS = 60               # no se lee el último minuto del registro (retraso de la réplica de la base de datos)

# Ranking: cuenta las mismas acciones de los registros que borr, ocul, bloq, prot y flag.
# En el panel hay seis plantillas (nombre, acciones y la estampa del momento hasta el que se había leído el registro cuando cambió el dato)
# Solo entran los biblios actuales sin el flag de bot. El estado por usuario se guarda en LOG_TOTALES.
PLANTILLA_USUARIO = "usuario"
RANKING_AÑO = ["u11", "u12", "u13"]
RANKING_30D = ["u21", "u22", "u23"]
RANKING_MANUAL = ["u31", "u32", "u33"]
RANKING_MANUAL_30D = ["u41", "u42", "u43"]   # las escribe otro script en la página auxiliar
SECCIONES_MANUALES_30D = ("30d-manuales:firmas", "30d-manuales:cierres")
DÍAS_RANKING = 30
EXCLUIR_RANKING = set(EXCLUIR_BLOQUEOS) | EXCLUIR_USUARIOS   # usuarios (en minúsculas) que no entran en el ranking, además de los bots
ACCIONES_RANKING = {}                     # tipo de registro -> acciones que cuentan (las de REGISTROS)
for _tipo, _grupos, _ in REGISTROS.values():
    for _grupo in _grupos:
        ACCIONES_RANKING.setdefault(_tipo, set()).update(_grupo)

# Ediciones administrativas (sin time stamp). Columnas de las plantillas /Sysop de TABLA_STATS:
COLUMNAS_ADMIN = ["TABEDIT", "VECRESP", "CDBCERR", "CDBEDIT", "DESBLOQ", "CABTERM"]
PREFIJO_TAB = "TAB"
EXCEPTO_TAB = {"TABEDIT"}
CLAVE_TAB = "_TAB"
EXCEPTO_PARTAB = {"RE", "ARCH"}

_LÍNEA_ACCIÓN = re.compile(r"^\s*\*+\s*(?:'{2,5})?\s*Acción administrativa", re.IGNORECASE)
_USUARIO = r'(?:User|Usuario|Usuaria)(?:[_ ]discusión|[_ ]talk)?'
_ESP = r'[\s\u200b\u200e]*'
_FIRMA_FINAL = re.compile(
    r'\[\[[_ ]*' + _USUARIO + r'[_ ]*:[^\]]*\]\]'
    r'[^\[\n]*?\d{1,2}:\d{2}[^\[\n]*?\d{4}'
    + _ESP + r'(?:\(' + _ESP + r'UTC' + _ESP + r'\))?' + _ESP + r'$',
    re.IGNORECASE)

#_________________________ Tabla del tablón (solo las abiertas) _________________________
def contar_abiertas(texto):
    """ Suma todos los parámetros con nombre de las plantillas /Partab de LOG_CIERRES, salvo RE y ARCH.
        El primer parámetro (nombre de la sección) no tiene nombre y se ignora. """
    parsed = wtp.parse(texto)
    total = 0
    filas = 0
    for t in parsed.templates:
        if not t.name.strip().endswith("/Partab"):
            continue
        filas += 1
        for a in t.arguments:
            if a.positional or a.name.strip() in EXCEPTO_PARTAB:
                continue
            valor = a.value.strip()
            if valor.isdigit():
                total += int(valor)
    print(f"   {filas} filas /Partab leídas en [[{LOG_CIERRES}]].")
    if not filas:
        raise ValueError("no hay filas /Partab")
    return total


#_________________________ Acciones administrativas sin firma en VEC _________________________
def contar_acciones_sin_firma():
    texto = _texto_de(PAGINA_VEC)
    texto = re.sub(r'<!--[\s\S]*?-->', '', texto)       # lo comentado no cuenta
    return sum(1 for ln in texto.split('\n')
               if _LÍNEA_ACCIÓN.match(ln) and not _FIRMA_FINAL.search(ln.rstrip()))


#_________________________ Categorías _________________________
def contar_categoría(título, prefijo=None):
    cat = pywikibot.Category(site, título)
    if prefijo is not None:                      # con prefijo solo se lista la categoría (1 consulta); sin comprobar si existe
        return sum(1 for p in cat.articles(namespaces=4) if p.title().startswith(prefijo))
    pre = _catinfo.get(título)
    if pre is not None:                          # datos de la consulta única de main (existencia y n.º de páginas)
        info = pre.get("categoryinfo", {})
        existe = not pre.get("missing") or bool(info.get("size"))
    else:                                        # sin dato precargado: método anterior (2 consultas)
        info = cat.categoryinfo
        existe = cat.exists() or bool(info.get("size"))
    if not existe:
        print(f"   AVISO: la categoría [[{título}]] no existe (¿nombre mal escrito?). No se actualiza.")
        return None
    if prefijo is None:
        return info.get("pages", 0)
    return sum(1 for p in cat.articles(namespaces=4) if p.title().startswith(prefijo))


#_________________________ Consultas de borrado: vencidas / total _________________________
def contar_cdb_vencidas():
    """ Consultas vencidas (hoy o antes): filas de Plantilla:Recordatorio CDB cuyo último valor (días que faltan) es 0 o menos. """
    texto = pywikibot.Page(site, PLANTILLA_CDB).text
    texto = re.sub(r'<!--[\s\S]*?-->', '', texto)        # incluye el bloque RAW de Jembot
    días = []
    for ln in texto.split('\n'):
        if not ln.startswith('|') or PREFIJO_CDB not in ln:
            continue
        último = ln.split('||')[-1].split('|')[-1].strip()   # 'class="poor" | -3'  ->  '-3'
        if re.fullmatch(r'-?\d+', último):
            días.append(int(último))
        else:
            print(f"   AVISO: no se pudo leer los días de la fila: {ln[:80]}")
    return sum(1 for d in días if d <= 0)

def contar_cdb():
    """Consultas vencias (hoy o antes), para la tarjeta CDB. El total lo calcula la wiki con PAGESINCATEGORY."""
    return contar_cdb_vencidas()


#_________________________ SIN USO: Mantenimiento por días (anteriormente urgpbr) _________________________
# IMPORTANTE: SIN USO desde que se calcula las tarjetas en el panel (antes dashlog); se conserva por si hay que volver atrás. Se podría más adelante, si todo funciona.
MESES_ES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
            "septiembre", "octubre", "noviembre", "diciembre")
DÍAS_MANTENIMIENTO = 45      # días anteriores a hoy (desde ayer)

def _categoría_del_día(día):
    return f"Categoría:Wikipedia:Mantenimiento:{día.day} de {MESES_ES[día.month - 1]}"

def contar_mantenimiento():
    """ (páginas de la categoría de hoy, suma de las de los DÍAS_MANTENIMIENTO días anteriores, desde ayer ).
        Detectado el fallo de antes: Los días son UTC (hora del servidor) - una sola petición a la API (prop=categoryinfo) para todas las categorías (ahora funciona). """
    hoy = _hora_servidor().date()
    títulos = [_categoría_del_día(hoy - timedelta(days=i)) for i in range(DÍAS_MANTENIMIENTO + 1)]
    if len(títulos) > 50:
        raise ValueError("la API admite 50 títulos por petición")
    datos = site.simple_request(action="query", prop="categoryinfo", titles="|".join(títulos), formatversion=2).submit()
    páginas = datos.get("query", {}).get("pages", [])
    if isinstance(páginas, dict):
        páginas = páginas.values()
    por_título = {p.get("title"): p for p in páginas}
    if not por_título:
        raise ValueError("la API no ha devuelto ninguna página")
    cuentas = [por_título.get(t, {}).get("categoryinfo", {}).get("pages", 0) for t in títulos]
    ausentes = sum(1 for t in títulos if "missing" in por_título.get(t, {"missing": True}))
    if ausentes:
        print(f"   AVISO: {ausentes} de las {len(títulos)} categorías de mantenimiento no existen (¿nombre mal escrito?).")
    return cuentas[0], sum(cuentas[1:])


#_________________________ Plantillas {{/Totales|clave|...}} _________________________
def _buscar_totales(texto, clave, plantilla="totales"):
    """ Primera {{/Totales|clave|...}} del texto (o de otra plantilla /xxx): (match, nombre tal como está escrito, [valores]) o None."""
    patrón = re.compile(r'\{\{\s*((?:[^{}|]*/)?' + re.escape(plantilla) + r')\s*\|\s*' + re.escape(clave) + r'\s*((?:\|[^{}|]*)*)\}\}',
                        re.IGNORECASE)
    m = patrón.search(texto)
    if not m:
        return None
    return m, m.group(1), [v.strip() for v in m.group(2).split("|")[1:]]

_modificaciones = 0     # marcadores del panel (plantillas /Totales y /Usuario) que cambian

def _anotar_cambio(antes, después):
    """ Cuenta una modificación si el texto ha cambiado de verdad. """
    global _modificaciones
    if después != antes:
        _modificaciones += 1
    return después

def _reemplazar_totales(texto, clave, valores, plantilla="totales"):
    m, nombre, _ = _buscar_totales(texto, clave, plantilla)
    nueva = "{{" + "|".join([nombre, clave] + [str(v) for v in valores]) + "}}"      # sin valores: {{/Usuario|u41}}
    return _anotar_cambio(texto, texto[:m.start()] + nueva + texto[m.end():])


#_________________________ Acciones de los registros del año (lee solo lo nuevo) _________________________
def _fmt(marca):
    """'20261113103000' -> '2026-11-13 10:30:00' """
    return f"{marca[:4]}-{marca[4:6]}-{marca[6:8]} {marca[8:10]}:{marca[10:12]}:{marca[12:14]}"

def _usuario(ev):
    try:
        return ev.user() or ""
    except Exception:
        return ""                                       # autor oculto

def _excluido(usuario):
    """True si el autor de la acción no debe contarse en niguna estadística."""
    u = usuario.casefold()
    return u in EXCLUIR_USUARIOS or u.startswith(PREFIJOS_EXCLUIDOS)

#_________________________ Ranking de bibliotecarios _________________________
def _patrón_sección(nombre):
    """ Comentario de una sección de la página auxiliar: <!--nombre--  (líneas de datos)  --> """
    return re.compile(r"<!--" + re.escape(nombre) + r"--[ \t]*\n(.*?)-->", re.S)

# Texto de la página datalog en memoria. Lo recibe vmbot_stats1 con los bloques firmas y cierres ya actualizados; este script solo cambia su bloque 30d-botones y NO guarda la página: el guardado (uno solo) lo hace stats1. Si se ejecuta suelto, lo lee de la página.
_datalog = {"texto": None}

def _texto_datalog():
    if _datalog["texto"] is None:
        _datalog["texto"] = pywikibot.Page(site, LOG_TOTALES).text
    return _datalog["texto"]

def _cargar_ranking(año, fin, fin_str):
    """ Lee el estado guardado en datalog y la lista de bibliotecarios actuales.
        Formato de la sección SECCION_RANKING de la subpágina (comentario <!--30d-botones-- ... -->): primera línea = estampa; después, una línea por bibliotecario: Nombre|acciones del año|AAAAMMDD:n,AAAAMMDD:n"""
    sysops = {}
    for u in site.allusers(group="sysop"):
        nombre = u["name"]
        if "bot" in u.get("groups", []) or nombre.casefold() in EXCLUIR_RANKING:
            continue
        sysops[nombre.casefold()] = nombre
    if not sysops:
        raise ValueError("se ha dado una lista de bibliotecarios vacía")

    texto = _texto_datalog()
    comentario = _patrón_sección(SECCION_RANKING).search(texto)   # los datos están dentro del comentario de su sección
    líneas = [ln.strip() for ln in (comentario.group(1) if comentario else "").split("\n") if ln.strip()]
    hasta, datos = None, {}
    if líneas and re.fullmatch(r"\d{14}", líneas[0]):
        hasta = líneas[0]
        for ln in líneas[1:]:
            partes = ln.split("|")
            if len(partes) != 3 or not partes[1].isdigit():
                continue
            dias = {}
            for par in partes[2].split(","):
                d, _, n = par.partition(":")
                if re.fullmatch(r"\d{8}", d) and n.isdigit():
                    dias[d] = int(n)
            datos[partes[0]] = {"total": int(partes[1]), "dias": dias}
    hay_estado = hasta is not None
    if hay_estado:
        if int(hasta[:4]) != año:                       # estado del año anterior: el total empieza de cero, los días se conservan
            for e in datos.values():
                e["total"] = 0
        print(f"   [ranking] estado guardado hasta {_fmt(hasta)}; {len(sysops)} bibliotecarios.")
    else:
        # sin estado: desde el 1 de enero o desde hace 30 días, lo que quede antes (para los últimos 30 días a principios de año)
        inicio = min(datetime(año, 1, 1), fin - timedelta(days=DÍAS_RANKING))
        hasta = (inicio - timedelta(seconds=1)).strftime("%Y%m%d%H%M%S")
        print(f"   [ranking] sin estado: se cuenta desde {_fmt(hasta)}; {len(sysops)} bibliotecarios.")
    return {"datos": datos, "sysops": sysops, "nombres": set(sysops.values()), "hasta": hasta,
            "hay_estado": hay_estado, "nuevos": 0, "año": str(año)}

def _anotar_ranking(rk, usuario, marca):
    """ Suma una acción de la entrada del registro (si es de un biblio del ranking y es posterior al estado)."""
    if not (rk["hasta"] < marca):
        return
    nombre = rk["sysops"].get(usuario.casefold())
    if nombre is None:
        return
    e = rk["datos"].setdefault(nombre, {"total": 0, "dias": {}})
    if marca[:4] == rk["año"]:
        e["total"] += 1
    e["dias"][marca[:8]] = e["dias"].get(marca[:8], 0) + 1
    rk["nuevos"] += 1

def _guardar_ranking(rk, fin_str, límite):
    líneas = [fin_str]
    for nombre in sorted(rk["datos"], key=str.casefold):
        if nombre not in rk["nombres"]:
            continue                                    # ya no es bibliotecario
        e = rk["datos"][nombre]
        dias = ",".join(f"{d}:{n}" for d, n in sorted(e["dias"].items()) if d >= límite)
        líneas.append(f"{nombre}|{e['total']}|{dias}")
    sección = f"<!--{SECCION_RANKING}--\n" + "\n".join(líneas) + "\n-->"
    texto = _texto_datalog()
    patrón = _patrón_sección(SECCION_RANKING)
    if not patrón.search(texto):
        raise ValueError(f"falta la sección <!--{SECCION_RANKING}-- en [[{LOG_TOTALES}]] (el bot no crea la página ni las secciones)")
    texto = patrón.sub(lambda m: sección, texto, count=1)           # solo cambia esta seccion
    _datalog["texto"] = texto                                       # solo en memoria: no se guarda aquí

def _poner_usuario(texto, clave, nombre, acciones, estampa):
    """ {{/Usuario|clave|Nombre|acciones|estampa}}: solo se reescribe (con estampa nueva) si cambian el nombre o las acciones.
        Si no hay nadie (nombre vacío), la plantilla queda sin parámetros: {{/Usuario|clave}}. """
    hallada = _buscar_totales(texto, clave, PLANTILLA_USUARIO)
    if not hallada:
        print(f"   AVISO: no se ha encontrado {{{{/Usuario|{clave}|...}}}} en el panel.")
        return texto
    actuales = hallada[2]
    if len(actuales) not in (0, 3):                     # 0 = plantilla vacía ({{/Usuario|u41}}); 3 = nombre, acciones y estampa
        print(f"   AVISO: [{clave}] se esperaban nombre, acciones y estampa (o ninguno). No se actualiza.")
        return texto
    if not nombre:                                      # no hay nadie: la plantilla queda sin parámetros - no va a ocurrir, pero lo pongo por si acado.
        return texto if len(actuales) == 0 else _reemplazar_totales(texto, clave, [], PLANTILLA_USUARIO)
    if len(actuales) == 3 and actuales[0] == nombre and actuales[1] == str(acciones):
        return texto
    return _reemplazar_totales(texto, clave, [nombre, acciones, estampa], PLANTILLA_USUARIO)

def _actualizar_ranking(texto_panel, rk, fin, fin_str):
    límite = (fin - timedelta(days=DÍAS_RANKING - 1)).strftime("%Y%m%d")   # el día de hoy y los 29 anteriores (UTC)
    if rk["nuevos"] or not rk["hay_estado"]:
        _guardar_ranking(rk, fin_str, límite)
    activos = {n: e for n, e in rk["datos"].items() if n in rk["nombres"]}
    cuentas = {
        "año": ({n: e["total"] for n, e in activos.items()}, RANKING_AÑO),
        f"{DÍAS_RANKING} días": ({n: sum(c for d, c in e["dias"].items() if d >= límite) for n, e in activos.items()}, RANKING_30D),
    }
    for etiqueta, (cuenta, claves) in cuentas.items():
        top = sorted(((n, c) for n, c in cuenta.items() if c > 0), key=lambda x: (-x[1], x[0].casefold()))[:3]
        print(f"   [ranking {etiqueta}] {top}")
        top += [("", 0)] * (3 - len(top))
        for clave, (nombre, c) in zip(claves, top):
            texto_panel = _poner_usuario(texto_panel, clave, nombre, c, fin_str)
    return texto_panel


def actualizar_manuales_30d(texto_panel):
    """ u41-u43: los 3 con más ediciones manuales en los últimos 30 días.
        Suma, por usuario, los n de las marcas AAAAMMDD:n de las secciones de SECCIONES_MANUALES_30D de la página auxiliar (el número que haya entre las barras, si lo hay, se ignora); esas secciones las escribe otro script. Aclaro: La estampa (ya no marca) es la más reciente de las secciones. """
    texto = _texto_datalog()
    totales, nombres, estampas, encontradas = {}, {}, [], 0
    for sección in SECCIONES_MANUALES_30D:
        m = _patrón_sección(sección).search(texto)
        if not m:
            print(f"   AVISO: falta la sección <!--{sección}-- en [[{LOG_TOTALES}]].")
            continue
        encontradas += 1
        for ln in (l.strip() for l in m.group(1).split("\n")):
            if re.fullmatch(r"\d{14}", ln):
                estampas.append(ln)
                continue
            partes = ln.split("|")        # Nombre|AAAAMMDD:n,...   o   Nombre|N|AAAAMMDD:n,... (ahora ya lo mete correctamente, dejar el comentario para comparaciones)
            usuario = partes[0].strip()
            if len(partes) >= 2 and usuario:
                clave = usuario.casefold()
                nombres.setdefault(clave, usuario)
                totales[clave] = totales.get(clave, 0) + sum(int(n) for _, n in re.findall(r"(\d{8}):(\d+)", partes[-1]))
    if not encontradas:
        raise ValueError("no se ha eoncontrado ninguna sección de edicioes manuales de 30 días")
    # Sin ninguna estampa (secciones vacías): se usa la hora del servidor y las plantillas quedan vacías
    estampa = max(estampas) if estampas else _hora_servidor().strftime("%Y%m%d%H%M%S")
    top = sorted(((nombres[k], c) for k, c in totales.items() if c > 0), key=lambda x: (-x[1], x[0].casefold()))[:3]
    print(f"   [manuales 30 días] {top} (datos hasta {_fmt(estampa)}{'' if estampas else ', sin estampa en las secciones'})")
    top += [("", 0)] * (3 - len(top))
    for clave, (nombre, c) in zip(RANKING_MANUAL_30D, top):
        texto_panel = _poner_usuario(texto_panel, clave, nombre, c, estampa)
    return texto_panel


def actualizar_registros(texto_panel):
    """ Actualiza las plantillas de REGISTROS del panel y devuelve el texto nuevo. """
    ahora = _hora_servidor()
    fin = ahora - timedelta(seconds=MARGEN_SEGUNDOS)
    fin_str = fin.strftime("%Y%m%d%H%M%S")
    año = int(fin_str[:4])
    print(f"   Hora del servidor (UTC): {ahora.strftime('%Y-%m-%d %H:%M:%S')}. Se lee el registro hasta {_fmt(fin_str)}.")

    # Estado del ranking (si falla, los totales siguen adelante
    rk = None
    try:
        rk = _cargar_ranking(año, fin, fin_str)
    except Exception as e:
        print(f"   AVISO: ranking: no se pudo cargar ({e}). No se actualiza el ranking.")

    # Estado de cada plantilla
    estados = {}
    for clave, (tipo, grupos, _) in REGISTROS.items():
        hallada = _buscar_totales(texto_panel, clave)
        if not hallada:
            print(f"   AVISO: no se ha encontrado {{{{/Totales|{clave}|...}}}} en el panel. No se cuenta.")
            continue
        valores = hallada[2]
        n = len(grupos)
        if len(valores) != n + 1 or not all(v.isdigit() for v in valores[:n]):
            print(f"   AVISO: [{clave}] se esperaban {n} contadores y la estampa. No se cuenta.")
            continue
        estampa = valores[n]
        hay_estado = len(estampa) == 14 and estampa.isdigit() and int(estampa[:4]) == año
        if hay_estado:
            contadores, hasta = [int(v) for v in valores[:n]], estampa
            print(f"   [{clave}] estado guardado: {contadores} hasta {_fmt(hasta)}.")
        else:
            contadores, hasta = [0] * n, f"{año - 1}1231235959"
            print(f"   [{clave}] la estampa no es de {año}: se cuenta desde el 1 de enero.")
        estados[clave] = {"contadores": contadores, "hasta": hasta, "hay_estado": hay_estado, "nuevos": 0,
                          "grupo_de": {acción: i for i, g in enumerate(grupos) for acción in g}}

    # Un recorrido por cada tipo de registro (borr y ocul comparten el de borrados)
    por_tipo = {}
    for clave in estados:
        por_tipo.setdefault(REGISTROS[clave][0], []).append(clave)
    if rk:
        for tipo in ACCIONES_RANKING:                   # el ranking lee los cuatro tipos de registro
            por_tipo.setdefault(tipo, [])
    for tipo, claves in por_tipo.items():
        desde = min([estados[c]["hasta"] for c in claves] + ([rk["hasta"]] if rk else []))
        if desde >= fin_str:
            print(f"   [{tipo}] nada nuevo que leer.")
            continue
        print(f"   [{tipo}] leyendo el registro desde {_fmt(desde)} (puede tardar unos minutos si es la primera vez)...")
        inicio = pywikibot.Timestamp.fromtimestampformat(desde)
        leídas = 0
        t0 = time.time()
        for ev in site.logevents(logtype=tipo, start=inicio, end=fin, reverse=True):
            leídas += 1
            marca = ev.timestamp().strftime("%Y%m%d%H%M%S")
            if leídas % 1000 == 0:
                print(f"   ... [{tipo}] {leídas} entradas leídas (por {_fmt(marca)}); {time.time() - t0:.0f} s")
            usuario = _usuario(ev)
            if _excluido(usuario):
                continue
            acción = ev.action()
            for c in claves:
                est = estados[c]
                grupo = est["grupo_de"].get(acción)
                if grupo is None or not (est["hasta"] < marca <= fin_str):
                    continue
                excluidos = REGISTROS[c][2]
                if excluidos and usuario.casefold() in excluidos:
                    continue
                est["contadores"][grupo] += 1
                est["nuevos"] += 1
            if rk and acción in ACCIONES_RANKING[tipo] and marca <= fin_str:
                _anotar_ranking(rk, usuario, marca)
        print(f"   [{tipo}] {leídas} entradas leídas en {time.time() - t0:.0f} s.")

    # Reescribir solo las plantilas que cambian
    for clave, est in estados.items():
        print(f"   [{clave}] {est['nuevos']} acciones nuevas. Totales de {año}: {est['contadores']}")
        if est["nuevos"] == 0 and est["hay_estado"]:
            continue                                    # sin cambios: no se reescribe la plantilla
        texto_panel = _reemplazar_totales(texto_panel, clave, est["contadores"] + [fin_str])

    # Ranking (un fallo aquí no pierde los totales)
    if rk:
        try:
            texto_panel = _actualizar_ranking(texto_panel, rk, fin, fin_str)
        except Exception as e:
            print(f"   AVISO: ranking: ERROR ({e}). No se actualiza.")
    return texto_panel


#_________________________ Ediciones administrativas (se recalculan cada vez) _________________________
_caché_sysop = []

def _plantillas_sysop():
    """ Plantillas /Sysop de TABLA_STATS (la página se lee una sola vez por ejecución)."""
    if not _caché_sysop:
        parsed = wtp.parse(_texto_de(TABLA_STATS))
        _caché_sysop.extend(t for t in parsed.templates if t.name.strip().endswith("/Sysop"))
        print(f"   {len(_caché_sysop)} filas /Sysop leídas en [[{TABLA_STATS}]].")
    return _caché_sysop

def _suma_valor(valor):
    """'5' -> 5; '3+4' (V02BETA: TAB2+VEC2) -> 7; otra cosa -> None."""
    v = valor.strip()
    return sum(int(x) for x in v.split("+")) if re.fullmatch(r"\d+(?:\+\d+)*", v) else None

def sumar_columnas_sysop(columnas):
    """ Suma cada columna en todas las plantillas /Sysop de TABLA_STATS.
        Además suma, bajo CLAVE_TAB, todos los parámetros que empiezan por TAB (salvo EXCEPTO_TAB). """
    totales = dict.fromkeys(columnas, 0)
    totales[CLAVE_TAB] = 0
    for t in _plantillas_sysop():
        for c in columnas:
            a = t.get_arg(c)
            n = _suma_valor(a.value) if a else None
            if n is not None:
                totales[c] += n
        for a in t.arguments:
            nombre = a.name.strip()
            n = _suma_valor(a.value) if (nombre.startswith(PREFIJO_TAB) and nombre not in EXCEPTO_TAB) or nombre == COLUMNA_VBETA else None
            if n is not None:
                totales[CLAVE_TAB] += n
    return totales

def _nombre_usuario(valor):
    """ 'Nombre', '[[Usuario:Nombre|Nombre]]' o 'Nombre_X' -> 'Nombre' (sin enlace ni guiones bajos). """
    v = valor.strip()
    m = re.fullmatch(r"\[\[\s*(?:[^:\]|]+:)?([^|\]]+?)\s*(?:\|[^\]]*)?\]\]", v)
    return (m.group(1) if m else v).replace("_", " ")

def top_manuales():
    """ Los 3 bibliotecarios con más ediciones manuales del año: TOTAL de cada /Sysop de TABLA_STATS.
        El nombre es el primer parámetro sin nombre de la plantilla. Devuelve [(nombre, total)] con 3 elementos ."""
    totales = {}
    for t in _plantillas_sysop():
        nombre = next((_nombre_usuario(a.value) for a in t.arguments if a.positional), "")
        a = t.get_arg("TOTAL")
        if nombre and a and a.value.strip().isdigit():
            totales[nombre] = totales.get(nombre, 0) + int(a.value.strip())
    top = sorted(((n, c) for n, c in totales.items() if c > 0), key=lambda x: (-x[1], x[0].casefold()))[:3]
    return top + [("", 0)] * (3 - len(top))

def _poner_contadores(texto, clave, contadores):
    hallada = _buscar_totales(texto, clave)
    if not hallada:
        print(f"   AVISO: no se ha encontrado {{{{/Totales|{clave}|...}}}} en el panel.")
        return texto
    actuales = hallada[2]
    if len(actuales) != len(contadores):
        print(f"   AVISO: [{clave}] se esperaban {len(contadores)} parámetros y hay {len(actuales)}. No se actualiza.")
        return texto
    nuevos = [str(c) for c in contadores]
    if actuales == nuevos:
        print(f"   [{clave}] sin cambios: {nuevos}")
        return texto
    print(f"   [{clave}] {actuales} -> {nuevos}")
    return _reemplazar_totales(texto, clave, nuevos)

def actualizar_admin(texto_panel):
    sumas = _calcular("tabla de ediciones administrativas", sumar_columnas_sysop, COLUMNAS_ADMIN)
    valores = {}
    if sumas is not None:
        valores["rcdb"] = [sumas["CDBCERR"], sumas["CDBEDIT"]]
        valores["desb"] = [sumas["DESBLOQ"]]
        valores["otro"] = [sumas["CABTERM"]]
        valores["tabv"] = [sumas[CLAVE_TAB], sumas["TABEDIT"], sumas["VECRESP"]]
    for clave, contadores in valores.items():
        texto_panel = _poner_contadores(texto_panel, clave, contadores)
    top = _calcular("ranking de ediciones manuales (TOTAL)", top_manuales)
    if top is not None:
        estampa = _hora_servidor().strftime("%Y%m%d%H%M%S")
        for clave, (nombre, ediciones) in zip(RANKING_MANUAL, top):
            texto_panel = _poner_usuario(texto_panel, clave, nombre, ediciones, estampa)
    return texto_panel

#_________________________ Tarjetas y tabla en LOG_CIERRES _________________________
def _poner_caso(texto, clave, valor):
    """ Cambia el número del caso |clave= N del #switch. Devuelve (texto, estado): 'cambio', 'igual' o 'falta'. """
    inicio = texto.find("{{#switch:")
    patrón = re.compile(r'(\|\s*' + re.escape(clave) + r'\s*=[ \t]*)\d*')
    if inicio < 0 or not patrón.search(texto, inicio):
        return texto, "falta"
    nuevo = texto[:inicio] + patrón.sub(lambda m: f"{m.group(1)}{valor}", texto[inicio:], count=1)
    return nuevo, ("igual" if nuevo == texto else "cambio")

def actualizar_tarjetas(texto, valores):
    """ valores: clave -> número (None = no se ha podido calcular, se deja como está). Devuelve (texto, nº de cambios). """
    cambios = 0
    for clave, valor in valores.items():
        if valor is None:
            continue
        texto, estado = _poner_caso(texto, clave, valor)
        if estado == "falta":
            print(f"   AVISO: no se ha encontrado el caso |{clave}= en [[{LOG_CIERRES}]].")
            continue
        print(f"   [{clave}] {'sin cambios:' if estado == 'igual' else '->'} {valor}")
        cambios += estado == "cambio"
    return texto, cambios

def _calcular(nombre, función, *args):
    """ corregido: Un fallo en un contador no impide actualizar los demás."""
    try:
        valor = función(*args)
        print(f" -> {nombre}: {valor}")
        return valor
    except Exception as e:
        print(f" -> {nombre}: ERROR ({e}). No se actualiza.")
        return None

def actualizar_log():
    """ Tabla del tablón ($tabla2) y tarjetas superiores en LOG_CIERRES: una lectura fresca y UN solo guardado. """
    pág = pywikibot.Page(site, LOG_CIERRES)
    original = pág.get(force=True)      # fresco: stats1 puede haber guardado la página en esta misma ejecución
    texto, secciones, especial = original, 0, None
    try:
        texto, secciones, especial = t2.actualizar_tabla(original)
    except Exception as e:
        print(f" -> Tabla del tablón: ERROR ({e}). No se actualiza.")

    valores = {
        "TAB": _calcular("TAB (abiertas del tablón)", contar_abiertas, texto),     # de la tabla recién calculada
        "VEC": _calcular("VEC (acciones sin firma)", contar_acciones_sin_firma),
        "CDB": _calcular("CDB (consultas vencidas)", contar_cdb),
    }
    for clave, (título, prefijo) in CATEGORIAS.items():
        valores[clave] = _calcular(f"{clave} ({título})", contar_categoría, título, prefijo)
    texto, cambios = actualizar_tarjetas(texto, valores)

    if texto == original:
        print(f"[[{LOG_CIERRES}]] sin cambios.")
        return
    resumen = t2.componer_resumen(secciones, cambios, especial)
    pág.text = texto
    pág.save(summary=resumen, minor=True)
    print(f"[[{LOG_CIERRES}]] guardada: {resumen}")

def main(completo=True):
    """ completo=False: solo LOG_CIERRES (tarjetas y tabla); las estadísticas se actualizan una vez al día. """
    global _modificaciones
    _modificaciones = 0
    _hora["t"] = None
    try:                    # antes del panel, para que la purga ya vea los valores nuevos
        actualizar_log()
    except Exception as e:
        print(f" -> ERROR en [[{LOG_CIERRES}]] ({e}). No se actualiza.")

    pág = pywikibot.Page(site, PANEL)
    texto = pág.text

    # Cambio de año: antes de reiniciar nada se archiva el panel del año que termina.
    # Si no se puede archivar, se para aquí (el panel no se edita) y se reintenta en la siguiene ejecución.
    año_actual = _hora_servidor().year
    try:
        archivar_si_procede(site, PANEL, texto, año_actual)
    except Exception as e:
        print(f"\nERROR al archivar el panel del año anterior ({e}).\nNo se actualiza el panel hasta que el archivo se pueda crear.")
        return False

    nuevo = _anotar_cambio(texto, poner_año_título(texto, año_actual))   # el año del título pasa al actual
    pasos = []
    if completo:        # estadísticas: solo en la pasada diaria
        pasos += [("acciones de los registros (borr, ocul, bloq, prot, flag, ranking)", actualizar_registros),
                  ("ediciones administrativas (tabv, rcdb, desb, otro)", actualizar_admin),
                  ("ediciones manuales de los últimos 30 días (u41-u43)", actualizar_manuales_30d)]
    for nombre, función in pasos:
        print(f" -> {nombre}")
        try:
            nuevo = función(nuevo)
        except Exception as e:
            print(f" -> ERROR ({e}). No se actualiza.")

    if nuevo == texto:
        # SI el panel no se guarda, se purga siempre con forcelinkupdate=True (sustituye a una edición nula), porque las tarjetas que calcula la wiki (PAGESINCATEGORY, etc.) solo se vuelven a evaluar al regenerar el panel.
        try:
            print(f"Panel sin cambios propios. Purga del panel (forcelinkupdate): {'OK' if pág.purge(forcelinkupdate=True) else 'HA FALLADO'}.")
        except Exception as e:
            print(f"Panel sin cambios propios. ERROR al purgar el panel ({e}).")
        return True
    pág.text = nuevo
    resumen = t2.componer_resumen(0, _modificaciones)
    if poner_año_título(texto, año_actual) != texto:    # el título aún tenía el año anterior: es el reinicio anual
        resumen = resumen.replace("Bot:", "Bot: AUDITORÍA ANUAL:", 1)
    pág.save(summary=resumen, minor=True)
    print("\nPanel actualizado.")
    return True

def ejecutar(texto_datalog, completo=True):
    """ Para llamarlo desde vmbot_stats1: actualiza el panel y devuele el texto nuevo del datalog.
       El datalog se trabaja en memoria y NO se guarda aquí. Un fallo del panel no impide devolver lo calculado """
    _datalog["texto"] = texto_datalog
    try:
        main(completo)
    except Exception as e:
        print(f"\nERROR en el panel ({e}). Se conserva lo calculado hasta ahora del datalog.")
    return _datalog["texto"]

def main_independiente():
    """ Uso suelto (python vmbot_stats_panel.py, sin ser le´ído desde t1): lee el datalog, ejecuta el panel y guarda el datalog una vez. """
    import vmbot_stats_datalog as lg
    original = pywikibot.Page(site, LOG_TOTALES).get(force=True)
    _datalog["texto"] = original
    ok = main()
    if _datalog["texto"] != original:
        lg.guardar_datalog(site, LOG_TOTALES, original, _datalog["texto"],
                           lg.resumen_marcas(lg.contar_cambios(original, _datalog["texto"], "30d-botones"), 0))
    return ok


if __name__ == "__main__":
    sys.exit(0 if main_independiente() is not False else 1)