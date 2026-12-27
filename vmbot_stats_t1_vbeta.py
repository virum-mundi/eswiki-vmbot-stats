
# TAB2 + VEC2, versiones beta - script independiente (en el yml va antes del script 1, porque escribe la tabla estadística).
# UNA sola consulta a la API con la última edición de cada página del TAB2 y del VEC2. Si falla, la ejecución termina y se reintenta en la siguiente.

import re
import sys
import pywikibot
import wikitextparser as wtp
from pywikibot.data import api
from datetime import datetime, timezone
import vmbot_stats_t1_sysop as so
import vmbot_stats_t1_archv as ar
import vmbot_stats_t1_diffs as dh
import vmbot_stats_datalog as lg
import vmbot_stats_t1 as t1
from vmbot_stats_config import (TABLA_STATS, LOG_TOTALES, ALMACEN, BOT_PROPIO, RUTA_BASE_TAB2, SECCIONES_TAB2, PAGINA_VEC2, CODIGO_VEC2, ALMACEN_V02, LOG_CIERRES)

# Solo lee la página si su última edición es posterior a la fecha de V02BETA en /Fechas y no es una revisión que vbeta ya haya evaluado.
# Cuenta lo firmado desd ela fecha de V02BETA hasta el inicio del minuto de esta ejecución.
# La fecha solo se guarda junto con los puntos, en el mismo guardado de la tabla (así puntos y fecha nunca quedan desincronizados)
# el bloque del datalog evita volver a leer páginas ya evaluadas.
# Se cuentan directamente las páginas vivas (en la versión beta no se archivan - diferencia principal del TAB normal):
# En beta solo se cuenta {{admintab:prueba}} con una firma completa. Mismas reglas que TAB (mismas reglas que Admintab en el TAB).
# En los hilos cerrados se vacía |biblios= de {{marcatab}}.
# VEC2: mismas reglas que el VEC normal (se decide por dh.bloques_acción_vec en vmbot_stats1_diffs).
# La columna V02BETA suma "a" (TAB29 y "b" (VEC2).
# Solo si la tabla se guarda (para no contar nada dos veces si falla), se actualizan Almacén, tabla archivada y datalog (el último actualiza tb. v2beta-ult sin puntos).

# !! Comentario para repasar luego: Lo que va a config, lo que pasa a gllbal y lo que queda como variables locales.

AÑO_INICIO = 2026
PLANTILLA_RESP = "admintab prueba"
PLANTILLA_MARCA = "marcatab"
_HILOS = re.compile(r'(?m)^(?===[^=\n].*==[ \t]*$)')            # hilos = encabezados de nivel 2
_RESPUESTA = re.compile(r'(?im)^;[ \t]*respuesta\b[^\n]*')
_BIBLIOS = re.compile(r'^(\s*biblios\s*=)(.*?)(\s*)$', re.S)     # parte de la plantilla: (nombre y "=", valor, espacios finales)
_COMENTARIOS = re.compile(r'<!--[\s\S]*?-->')
_PRUEBA = re.compile(r'\{\{\s*(?:plantilla\s*:\s*)?admintab\s*:\s*prueba', re.IGNORECASE)
_AÑO_ACTUAL = re.compile(r'\{\{\s*[^{}|]*?/Actual\s*\|\s*(\d{4})\s*[|}]')

def _utc(ts):
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)

def _nombre(t):
    n = t.name.strip().replace("_", " ")
    if n.lower().startswith("plantilla:"):
        n = n[len("plantilla:"):].strip()
    return n.lower()

def _arg(t, nombre):
    a = t.get_arg(nombre)
    return a.value.strip() if a else ""

#_________________________ Desde cuándo se lee _________________________
def leer_año_tabla(texto):
    """ Año de la plantilla /Actual (el año al que pertenecen las fechas de /Fechas), o None. (ya funciona) """
    m = _AÑO_ACTUAL.search(texto)
    return int(m.group(1)) if m else None

def leer_fecha_vbeta(texto, año, ahora):
    """ Fecha de V02BETA en /Fechas (formato dd-mm HH:MM, de "año") o None. Una fecha futura es del año anterior: el reinicio de año deja /Fechas tal cual. """
    for t in wtp.parse(texto).templates:
        if t.name.strip().endswith("/Fechas"):
            a = t.get_arg(so.COLUMNA_VBETA)
            m = re.search(r'(\d{2})-(\d{2})\s+(\d{2}):(\d{2})', a.value if a else "")
            if not m:
                return None
            día, mes, hora, minuto = map(int, m.groups())
            try:
                ts = datetime(año, mes, día, hora, minuto, tzinfo=timezone.utc)
                if ts > ahora:
                    ts = ts.replace(year=ts.year - 1)
            except ValueError:
                return None
            return ts
    return None

def _en_ventana(ts, fecha, hasta):
    ts = _utc(ts)
    return fecha <= ts and (hasta is None or ts < hasta)

def _clase(ts, año_actual):
    año = _utc(ts).year
    return "descartar" if año < AÑO_INICIO else ar.clasificar_año(año, año_actual, True)

def _evento(usr, ts, clase, parte, rol, cód):
    return {"usr": usr, "fecha": _utc(ts), "clase": clase, "parte": parte, "rol": rol, "cód": cód}

#_________________________ ¿Qué páginas hay que leer? _________________________
def consultar_ultimas(site, títulos):
    """ Una sola consulta a la API: última revisión de cada página -> ({título: {"revid", "parentid", "user", "ts"}}, [títulos inexistentes]).
        Lanza una excepción si la consulta falla o no devuelv alguna de las páginas. Acepta "pages" como lista o como diccionario. """
    data = api.Request(site=site, parameters={"action": "query", "prop": "revisions", "titles": "|".join(títulos), "rvprop": "ids|timestamp|user"}).submit()
    normales = {pywikibot.Page(site, t).title(): t for t in títulos}
    páginas = data["query"]["pages"]
    if isinstance(páginas, dict):
        páginas = list(páginas.values())
    ultimas, inexistentes = {}, []
    for p in páginas:
        título = normales.get(p.get("title"))
        if título is None:
            continue
        if "missing" in p:
            inexistentes.append(título)
            continue
        rev = (p.get("revisions") or [{}])[0]
        if rev.get("revid") and rev.get("timestamp"):
            ts = datetime.strptime(rev["timestamp"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            ultimas[título] = {"revid": rev["revid"], "parentid": rev.get("parentid", 0), "user": rev.get("user") or "", "ts": ts}
    faltan = [t for t in títulos if t not in ultimas and t not in inexistentes]
    if faltan:
        raise ValueError(f"la consulta no devolvió: {', '.join(faltan)}")
    return ultimas, inexistentes

def detectar_cambios(ultimas, códigos, vistas, fecha, hasta, bot=BOT_PROPIO):
    """ Qué páginas hay que leer. ultimas: de consultar_ultimas; códigos: {título: código}; vistas: {código: id de la última revisión evaluada}.
        Devuelve (cambiadas, a_anotar): títulos que hay que leer y {código: id de revisión} que se anotarán como evaluadas (comprobar).
        No se lee una página si su última revisión ya está evaluada (o es del propio bot sobre una revisión evaluada) o si es anterior a la fecha (no puede haber firmas dentro de la ventana).
        Una revisión posterior al inicio de este minuto sí se lee, pero no se anota: la siguiente ejecución volverá a verla. (comprobar si funciona). """
    cambiadas, a_anotar = [], {}
    for título, cód in códigos.items():
        rev = ultimas.get(título)
        if rev is None:
            continue
        visto = vistas.get(cód)
        if visto is not None and (rev["revid"] == visto or (rev["user"].lower() == bot.lower() and rev["parentid"] == visto)):
            continue
        if rev["ts"].replace(second=0, microsecond=0) < fecha:
            continue
        cambiadas.append(título)
        if rev["ts"] < hasta:
            a_anotar[cód] = rev["revid"]
    return cambiadas, a_anotar

#_________________________ Un hilo del TAB2 _________________________
def _partes_planas(raw):
    """ Trocea '{{nombre|a|b|c}}' por las barras de primer nivel (sin romper [[enlaces|con barra]] ni {{plantillas|anidadas}}). """
    cuerpo = raw[2:-2]
    partes, actual, llaves, corchetes, i = [], [], 0, 0, 0
    while i < len(cuerpo):
        par = cuerpo[i:i + 2]
        if par == "{{": llaves += 1; actual.append(par); i += 2; continue
        if par == "}}": llaves -= 1; actual.append(par); i += 2; continue
        if par == "[[": corchetes += 1; actual.append(par); i += 2; continue
        if par == "]]": corchetes -= 1; actual.append(par); i += 2; continue
        if cuerpo[i] == "|" and llaves <= 0 and corchetes <= 0:
            partes.append("".join(actual)); actual = []; i += 1; continue
        actual.append(cuerpo[i]); i += 1
    partes.append("".join(actual))
    return partes

def _vaciar_biblios_en(plantilla):
    """ Texo de una {{marcatab}} con el valor de |biblios= vacío (cualquier valor; el parámetro y los saltos de línea se conservan).
        Si biblios no existe o ya está vacío, devuelve el mismo texto. """
    partes = _partes_planas(plantilla)
    cambiado = False
    for i in range(1, len(partes)):
        m = _BIBLIOS.match(partes[i])
        if m and m.group(2).strip():
            partes[i] = m.group(1) + m.group(3)
            cambiado = True
    return "{{" + "|".join(partes) + "}}" if cambiado else plantilla

def vaciar_biblios(hilo):
    """ Vacía el valor de |biblios= en las {{marcatab}}. Si ya estaba vacío, no se toca. """
    for t in wtp.parse(hilo).templates:
        if _nombre(t) == PLANTILLA_MARCA:
            s = str(t)
            n = _vaciar_biblios_en(s)
            if n != s:
                hilo = hilo.replace(s, n, 1)
    return hilo

def leer_hilo(site, hilo):
    """ Devuelve (cerrador, fecha, ediciones) si el hilo está cerrado; None si no. """
    limpio = _COMENTARIOS.sub("", hilo)
    limpio = _PRUEBA.sub("{{admintab prueba", limpio)      # {{admintab:prueba → {{admintab prueba (el ":" podría leerse como función del analizador)
    m = _RESPUESTA.search(limpio)
    if not m:
        return None
    plantilla = next((t for t in wtp.parse(limpio[m.end():]).templates if _nombre(t) == PLANTILLA_RESP), None)
    if plantilla is None:
        return None
    p2 = _arg(plantilla, "2")
    firmas = so.firmas_con_fecha(site, p2) if p2 else []
    if not firmas:                       # "~~ ~~" o vacío: sin firma completa
        return None
    cerrador, fecha = firmas[-1]
    ediciones = set()
    p3 = _arg(plantilla, "3")
    if p3:
        ediciones |= {u for u in so.es_firma(site, p3) if u != cerrador}
    for t in wtp.parse(limpio).templates:
        if _nombre(t) == "admin":
            a1 = t.get_arg("1")
            u = a1.value.strip().replace("_", " ") if a1 else ""
            if u:
                u = u[0].upper() + u[1:]
                if u != cerrador:
                    ediciones.add(u)
    return cerrador, fecha, ediciones

#_________________________ Recorrido del TAB2 y del VEC2 _________________________
def analizar_tab2(site, páginas_cambiadas, fecha, hasta, año_actual, guardar=True):
    """ páginas_cambiadas: [(código, título)] de las páginas del TAB2 con cambios (las únicas que se leen).
        Devuelve {"ok": bool, "eventos": [...]}. Un evento es un punto: usuario, fecha de la firma, clase (actual | previo), parte de V02BETA (0 = TAB2), rol (resp | edit) y código de la página. ok=False si algo ha fallado (no se avanza la fecha y se reintenta).
        guardar=False: no se edita ninguna página (fase de prueba, pero ya funciona, igual elimino todos estos tags tespués del despliegue)."""
    res = {"ok": False, "eventos": []}

    páginas = [(cód, pywikibot.Page(site, título)) for cód, título in páginas_cambiadas]
    if not páginas:
        res["ok"] = True
        return res

    # Fase 2: leer y puntuar las páginas con ediciones nuevas (aún sin guardar nada)
    cambios_pág, eventos = [], []
    try:
        for cód, pg in páginas:
            trozos = _HILOS.split(pg.text)
            cerrados = nuevos = 0
            for i, h in enumerate(trozos):
                if not h.startswith("=="):
                    continue
                r = leer_hilo(site, h)
                if r is None:
                    continue
                cerrados += 1
                cerrador, fecha_firma, ediciones = r
                trozos[i] = vaciar_biblios(h)
                if not _en_ventana(fecha_firma, fecha, hasta):
                    continue
                clase = _clase(fecha_firma, año_actual)
                if clase == "descartar":
                    print(f"   [hilo firmado en {_utc(fecha_firma).year}: descartado]")
                    continue
                if clase == "previo":
                    print(f"   [hilo firmado en {_utc(fecha_firma).year}: va a la tabla archivada]")
                nuevos += 1
                eventos.append(_evento(cerrador, fecha_firma, clase, 0, "resp", cód))
                for u in sorted(ediciones):
                    eventos.append(_evento(u, fecha_firma, clase, 0, "edit", cód))
            nuevo_texto = "".join(trozos)
            print(f"* en [{cód}]: {cerrados} hilos cerrados, {nuevos} con firma dentro de la ventana.")
            if nuevo_texto != pg.text:
                cambios_pág.append((cód, pg, nuevo_texto))
    except Exception as e:
        print(f"-> Error al leer el TAB2 ({e}). Se reintentará en la próxima ejecución.")
        return res

    # Fase 3: vaciar biblios de marcatab en las páginas con hilos cerrados
    if guardar:
        for cód, pg, nuevo_texto in cambios_pág:
            try:
                pg.text = nuevo_texto
                pg.save(summary="Bot: Ajustes cierre de entradas.", minor=True)
                print(f"-> [{cód}] biblios de marcatab vaciado en los hilos cerrados.")
            except Exception as e:
                print(f"-> [{cód}] no se pudo guardar el vaciado de biblios en marcatab: {e}")
    res["ok"], res["eventos"] = True, eventos
    return res

def analizar_vec2(site, título, fecha, hasta, año_actual):
    """ Mismas reglas que el VEC normal (ya comentado arriba)"""
    res = {"ok": False, "eventos": []}
    try:
        pg = pywikibot.Page(site, título)
        bloques = dh.bloques_acción_vec(pg.text)
        dentro = 0
        for bloque in bloques:
            firmas = so.firmas_con_fecha(site, bloque)
            if not firmas:
                continue
            usr, fecha_firma = firmas[-1]
            if usr.casefold() in so.USUARIOS_OMITIDOS or not _en_ventana(fecha_firma, fecha, hasta):
                continue
            clase = _clase(fecha_firma, año_actual)
            if clase == "descartar":
                print(f"   [acción firmada en {_utc(fecha_firma).year}: descartada]")
                continue
            if clase == "previo":
                print(f"   [acción firmada en {_utc(fecha_firma).year}: va a la tabla archivada]")
            dentro += 1
            res["eventos"].append(_evento(usr, fecha_firma, clase, 1, "resp", CODIGO_VEC2))
        print(f"* en [{CODIGO_VEC2}]: {len(bloques)} bloques \"Acción administrativa\", {dentro} con firma dentro de la ventana.")
    except Exception as e:
        print(f"-> Error al leer el VEC2 ({e}). Se reintentará en la próxima ejecución.")
        res["eventos"] = []
        return res
    res["ok"] = True
    return res

#_________________________ Solo usuarios con fila en la tabla _________________________
def filtrar_con_fila(site, eventos, en_tabla):
    """ Deja solo los eventos de usuarios que ya tienen fila en la tabla (nombres normalizados en "en_tabla"). No se añade a nadie ni se comprueba si es biblio.
        Antes se pasan al nombre actual las firmas de usuaros renombrados (solo se consultan los nombres sin fila).
        Lo he modificado, ahora Devuelve (eventos, nombres omitidos). """
    nombres = {so.normalizar(e["usr"]) for e in eventos}
    mapa = {}
    for viejo in sorted(so.inexistentes(site, nombres - set(en_tabla))):
        nuevo = so.renombrado_a(site, viejo)
        if nuevo:
            print(f"-> Firma con nombre antiguo [{viejo}] -> [{nuevo}].")
            mapa[viejo] = nuevo
    out, omitidos = [], set()
    for e in eventos:
        u = so.normalizar(e["usr"])
        u = mapa.get(u, u)
        if u in en_tabla:
            out.append({**e, "usr": u})
        else:
            omitidos.add(u)
    return out, sorted(omitidos, key=so.clave_orden)

def agregar(eventos):
    """-> (puntos, previos, fechas, resp, ediciones)
       puntos / previos: {columna virtual de V02BETA: {usuario: n}} del año actual / del año anterior (tabla archivada);
       fechas: {usuario: {AAAAMMDD: n}} (año actual y anterior, para el datalog);
       resp: {código de página del TAB2 o CODIGO_VEC2: n} y ediciones: n del TAB2, del año actual (Almacén).
       Este comentario pasarlo a documentación cuando limpie todo esto """
    puntos, previos, fechas, resp, ediciones = {}, {}, {}, {}, 0
    for e in eventos:
        col = so.VBETA_TAB if e["parte"] == 0 else so.VBETA_VEC
        destino = puntos if e["clase"] == "actual" else previos
        destino.setdefault(col, {})[e["usr"]] = destino.get(col, {}).get(e["usr"], 0) + 1
        día = e["fecha"].strftime("%Y%m%d")
        fechas.setdefault(e["usr"], {})[día] = fechas.get(e["usr"], {}).get(día, 0) + 1
        if e["clase"] == "actual":
            if e["rol"] == "resp":
                resp[e["cód"]] = resp.get(e["cód"], 0) + 1       # por página del TAB2; las acciones del VEC2 bajo CODIGO_VEC2
            elif e["parte"] == 0:
                ediciones += 1
    return puntos, previos, fechas, resp, ediciones

#_________________________ Tabla _________________________
def sumar_a_tabla(texto, puntos):
    """ Suma "puntos" ({columna virtual: {usuario: n}}) a las filas /Sysop y recalcula TOTAL. Devuelve (texto, acciones, afectados). """
    líneas = texto.split('\n')
    acciones, afectados = 0, set()
    for i, ln in enumerate(líneas):
        m = so._FILA_SYSOP.match(ln)
        if not m:
            continue
        usr = so.normalizar(m.group(1))
        fila = ln
        for col, dic in puntos.items():
            n = dic.get(usr, 0)
            if n:
                fila, antes, después = so.sumar_a_columna(fila, col, n)
                acciones += n
                afectados.add(usr)
                print(f"   [{usr}] {col}: {antes} -> {después}")
        if fila != ln:
            líneas[i] = so._poner(fila, "TOTAL", sum(so._valor(fila, c) for c in so.COLUMNAS_SUMA))
    return '\n'.join(líneas), acciones, afectados

def poner_fecha_vbeta(texto, fecha_str):
    parsed = wtp.parse(texto)
    for t in parsed.templates:
        if t.name.strip().endswith("/Fechas"):
            t.set_arg(so.COLUMNA_VBETA, fecha_str)
            return str(parsed)
    raise ValueError("no se encuentra la plantilla /Fechas en la tabla")

#_________________________ Almacén _________________________
def actualizar_almacén(site, resp_por_código, n_ediciones):
    """ Suma al Almacén las respuestas del TAB2 por código de página (TABMISC, ...), las del VEC2 (VECVER2) y las ediciones del TAB2 (TABEDIT).
        Solo se anotan las claves de ALMACEN_V02 (config); el resto se avisa y no se suma.
        Instancias {{/datos|etiqueta|CÓDIGO|n}}: el código es el 2.º parámetro y el contador (un número) el 3.º """
    sumas = {c.upper(): n for c, n in resp_por_código.items() if n}
    if n_ediciones:
        sumas["TABEDIT"] = n_ediciones
    for cód in sorted(c for c in sumas if c not in ALMACEN_V02):
        print(f"   -> [Almacén] AVISO: «{cód}» no está en ALMACEN_V02 (config): {sumas.pop(cód)} sin anotar.")
    if not sumas:
        return
    pag = pywikibot.Page(site, ALMACEN)
    if not pag.exists():
        print(f"-> No existe {ALMACEN}: no se actualiza el almacén.")
        return
    parsed = wtp.parse(pag.text)
    hechos = set()
    for t in parsed.templates:
        nom = t.name.strip().lower()
        if not nom.endswith("/datos"):
            continue
        a2 = t.get_arg("2")
        cód = a2.value.strip().upper() if a2 else ""
        if cód not in sumas or cód in hechos:
            continue
        a3 = t.get_arg("3")
        nuevo, antes = so.sumar_a_valor(a3.value.strip() if a3 else "", sumas[cód])
        t.set_arg("3", nuevo)
        hechos.add(cód)
        print(f"   -> [Almacén] {cód}: {antes} -> {nuevo}")
    for cód in sorted(set(sumas) - hechos):
        print(f"   -> [Almacén] AVISO: no hay instancia para {cód}; {sumas[cód]} sin anotar.")
    if hechos:
        pag.text = str(parsed)
        pag.save(summary="Bot: Datos de la versión beta actualizados en el almacén.", minor=True)

#_________________________ Principal _________________________
def main(prueba=False):
    site = pywikibot.Site('es', 'wikipedia')
    ahora = datetime.now(timezone.utc)
    hasta = ahora.replace(second=0, microsecond=0)         # las firmas se leen hasta el inicio de este minuto (sin incluirlo)
    fecha_str = ahora.strftime("%d-%m %H:%M")
    año_actual = ahora.year
    if año_actual < AÑO_INICIO:
        print(f"-> TAB2 y VEC2 empiezan en {AÑO_INICIO}: se omiten.")
        return

    p_tab = pywikibot.Page(site, TABLA_STATS)
    texto = p_tab.get(force=True)
    año_tab = leer_año_tabla(texto)
    if año_tab != año_actual:
        print(f"-> La tabla es del año {año_tab} y estamos en {año_actual}: se omite hasta que se reinicie.")
        return
    fecha = leer_fecha_vbeta(texto, año_tab, ahora)
    if fecha is None:
        print(f"-> {so.COLUMNA_VBETA} sin fecha válida en /Fechas: se omite.")
        return False

    # ¿Qué páginas han cambiado? Una consulta para todas; solo se leen las que sí.
    secciones = {f"{RUTA_BASE_TAB2}{suf}": cód for suf, cód in SECCIONES_TAB2.items()}
    códigos = {**secciones, PAGINA_VEC2: CODIGO_VEC2}
    try:
        texto_log = pywikibot.Page(site, LOG_TOTALES).get(force=True)
        ultimas, inexistentes = consultar_ultimas(site, list(códigos))
        texto_control = pywikibot.Page(site, LOG_CIERRES).get(force=True)
    except Exception as e:
        print(f"-> No se pudo comprobar si hay cambios en TAB2 y VEC2 ({e}). Se reintentará en la próxima ejecución.")
        return False
    if inexistentes:
        print(f"   AVISO: no existen: {', '.join(inexistentes)}")
    vistas = lg.leer_ultimas_v2(texto_log)
    hay_bloque = vistas is not None
    if not hay_bloque:
        print(f"   AVISO: no existe el bloque <!--{lg.BLOQUE_V2}-- en el datalog: no se anotarán las revisiones evaluadas (se leerán todas las páginas posteriores a la fecha).")
        vistas = {}
    cambiadas, a_anotar = detectar_cambios(ultimas, códigos, vistas, fecha, hasta)
    if not hay_bloque:
        a_anotar = {}
    if not cambiadas:
        print(f"-> VBETA: sin cambios en TAB2 ni VEC2 desde {fecha:%d-%m-%Y %H:%M}. Nada que hacer.")
        return
    if not prueba and not t1.toca_lentas(texto_control, ahora):     # pasada rápida: solo se vacía |biblios=, sin puntuar ni anotar nada
        r_tab = analizar_tab2(site, [(cód, t) for t, cód in secciones.items() if t in cambiadas], fecha, hasta, año_actual)
        return None if r_tab["ok"] else False
    print(f"\n______________________________| VBETA: TAB2 y VEC2 |______________________________\n")
    print(f"Ventana de lectura: de {fecha:%d-%m-%Y %H:%M} a {hasta:%d-%m-%Y %H:%M} UTC (sin incluir el final)." + ("  [PRUEBA: no se guarda nada]" if prueba else ""))
    print(f"Páginas con cambios: {len(cambiadas)} ({', '.join(secciones.get(t, CODIGO_VEC2) for t in [*secciones, PAGINA_VEC2] if t in cambiadas)}).\n")

    r_tab = analizar_tab2(site, [(cód, t) for t, cód in secciones.items() if t in cambiadas], fecha, hasta, año_actual, guardar=not prueba)
    r_vec = analizar_vec2(site, PAGINA_VEC2, fecha, hasta, año_actual) if PAGINA_VEC2 in cambiadas else {"ok": True, "eventos": []}
    if not (r_tab["ok"] and r_vec["ok"]):
        print("\n-> Alguna parte falló: no se toca la tabla y la fecha no avanza. Se reintentará en la próxima ejecución.")
        return False

    en_tabla = so.nombres_en_tabla(texto)
    eventos, omitidos = filtrar_con_fila(site, r_tab["eventos"] + r_vec["eventos"], en_tabla)
    if omitidos:
        print(f"-> Sin fila en la tabla, se omiten: {', '.join(omitidos)}.")
    if not eventos:
        print("\n-> Nada nuevo que puntúe: la tabla y la fecha de V02BETA no se tocan.")
        if prueba:
            print(f"[PRUEBA] se anotarían como evaluadas: {a_anotar}")
        elif a_anotar:
            try:
                lg.guardar_v2(site, LOG_TOTALES, ahora, {}, a_anotar)
            except Exception as e:
                print(f"Error al anotar las revisiones evaluadas en el datalog: {e}")
        return
    puntos, previos, fechas, resp, ediciones = agregar(eventos)

    nuevo, acciones, afectados = sumar_a_tabla(texto, puntos)
    nuevo = poner_fecha_vbeta(nuevo, fecha_str)
    txt_cont = "1 acción" if acciones == 1 else f"{acciones} acciones"
    txt_bib = "1 bibliotecario" if len(afectados) == 1 else f"{len(afectados)} bibliotecarios"
    resumen = f"Bot: Actualizando {txt_cont} para {txt_bib} (versión beta)." if acciones else "Bot: Actualizando fecha de control (versión beta)."
    if prueba:
        print(f"\n[PRUEBA] Se guardaría la tabla: \"{resumen}\"")
        print(f"[PRUEBA] puntos: {puntos}\n[PRUEBA] año anterior: {previos}\n[PRUEBA] almacén: {resp}, ediciones {ediciones}\n[PRUEBA] datalog: {fechas}; revisiones evaluadas: {a_anotar}")
        return
    try:
        p_tab.text = nuevo
        p_tab.save(summary=resumen, minor=True)
    except Exception as e:
        print(f"\nError al guardar la tabla ({e}). La fecha no avanza: se reintentará en la próxima ejecución.")
        return False
    print(f"\nTABLA ACTUALIZADA\n->Resumen:\"{resumen}\"")

    # Lo demás solo después de guardar la tabla
    try:
        actualizar_almacén(site, resp, ediciones)
    except Exception as e:
        print(f"Error al actualizar el almacén: {e}")
    if previos:
        print(f"\n-> Puntos del año {año_actual - 1} detectados. Se trasladan a la tabla archivada...")
        try:
            if not ar.trasladar_al_archivo(site, TABLA_STATS, año_actual - 1, previos):
                print(f"PUNTOS PENDIENTES para Archivo/{año_actual - 1} (añadir a mano): {previos}")
        except Exception as e:
            print(f"Error al actualizar la tabla archivada: {e}")
            print(f"PUNTOS PENDIENTES para Archivo/{año_actual - 1} (añadir a mano): {previos}")
    try:                                   # cierres + revisiones evaluadas, en UN solo guardado
        if lg.guardar_v2(site, LOG_TOTALES, ahora, fechas, a_anotar) is False:
            print(f"PUNTOS PENDIENTES para cierres (añadir a mano): {fechas}")
    except Exception as e:
        print(f"Error al actualizar el datalog: {e}")
        print(f"PUNTOS PENDIENTES para cierres (añadir a mano): {fechas}")

if __name__ == "__main__":
    sys.exit(0 if main(prueba="--prueba" in sys.argv) is not False else 1)