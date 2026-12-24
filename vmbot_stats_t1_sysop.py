
# IDENTIFICACIÓN DE BIBLIOTECARIOS - solo para script 1
# Tarea 1: Compruena formato de firma (nobre de usuario y fecha).
# Tarea 2: Si no está en la tabla, se le llama desde el script principal para comprobar si es nuevo sysop.
#          En caso que sí - añade la línea en la tabla.
# Tarea 3: Al añadir un nuevo sysop, si su nombre anterior (renombrado) sigue en la tabla, se fusionan ambas filas (según el registro de renombrados) y se borra la antigua.

import pywikibot
import unicodedata
from vmbot_stats_config import COLUMNA_VBETA
import re
from pywikibot.textlib import TimeStripper

#_________________________ Comprobando si es una firma _________________________
_timestripper = None   # un único TimeStripper por ejecución (lo he hecho así porque construirlo en cada llamada es lento)

def firmas_con_fecha(site, texto_bloque):
    """ Como es_firma, pero devuelve [(usuario, datetime de la firma)]. """
    global _timestripper
    usuarios_firmantes = []
    if not texto_bloque or not texto_bloque.strip():
        return usuarios_firmantes
    if _timestripper is None:
        _timestripper = TimeStripper(site)
    ts = _timestripper
    patrón_enlaces = r'\[\[[_ ]*(?:User|Usuario|Usuaria|Usuario[_ ]discusión|Usuaria[_ ]discusión|User[_ ]talk)[_ ]*:[_ ]*([^\]|]+)'

    líneas = texto_bloque.split('\n')
    for línea in líneas:
        línea_limpia = línea.strip()
        if not línea_limpia:
            continue
        # firma con el paréntesis final de "(UTC)" borrado por error: se repara antes de leer la fecha
        línea_limpia = re.sub(r'(\d{1,2}:\d{2} \d{1,2} \w+ \d{4} \(UTC)(?!\))', r'\1)', línea_limpia)

        timestamp_detectado = ts.timestripper(línea_limpia)
        if timestamp_detectado is not None:
            match_fecha = re.search(r'\d{2}:\d{2}.*?\d{4}', línea_limpia)
            if match_fecha:
                posición_fecha = match_fecha.start()
                texto_previo_a_fecha = línea_limpia[:posición_fecha]

                enlaces_encontrados = list(re.finditer(patrón_enlaces, texto_previo_a_fecha, re.IGNORECASE))
                if enlaces_encontrados:
                    último_match = enlaces_encontrados[-1]
                    nom_usuario = último_match.group(1).replace("_", " ").strip()
                    if nom_usuario:
                        nom_usuario = nom_usuario[0].upper() + nom_usuario[1:]
                        usuarios_firmantes.append((nom_usuario, timestamp_detectado))

    return usuarios_firmantes

def firmas_con_año(site, texto_bloque):
    """Como es_firma, pero devuelve [(usuario, año de la firma)]."""
    return [(nom, f.year) for nom, f in firmas_con_fecha(site, texto_bloque)]

def es_firma(site, texto_bloque):
    return [nom for nom, _ in firmas_con_año(site, texto_bloque)]

#_________________________ Detectando un nuevo bibliotecario _________________________
USUARIOS_OMITIDOS = {"jembot"}

COLUMNAS_SYSOP = ["TOTAL", "TABMISC", "TABCCVP", "TABETQT", "TABG3RR", "TABOCUL", "TABPROT", "TABREST", "TABNCDB", "TABFUTR", "TABFLAG", "TABEDIT", COLUMNA_VBETA, "VECRESP", "CDBCERR", "CDBEDIT", "DESBLOQ", "CABTERM"]
# Columnas que suman en TOTAL (las de arriba sin TOTAL, más CDBTODO que no se escribe en filas nuevas)
COLUMNAS_SUMA = [c for c in COLUMNAS_SYSOP if c != "TOTAL"] + ["CDBTODO"]
# COLUMNA_VBETA (config): formato "a+b", a = TAB2 y b = VEC2 (la tabla muestra la suma con #expr)
VBETA_TAB, VBETA_VEC = COLUMNA_VBETA + "/0", COLUMNA_VBETA + "/1"   # "columnas virtuales": cada una suma en una parte de V02BETA

_caché_sysop = {}   # evita repetir la consulta para el mismo usuari en una ejecución

def es_sysop(site, nombre_usuario):
    if not nombre_usuario:
        return False
    nombre = nombre_usuario.replace("_", " ").strip()
    if nombre.casefold() in USUARIOS_OMITIDOS:
        return False
    if nombre in _caché_sysop:
        return _caché_sysop[nombre]
    try:
        grupos = pywikibot.User(site, nombre).groups()
    except Exception as e:
        print(f"   [es_sysop] No se pudo consultar a [{nombre}]: {e}")
        return False          # no se guarda en la caché, para poder reintentar
    _caché_sysop[nombre] = "sysop" in grupos
    return _caché_sysop[nombre]

def normalizar(nombre):
    n = nombre.replace("_", " ").strip()
    return n[0].upper() + n[1:] if n else n

def clave_orden(nombre):
    n = unicodedata.normalize("NFKD", nombre)
    n = "".join(c for c in n if not unicodedata.combining(c))
    n = re.sub(r'^[^0-9A-Za-z]+', '', n)
    return n.casefold()

_FILA_SYSOP = re.compile(r'\s*\{\{\s*/Sysop\s*\|\s*([^|}]+?)\s*[|}]')

def añadir_sysop_a_tabla(texto_tabla, nombre):
    líneas = texto_tabla.split('\n')
    filas = []
    for i, ln in enumerate(líneas):
        m = _FILA_SYSOP.match(ln)
        if m:
            filas.append((i, m.group(1)))
    if not filas:
        return texto_tabla

    nueva = "{{/Sysop|" + nombre + "|" + "|".join(f"{c}={'0+0' if c == COLUMNA_VBETA else 0}" for c in COLUMNAS_SYSOP) + "}}"
    clave = clave_orden(nombre)
    for i, nom in filas:
        if clave_orden(nom) > clave:
            líneas.insert(i, nueva)
            break
    else:
        líneas.insert(filas[-1][0] + 1, nueva)
    return '\n'.join(líneas)
    
def nombres_en_tabla(texto_tabla):
    nombres = set()
    for ln in texto_tabla.split('\n'):
        m = _FILA_SYSOP.match(ln)
        if m:
            nombres.add(normalizar(m.group(1)))
    return nombres

#_________________________ Marcar a los exbibliotecarios _________________________
MARCA_EX = "$ex"
_TIENE_STAT = re.compile(r'\|\s*stat\s*=')

def _no_sysops(site, nombres):
    """ Nombres que existen pero ya no están en el grupo sysop. Una consulta por cada 50 nombres.
        Si la consulta falla o la respuesta no es fiable, devuelve un conjunto vacío (no se marca a nadie). """
    nombres = sorted(nombres)
    sysops, otros = set(), set()
    try:
        for i in range(0, len(nombres), 50):
            for u in site.users(nombres[i:i + 50]):
                if "missing" in u or "invalid" in u or "groups" not in u:
                    continue        # no existe (renombrado, ya lo trata la fusión de filas) o la respuesta no trae grupos
                (sysops if "sysop" in u["groups"] else otros).add(normalizar(u["name"]))
    except Exception as e:
        print(f"   [marcar_exsysops] No se pudieron consultar los grupos: {e}")
        return set()
    if not sysops:
        if otros:
            print("   [marcar_exsysops] Ningún usuario consultado tiene el grupo sysop: respuesta poco fiable, no se marca a nadie.")
        return set()
    return otros

def marcar_exsysops(site, texto_tabla):
    """ Añade |stat=$ex al final de las filas /Sysop de usuarios que existen pero ya no son bibliotecarios.
        Si la fila ya tiene el parámetro "stat" (con cualquier valor) no se toca. Las filas ya marcadas no se consultan.
        Devuelve (texto, [nombres marcados]). Como el resto de funciones de la tabla, supone un afila por línea. """
    líneas = texto_tabla.split('\n')
    candidatas = {}
    for i, ln in enumerate(líneas):
        m = _FILA_SYSOP.match(ln)
        if m and "}}" in ln and not _TIENE_STAT.search(ln):
            candidatas[i] = normalizar(m.group(1))
    if not candidatas:
        return texto_tabla, []
    ex = _no_sysops(site, set(candidatas.values()))
    marcados = []
    for i, nom in candidatas.items():
        if nom in ex:
            j = líneas[i].rindex("}}")
            líneas[i] = líneas[i][:j] + "|stat=" + MARCA_EX + líneas[i][j:]
            marcados.append(nom)
    return '\n'.join(líneas), marcados

#_________________________ Valores de una fila /Sysop _________________________
def _partes(texto):
    """'3+4' -> [3, 4]; '5' (valor antiguo, sin formato) -> [5, 0]; vacío u otra cosa -> [0, 0]."""
    p = texto.strip().split("+")
    if 1 <= len(p) <= 2 and all(x.isdigit() for x in p):
        return [int(p[0]), int(p[1]) if len(p) == 2 else 0]
    return [0, 0]

def suma_valor(texto):
    """Valor numérico de un parámetro: '5' -> 5; '3+4' (V02BETA: TAB2+VEC2) -> 7; otra cosa -> 0."""
    return sum(_partes(texto))

def _texto_valor(fila, col):
    m = re.search(r'\|\s*' + re.escape(col) + r'\s*=\s*([^\s|}]*)', fila)
    return m.group(1) if m else ""

def _valor(fila, col):
    return suma_valor(_texto_valor(fila, col))

def partes_vbeta(fila):
    return _partes(_texto_valor(fila, COLUMNA_VBETA))

def poner_partes_vbeta(fila, partes):
    return _poner(fila, COLUMNA_VBETA, f"{partes[0]}+{partes[1]}")

def sumar_a_columna(fila, col, n):
    """Suma n a una columna de la fila /Sysop. "col" puede ser VBETA_TAB o  VBETA_VEC (una parte de V02BETA). Devuelve (fila, antes, después)."""
    if col in (VBETA_TAB, VBETA_VEC):
        i = 0 if col == VBETA_TAB else 1
        p = partes_vbeta(fila)
        antes = p[i]
        p[i] += n
        return poner_partes_vbeta(fila, p), antes, p[i]
    antes = _valor(fila, col)
    return _poner(fila, col, antes + n), antes, antes + n

def _poner(fila, col, valor):
    if re.search(r'\|\s*' + re.escape(col) + r'\s*=', fila):
        return re.sub(r'(\|\s*' + re.escape(col) + r'\s*=\s*)([^\s|}]*)', rf'\g<1>{valor}', fila)
    i = fila.rindex("}}")
    return fila[:i] + f"|{col}={valor}" + fila[i:]

def sumar_a_valor(texto, n, parte=None):
    """ Suma n a un valor de plantilla. parte=None: número plano. parte=0 / 1: valor "a+b", se suma en esa parte (un valor plano "a" se toma como "a+0").
        Devuelve (texto nuevo, valor anterior dela parte sumada). """
    if parte is None:
        actual = int(texto) if (texto or "").strip().isdigit() else 0
        return str(actual + n), actual
    p = _partes(texto or "")
    antes = p[parte]
    p[parte] += n
    return f"{p[0]}+{p[1]}", antes

#_________________________ Cambio de nombre de un bibliotecario _________________________
def inexistentes(site, nombres):
    """ Nombres que ya no existen como usuario. Si falla la consulta: conjunto vacío (no se toca nada). """
    if not nombres:
        return set()
    try:
        return {normalizar(u["name"]) for u in site.users(list(nombres)) if "missing" in u}
    except Exception as e:
        print(f"   [inexistentes] No se pudo consultar: {e}")
        return set()

def renombrado_a(site, viejo):
    """Nuevo nombre según el registro de renombrados de eswiki, o None."""
    try:
        ev = next(iter(site.logevents(logtype="renameuser", page=pywikibot.Page(site, f"User:{viejo}"), total=1)), None)
    except Exception as e:
        print(f"   [renombrado_a] No se pudo consultar el registro de [{viejo}]: {e}")
        return None
    if ev is None:
        return None
    nuevo = (ev.data.get("params") or {}).get("newuser") or ev.data.get("newuser")
    if not nuevo:
        print(f"   [renombrado_a] Entrada de registro sin 'newuser' reconocible: {ev.data}")
        return None
    return normalizar(nuevo)

def fusionar_filas(texto, viejo, nuevo):
    """Suma los contadores de la fila vieja a la nueva, recalcula TOTAL y borra la vieja."""
    líneas = texto.split('\n')
    iv = inn = None
    for i, ln in enumerate(líneas):
        m = _FILA_SYSOP.match(ln)
        if m:
            n = normalizar(m.group(1))
            if n == viejo: iv = i
            elif n == nuevo: inn = i
    if iv is None or inn is None:
        return texto, False
    fila = líneas[inn]
    for c in COLUMNAS_SUMA:
        if c == COLUMNA_VBETA:                   # a+b: cada parte se suma con la suya
            pv, pn = partes_vbeta(líneas[iv]), partes_vbeta(fila)
            if any(pv):
                fila = poner_partes_vbeta(fila, [pv[0] + pn[0], pv[1] + pn[1]])
            continue
        n = _valor(líneas[iv], c)
        if n:
            fila = _poner(fila, c, n + _valor(fila, c))
    líneas[inn] = _poner(fila, "TOTAL", sum(_valor(fila, c) for c in COLUMNAS_SUMA))
    del líneas[iv]
    return '\n'.join(líneas), True

def absorber_nombre_antiguo(site, texto, nuevo):
    """Para un sysop recién añadido a la tabla: si otra fila es de un usuario que ya no existe y el registro dice que fue renombrado a "nuevo", fusiona ambas. Devuelve (texto, nombre_antiguo o None)."""
    nuevo = normalizar(nuevo)
    huérfanos = inexistentes(site, [n for n in nombres_en_tabla(texto) if n != nuevo])
    antiguo = next((h for h in sorted(huérfanos, key=clave_orden) if renombrado_a(site, h) == nuevo), None)
    if not antiguo:
        return texto, None
    texto, ok = fusionar_filas(texto, antiguo, nuevo)
    return (texto, antiguo) if ok else (texto, None)

def trasladar_renombrados(site, dicts, excluir=()):
    """ Firmas con un nombre antiguo (usuario renombrado que ya no existe): sus puntos pasan al nombre actual.
        Modifica en su sitio los diccionarios {usuario: n}. Los nombres de "excluir" no se tocan. """
    nombres = {u for d in dicts for u in d} - set(excluir)
    for viejo in sorted(inexistentes(site, nombres)):
        nuevo = renombrado_a(site, viejo)
        if nuevo:
            print(f"-> Firma con nombre antiguo [{viejo}] -> [{nuevo}].")
            for d in dicts:
                if viejo in d:
                    d[nuevo] = d.get(nuevo, 0) + d.pop(viejo)