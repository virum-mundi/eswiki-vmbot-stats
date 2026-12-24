
# REGISTROS VARIOS DE MEMORIA Y CÁLCULOS CORRESPONDIENTES DATALOG

import re
import time
from datetime import timedelta, timezone
import pywikibot
from pywikibot import pagegenerators
import vmbot_stats_t1_sysop as so
import vmbot_stats_t1_diffs as dh

# Corregir y arreglar estos comentarios (si aún tienen errores):

# <!--30d-manuales:cierres--  Puntos ya cerrados o archivados, por fecha.  Línea:  usuario|AAAAMMDD:n,...
# Los suma el script 1 cuando los detecta: CDB (cierre y {{Admin}}), CAB y desbloqueos con la fecha de hoy; TAB y VEC archivados con la fecha de su firma; también vbeta (TAB2 y VEC2, una vez por semana). Al guardar quita las fechas de más de 30 días (las líneas de usuario se quedan). Se escribe aquí y no en firmas para que, al archivarse un hilo, el punto conserve su fecha.
# <!--30d-manuales:firmas--   Hilos todavía vivos en el TAB y en VEC, por la fecha de su firma.
# Línea:  usuario|AAAAMMDD:n,...   Se recalcula entero en cada ejecución (no guarda nada). . Comprobación: lo que baja de este bloque (por usuario y fecha, dentro de la ventana) debe haber llegado a cierres como archivado; si baja más de lo archivado, se avisa por pantalla (hilo borrado a mano, página vaciada, fallo de lectura...). En ambos bloques: Los usuarios sin línea se añaden si son bibliotecarios; si no, se ignoran.
# <!--v2beta-ult--   Solo para vbeta: por página del TAB2 y VEC2, id de la última revisión ya evaluada (así no se vuelven a leer páginas sin cambios). Línea:  CÓDIGO|idDeRevisión   No forma parte de los 30 días: quien sume puntos no debe leerlo.

DIAS = 30
_SELLO = "%Y%m%d%H%M%S"
_PARTIR_TAB = r'(?m)^(?===+[^=]+==+\s*$)'

def _utc(ts):
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)

def _patrón(nombre):
    return re.compile(r'(<!--30d-manuales:' + nombre + r'--[ \t]*\n)(.*?)(-->)', re.S)

#_________________________ Leer y escribir los bloques _________________________
def _leer_días(cadena):
    d = {}
    for par in cadena.split(','):
        f, _, n = par.partition(':')
        if f.strip().isdigit() and n.strip().isdigit():
            d[f.strip()] = int(n)
    return d

def _texto_días(d):
    return ",".join(f"{f}:{n}" for f, n in sorted(d.items()))

def _líneas_datos(cuerpo):
    """ Líneas del bloque sin la marca de tiempo ni las vacias. """
    return [ln.strip() for ln in cuerpo.split('\n') if ln.strip() and not re.fullmatch(r'\d{14}', ln.strip())]

def _leer_líneas(cuerpo):
    """ líneas usuario|AAAAMMDD:n,... -> {usuario: {AAAAMMDD: n}} (el nombre es el primer campo y los días el último)"""
    datos = {}
    for ln in _líneas_datos(cuerpo):
        partes = ln.split('|')
        if partes[0].strip():
            datos[so.normalizar(partes[0])] = _leer_días(partes[-1]) if len(partes) > 1 else {}
    return datos

def _puntos_bloque(texto, bloque):
    """{(usuario, AAAAMMDD): n} de un bloque <!--nombre-- ... -->."""
    m = re.search(r'<!--' + re.escape(bloque) + r'--[ \t]*\n(.*?)-->', texto, re.S)
    datos = _leer_líneas(m.group(1)) if m else {}
    return {(u, f): n for u, días in datos.items() for f, n in días.items()}

def contar_cambios(antes, después, *bloques):
    """ Marcas que cambia entre dos versiones de la página en los bloques indicados: cada marca añadida o quitada cuenta 1.
        Si una misma marca (usuario y fecha) sale de un bloque y entra en otro d e los indicados, el traslado cuenta 1. """
    altas, bajas = {}, {}
    for b in bloques:
        a, d = _puntos_bloque(antes, b), _puntos_bloque(después, b)
        for k in a.keys() | d.keys():
            dif = d.get(k, 0) - a.get(k, 0)
            if dif > 0:
                altas[k] = altas.get(k, 0) + dif
            elif dif < 0:
                bajas[k] = bajas.get(k, 0) - dif
    return sum(max(altas.get(k, 0), bajas.get(k, 0)) for k in altas.keys() | bajas.keys())

def resumen_marcas(x, y):
    """ Resumen de edición único del datalog. x: marcas de botones; y: marcas de manuales (firmas y cierres, TAB2 y VEC2 incluidos).  """
    partes = [f"{n} {'marca' if n == 1 else 'marcas'} de {de}" for n, de in ((x, "botones"), (y, "manuales")) if n]
    return f"Bot: Actualizad{'a' if x + y == 1 else 'as'} " + " y ".join(partes) + "." if partes else "Bot: Actualizando el datalog."

def _reemplazar_bloque(texto, nombre, líneas, sello):
    m = _patrón(nombre).search(texto)
    return texto[:m.start(2)] + sello + "\n" + "\n".join(líneas) + "\n" + texto[m.end(2):]

def _sumar_días(dest, orig):
    for u, días in orig.items():
        d = dest.setdefault(u, {})
        for f, n in días.items():
            d[f] = d.get(f, 0) + n

def _trasladar_renombrados(site, puntos, conocidos):
    """ Firmas con un nombre antiguo (usuario renombrado que ya no existe) - sus puntos pasan al nombre actual."""
    for viejo in sorted(so.inexistentes(site, set(puntos) - set(conocidos))):
        nuevo = so.renombrado_a(site, viejo)
        if nuevo and viejo in puntos:
            print(f"-> Firma con nombre antiguo [{viejo}] -> [{nuevo}].")
            _sumar_días(puntos, {nuevo: puntos.pop(viejo)})

def _añadir_puntos(site, datos, puntos, límite):
    """ Suma "puntos" {usuario: {día: n}} a "datos"  (las líneas del bloque). Solo días de la ventana de 30 días y usuarios que ya tienen línea o son biblios. 
    Devuelve las acciones añadidas. """
    conocidos = set(datos)
    _trasladar_renombrados(site, puntos, conocidos)
    añadidas = 0
    for usr, días in sorted(puntos.items()):
        válidos = {f: n for f, n in días.items() if f >= límite}
        if not válidos or (usr not in conocidos and not so.es_sysop(site, usr)):
            continue
        _sumar_días(datos, {usr: válidos})
        añadidas += sum(válidos.values())
        print(f"-> [{usr}] +{sum(válidos.values())} en cierres.")
    return añadidas

#_________________________ Hilos vivos (sin archivar), fechados por su firma _________________________
def _título_hilo(hilo):
    m = re.match(r'^(==+[^=]+==+)', hilo.strip())
    return m.group(1).strip() if m else None

TEXTOS_VIVOS = {}      # título -> texto de las páginas vivas leídas en esta ejecución (el panel reutiliza el de VEC en vey de volver a pedirlo)

def calcular_vivos(site, fuentes, ahora, dias=DIAS):
    """ {usuario: {AAAAMMDD: n}} de los hilos que siguen en las páginas vivas. fuentes: [(título, "tab" | "vec")].
        Escribe en pantalla qué ha encontrado en cada página (para depurar). """
    límite = (ahora - timedelta(days=dias - 1)).strftime("%Y%m%d")
    vivos = {}
    TEXTOS_VIVOS.clear()
    páginas = [(pywikibot.Page(site, título), título, tipo) for título, tipo in fuentes]
    # Todas las páginas vivas en lotes de 50 por consulta (antes: exists() + text = 2 consultas por página). Tras precargarlas, exists() y text no piden nada más.
    list(pagegenerators.PreloadingGenerator([p for p, _, _ in páginas]))
    for pag, título, tipo in páginas:
        if not pag.exists():
            print(f"* vivos en [{título}]: la página no existe."); continue
        est = {"total": 0, "dentro": 0, "fuera": 0, "sin_fecha": 0, "sin_respuesta": 0}
        def punto(usr, fecha):
            d = fecha.strftime("%Y%m%d")
            if d >= límite:
                v = vivos.setdefault(usr, {})
                v[d] = v.get(d, 0) + 1
                est["dentro"] += 1
            else:
                est["fuera"] += 1
        texto = TEXTOS_VIVOS[título] = pag.text
        if tipo == "tab":
            for hilo in re.split(_PARTIR_TAB, texto):
                if not _título_hilo(hilo):
                    continue
                est["total"] += 1
                biblio, ediciones, fecha = dh.puntuar_hilo(site, hilo, con_fecha=True)
                if not biblio and not ediciones:
                    est["sin_respuesta"] += 1
                elif fecha is None:
                    est["sin_fecha"] += 1
                else:
                    for u in ([biblio] if biblio else []) + list(ediciones):
                        punto(u, fecha)
            unidad = "hilos"
        else:
            for bloque in dh.bloques_acción_vec(texto):
                est["total"] += 1
                firmas = so.firmas_con_fecha(site, bloque)
                if firmas:
                    punto(*firmas[-1])
                else:
                    est["sin_fecha"] += 1
            unidad = 'bloques "Acción administrativa"'
        print(f"* vivos en [{título}]: {est['total']} {unidad}; {est['dentro']} puntos dentro de la ventana, {est['fuera']} fuera, "
              f"{est['sin_fecha']} sin fecha de firma" + (f", {est['sin_respuesta']} sin respuesta" if tipo == "tab" else "") + ".")
    return vivos

#_________________________ Comprobación: lo que baja de firmas debe haberse archivado _________________________
def comprobar_bajadas(previo, vivos, archivados, límite):
    """ previo/vivos/archivados: {usuario: {AAAAMMDD: n}}. Por cada usuario y fecha dentro de la ventana, lo que ha bajado en firmas respecto a la ejecución anterior debería estar en lo archivado en esta ejecución. Avisa de lo que baja y no consta archivado (hilo borrado a mano, página vacidaa, fallo de lectura...). Si consta más archivado que bajado no es un fallo: hilos archivados entre dos ejecuciones o antes del último reseteo. Devuelve el número de puntos sin explicar. """
    sin_explicar = []
    for u, días in previo.items():
        for f, n in días.items():
            if f < límite:
                continue
            baja = n - vivos.get(u, {}).get(f, 0)
            if baja > 0:
                falta = baja - archivados.get(u, {}).get(f, 0)
                if falta > 0:
                    sin_explicar.append((u, f, falta))
    if sin_explicar:
        total = sum(n for _, _, n in sin_explicar)
        print(f"   [registro] AVISO: {total} puntos han bajado de firmas sin constar como archivados (revisar: borrado manual, página vaciada, "
              f"fallo de lectura o tabla sin guardar):")
        for u, f, n in sorted(sin_explicar):
            print(f"      [{u}] {f}: -{n}")
    return sum(n for _, _, n in sin_explicar)

#_________________________ Actualizar la página _________________________
def preparar_registro(site, ahora, fuentes_vivas, dias=DIAS):
    """ Lo lento (leer los hilos vivos), antes de leer la página datalog. None si falla: entonces el bloque firmas no se toca. """
    try:
        return calcular_vivos(site, fuentes_vivas, ahora.replace(microsecond=0), dias)
    except Exception as e:
        print(f"   [registro] Error al leer los hilos vivos: {e}. El bloque firmas no se toca.")
        return None

def aplicar_registro(site, texto, ahora, puntos, vivos, dias=DIAS, archivados=None):
    """ Este comentario pasará a documentación:
        Aplica a "texto" (la página datalog) los bloques firmas y cierres. No lee ni guarda nada.
        puntos: {usuario: {AAAAMMDD: n}} puntos nuevos de esta ejecución -> bloque cierres (se suman a lo que haya).
        vivos: resultado de preparar_registro (None = no se toca el bloqe firmas).
        archivados: {usuario: {AAAAMMDD: n}} TAB y VEC archivados en esta ejecución (ya incluidos en `puntos`); solo sirve para la comprobación.
        Devuelve el texto nuevo (el mismo si no hay cambios)."""
    ahora = ahora.replace(microsecond=0)
    sello = ahora.strftime(_SELLO)
    límite = (ahora - timedelta(days=dias - 1)).strftime("%Y%m%d")
    nuevo = texto

    m = _patrón("firmas").search(texto)
    if m is None:
        print("   [registro] No se encuentra el bloque <!--30d-manuales:firmas--.")
    elif vivos is not None:
        conocidos = set(_leer_líneas(m.group(2)))
        ignorados = sorted(u for u in vivos if u not in conocidos and not so.es_sysop(site, u))
        if ignorados:
            print(f"   [registro] firmas: se ignoran por no ser bibliotecarios ni tener línea: {ignorados}")
        vivos = {u: d for u, d in vivos.items() if u not in ignorados}
        comprobar_bajadas(_leer_líneas(m.group(2)), vivos, archivados or {}, límite)
        líneas = [f"{u}|{_texto_días(vivos.get(u, {}))}" for u in sorted(conocidos | set(vivos))]
        print(f"   [registro] firmas: {len(vivos)} usuarios con hilos vivos, {sum(sum(d.values()) for d in vivos.values())} acciones.")
        if líneas != _líneas_datos(m.group(2)):
            nuevo = _reemplazar_bloque(nuevo, "firmas", líneas, sello)

    m = _patrón("cierres").search(texto)
    if m is None:
        print("   [registro] No se encuentra el bloque <!--30d-manuales:cierres--.")
    else:
        datos = _leer_líneas(m.group(2))
        podadas = 0                          # depurar: se quitan las fechas de más de 30 días (las líneas de usuario se quedan)
        for d in datos.values():
            for f in [f for f in d if f < límite]:
                del d[f]
                podadas += 1
        if podadas:
            print(f"-> {podadas} fechas de más de {dias} días eliminadas de cierres.")
        añadidas = _añadir_puntos(site, datos, puntos, límite) if puntos else 0
        if añadidas or podadas:
            líneas = [f"{u}|{_texto_días(datos[u])}" for u in sorted(datos)]
            nuevo = _reemplazar_bloque(nuevo, "cierres", líneas, sello)

    return nuevo

#_________________________ Guardado único del datalog _________________________
_BLOQUES = ("30d-manuales:cierres", "30d-manuales:firmas", "30d-botones", "v2beta-ult")   # los tres bloques que escribe el bot en la página

def _bloque_completo(texto, nombre):
    return re.search(r'<!--' + re.escape(nombre) + r'--[ \t]*\n.*?-->', texto, re.S)

def _trasplantar(fresco, original, nuevo):
    """ Si alguien ha editado la página mientras corría el bot: sobre la versión freca solo se ponen los bloques propios que han cambiado. """
    texto = fresco
    for nombre in _BLOQUES:
        mn, mo, mf = _bloque_completo(nuevo, nombre), _bloque_completo(original, nombre), _bloque_completo(texto, nombre)
        if not (mn and mf):
            continue
        if mo and mn.group(0) == mo.group(0):
            continue                                   # este bloque no ha cambiado en esta ejecución
        texto = texto[:mf.start()] + mn.group(0) + texto[mf.end():]
    return texto

def guardar_datalog(site, título, original, nuevo, resumen, intentos=3):
    """ El ÚNICO guardado de la página datalog por ejecución. "original" es el texto leído al empezar; "nuevo", el resultado de aplicar firmas, cierres y panel. Se relee justo antes de escribir y se reintenta si falla. Devuelve True (guardado), None (no había nada que guardar) o False (no se pudo guardar)."""
    if nuevo == original:
        print("   [datalog] Sin cambios: no se guarda.")
        return None
    for intento in range(1, intentos + 1):
        try:
            pag = pywikibot.Page(site, título)
            fresco = pag.get(force=True)
            if fresco != original:
                print("   [datalog] La página ha cambiado durante la ejecución: se trasplantan solo los bloques propios.")
                texto = _trasplantar(fresco, original, nuevo)
            else:
                texto = nuevo
            if texto == fresco:
                print("   [datalog] Sin cambios que guardar.")
                return None
            pag.text = texto
            pag.save(summary=resumen, minor=True)
            print(f"   [datalog] Guardado: \"{resumen}\"")
            return True
        except Exception as e:
            print(f"   [datalog] Intento {intento}/{intentos} fallido: {e}")
            if intento < intentos:
                time.sleep(5)
    print("   [datalog] ERROR: no se pudo guardar.")
    return False

#_________________________ Bloque v2beta-ult: última revisión evaluada de cada página de TAB2 y VEC2 (solo vbeta) _________________________
BLOQUE_V2 = "v2beta-ult"

def _patrón_v2():
    return re.compile(r'(<!--' + re.escape(BLOQUE_V2) + r'--[ \t]*\n)(.*?)(-->)', re.S)

def leer_ultimas_v2(texto):
    """ Bloque <!--v2beta-ult--: {código de página: id de la última revisión ya evaluada por vbeta}. None si el bloque no existe."""
    m = _patrón_v2().search(texto)
    if m is None:
        return None
    out = {}
    for ln in _líneas_datos(m.group(2)):
        cód, _, rev = ln.partition("|")
        if cód.strip() and rev.strip().isdigit():
            out[cód.strip().upper()] = int(rev.strip())
    return out

def poner_ultimas_v2(texto, ultimas, ahora):
    """ Reescribe el bloque v2beta-ult con {código: id de revisión} (marca de tiempo en la primera línea, como los demás bloques). """
    m = _patrón_v2().search(texto)
    líneas = "\n".join(f"{c}|{r}" for c, r in sorted(ultimas.items()))
    cuerpo = ahora.replace(microsecond=0).strftime(_SELLO) + "\n" + (líneas + "\n" if líneas else "")
    return texto[:m.start(2)] + cuerpo + texto[m.end(2):]

def guardar_v2(site, título, ahora, puntos, ultimas, dias=DIAS):
    """ Uso de vbeta: en UN solo guardado de la página datalog, suma `puntos` ({usuario: {AAAAMMDD: n}}) al bloque cierres y pone al día el bloque v2beta-ult con `ultimas` ({código: id de revisión}; se mezcla con lo que haya). No toca firmas ni panel. Devuelve True (guardado), None (nada que guardar) o False (no se pudo). """
    pag = pywikibot.Page(site, título)
    if not pag.exists():
        print(f"   [registro] No existe [{título}].")
        return False
    original = pag.get(force=True)
    nuevo = original
    if puntos:
        nuevo = aplicar_registro(site, nuevo, ahora, puntos, None, dias)
    if ultimas:
        previas = leer_ultimas_v2(nuevo)
        if previas is None:
            print(f"   [registro] No se encuentra el bloque <!--{BLOQUE_V2}--: no se anota la última revisión evaluada de TAB2 y VEC2.")
        elif {**previas, **ultimas} != previas:
            nuevo = poner_ultimas_v2(nuevo, {**previas, **ultimas}, ahora)
    if nuevo == original:
        return None
    y = contar_cambios(original, nuevo, "30d-manuales:firmas", "30d-manuales:cierres")
    return guardar_datalog(site, título, original, nuevo, resumen_marcas(0, y))

#_________________________ Arranque: relleno único con lo ya archivado en TAB y VEC _________________________
def _puntos_edición(site, tipo, antes, después, por_defecto):
    """ {usuario: {AAAAMMDD: n}} de los hillos (TAB) o bloques "Acción administrativa" (VEC) que desaparecen en esta edición, con la fecha de su firma (si no la hay, la de la edición). """
    out = {}
    def punto(usr, fecha):
        _sumar_días(out, {usr: {(fecha or por_defecto).strftime("%Y%m%d"): 1}})
    if tipo == "tab":
        for h in dh.hilos_desaparecidos(antes, después):
            biblio, ediciones, fecha = dh.puntuar_hilo(site, h, con_fecha=True)
            if fecha is None:                  # sin fecha de respuesta (param. 2) no cuenta, igual que en calcular_vivos
                continue
            for u in ([biblio] if biblio else []) + list(ediciones):
                punto(u, fecha)
    else:
        quedan = set(dh.bloques_acción_vec(después))
        for b in dh.bloques_acción_vec(antes):
            if b in quedan:
                continue
            firmas = so.firmas_con_fecha(site, b)
            if firmas:
                punto(*firmas[-1])
    return out

def _revisiones_bot(site, título, usuario_bot, filtro, desde, tope=5000):
    """ Ediciones del bot posteriores a "desde", de la más reciente a la más antigua. """
    page = pywikibot.Page(site, título)
    revs, n_rev, llegó = [], 0, False
    for r in page.revisions(total=tope):
        n_rev += 1
        if _utc(r.timestamp) <= desde:
            llegó = True
            break
        if (r.user or "").lower() != usuario_bot.lower():
            continue
        if filtro and not (r.comment and filtro in r.comment.lower()):
            continue
        revs.append(r)
    if n_rev >= tope and not llegó:
        print(f" AVISO: el historial de [{título}] supera {tope} ediciones y no llega al inicio de la ventana.", end="")
    return page, revs

def _puntos_revs(site, page, tipo, revs):
    out = {}
    for rev in revs:
        if not rev.parentid:
            continue
        textos = []
        for revid in (rev.revid, rev.parentid):
            t = None
            for _ in range(2):                      # un reintento por si falla la conexión
                try:
                    t = page.get_revision(revid, content=True).text
                    break
                except Exception:
                    pass
            textos.append(t)
        if None in textos:
            print(f" [edición {rev.revid} ilegible (¿versión oculta?): se omite]", end="")
            continue
        _sumar_días(out, _puntos_edición(site, tipo, textos[1], textos[0], _utc(rev.timestamp)))
    return out

def arranque(site, título, ahora, fuentes, dias=DIAS, forzar=False):
    """ Pasar a documentación:
        Una sola vez, ANTES de las ejecuciones normales. Rellena el bloque cierres con los puntos de TAB y VEC ya archivados en los últimos `dias` días: ediciones del bot archivador hasta la fecha de /Fechas de cada colimna (lo posterior lo cuenta el script principal, que parte de esa misma fecha, así no se cuenta nada dos veces).
        fuentes: [(título, "tab" | "vec", usuario del bot archivador, filtro de comentario o None, fecha de /Fechas)]. """
    pag = pywikibot.Page(site, título)
    if not pag.exists():
        print(f"   [arranque] No existe [{título}]."); return False
    ahora = ahora.replace(microsecond=0)
    límite = (ahora - timedelta(days=dias - 1)).strftime("%Y%m%d")
    texto = pag.get(force=True)
    m = _patrón("cierres").search(texto)
    if m is None:
        print("   [arranque] No se encuentra el bloque <!--30d-manuales:cierres--."); return False
    datos = _leer_líneas(m.group(2))
    if any(datos.values()) and not forzar:
        print("   [arranque] El bloque cierres ya tiene fechas: no se añade nada (un segundo relleno contaría dos veces lo ya registrado).")
        return False
    puntos = {}
    for título_p, tipo, bot, filtro, hasta in fuentes:
        print(f"* en [{título_p}]:", end="")
        if hasta is None:
            print(" sin fecha válida en /Fechas, se omite."); continue
        page, revs = _revisiones_bot(site, título_p, bot, filtro, ahora - timedelta(days=dias))
        revs = [r for r in revs if _utc(r.timestamp).replace(second=0, microsecond=0) < hasta]
        print(f" {len(revs)} ediciones del bot anteriores a las {hasta:%d-%m %H:%M}.")
        _sumar_días(puntos, _puntos_revs(site, page, tipo, revs))
    añadidas = _añadir_puntos(site, datos, puntos, límite)
    if not añadidas:
        print("   [arranque] No hay puntos que añadir."); return False
    texto = pag.get(force=True)             # releer justo antes de escribir
    líneas = [f"{u}|{_texto_días(datos[u])}" for u in sorted(datos)]
    palabra = "acción manual" if añadidas == 1 else "acciones manuales"
    pag.text = _reemplazar_bloque(texto, "cierres", líneas, ahora.strftime(_SELLO))
    pag.save(summary=f"Bot: Arranque del log {dias} días: {añadidas} {palabra} de TAB y VEC.", minor=True)
    return True