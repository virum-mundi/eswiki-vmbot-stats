
# AUDITORÍA ANUAL para Script 2: Archivado del año saliente del Estado TAB.
# Actualcización reciente para ahorrar recursos:
#  - Las filas /Partab se encuentran ahora en backlog (las guarda el panel); el histórico /Archivo y la marca de año siguen en la propia tabla (se guarda aquí).
# Inserta bajo la tabla los históricos de laño saliente: TOTAL de entradas de cada sección.
# Se activa en la primera ejecución del año nuevo, sin pasos manuales.
# Vuelve a repasar una vez tras el cambio a 10 de enero (para incluir últimos pasos del bot archivador).

import pywikibot
import wikitextparser as wtp
import re

PATRÓN_FIRMA_UNIVERSAL = r'\[\[[_ ]*(?:User|Usuario|Usuaria|User[_ ]talk|Usuario[_ ]discusión|Usuaria[_ ]discusión)[_ ]*:[_ ]*([^\]|]+)'

def es_partab(t):
    """True si la plantilla es /Partab (con o sin ruta delante)"""
    return t.name.strip().endswith("/Partab")

def contar_respuestas_en_wikitexto(txt_h):
    """ Cuenta las secciones con respuesta firmada (o con admintab) en un texto de archivo del tablón.
        Lo usan tanto el script principal como la auditoría de diciembre. """
    cuenta = 0
    txt_limpio = re.sub(r'\[\[Categoría:[\s\S]*?\]\]', '', txt_h)
    entradas_h = re.split(r'(?m)^(?===+[^=]+==+\s*$)', txt_limpio)

    for i_h, sec_h in enumerate(entradas_h):
        if i_h == 0 or not sec_h.strip(): continue

        texto_evaluar = ""
        if "admintab" in sec_h.lower():
            texto_evaluar = sec_h
        else:
            match_resp_h = re.search(r';\s*Respuesta\s*:?\s*([\s\S]*)', sec_h, re.IGNORECASE)
            if match_resp_h:
                texto_evaluar = match_resp_h.group(1)

        if texto_evaluar:
            texto_evaluar_limpio = re.sub(r'<!--[\s\S]*?-->', '', texto_evaluar).strip()
            if texto_evaluar_limpio and re.search(PATRÓN_FIRMA_UNIVERSAL, texto_evaluar_limpio, re.IGNORECASE):
                cuenta += 1

    return cuenta

PATRÓN_MARCA = re.compile(r'<!--\s*NO BORRAR\s*--\s*Marca-año:(\d{4})/(corriente|control-bot)\s*-->', re.IGNORECASE)

def _marca(año, estado):
    return f"<!--NO BORRAR -- Marca-año:{año}/{estado}-->"
_SECCIONES_SIN_USO = {"TABG3RR": "|TABOCUL=0"}      # columna antigua: se mantiene en las líneas del histórico

def ejecutar_cambio_anual_tablon(site, TABLA_ESTADO, txt_log, PAGINAS_TAB, año_actual, año_tab):
    """ En TABLA_ESTADO añade la línea /Archivo del año saliente y pone la marca control-bot (un solo guardado).
        Devuelve el texto de LOG_CIERRES con las filas a cero (NO lo guarda). Si algo falla, no se reinicia nada. """
    print(f"\n[ALERTA ANUAL] Detectado cambio de año ({año_tab} -> {año_actual}). Inicializando reajustes...")
    parsed = wtp.parse(txt_log)

    totales = {}
    for t in parsed.templates:
        if es_partab(t):
            cod = t.get_arg("1").value.strip() if t.get_arg("1") else ""
            if cod in PAGINAS_TAB:
                val = t.get_arg("ARCH").value.strip() if t.get_arg("ARCH") else ""
                m = re.fullmatch(r'(\d+)\s*\+\s*(-?\d+)', val)
                totales[cod] = (int(m.group(1)), int(m.group(2))) if m else (int(val) if val.isdigit() else 0, 0)
    faltan = [cod for cod in PAGINAS_TAB if cod not in totales]
    if faltan:
        raise ValueError(f"faltan filas /Partab en el log ({', '.join(faltan)}); no se reinicia nada")

    p_tab = pywikibot.Page(site, TABLA_ESTADO)
    txt_t = p_tab.get(force=True)
    nuevo = txt_t
    if re.search(r'/Archivo\s*\|\s*' + str(año_tab) + r'\s*\|', txt_t):
        print(f" -> La línea del archivo histórico de {año_tab} ya existe; no se añade de nuevo.")
    else:
        m = re.search(r'\{\{\s*lista de columnas dinámica[\s\S]*?contenido\s*=[ \t]*\n?', txt_t, re.IGNORECASE)
        if not m:
            raise ValueError("no se encontró el contenedor del histórico; no se reinicia nada")
        línea = f"{{{{/Archivo|{año_tab}" + "".join(
            f"|{cod}={totales[cod][0]}+{totales[cod][1]}{_SECCIONES_SIN_USO.get(cod, '')}" for cod in PAGINAS_TAB) + "}}\n"
        nuevo = txt_t[:m.end()] + línea + txt_t[m.end():]
        print(f" -> Línea del archivo histórico de {año_tab} creada en formato X+Y.")
    p_tab.text = PATRÓN_MARCA.sub(_marca(año_actual, "control-bot"), nuevo, count=1)
    p_tab.save(summary=f"Bot: AUDITORÍA ANUAL: Añadiendo el histórico de {año_tab}.", minor=True)

    for t in parsed.templates:
        if es_partab(t):
            for p_k in ["A0", "A1", "A2", "A3", "A9", "P0", "P1", "P2", "P3", "P9", "RE"]:
                t.set_arg(p_k, "0")
            t.set_arg("ARCH", "0+0")

    return str(parsed)

def recalcular_diciembre_anterior(site, TABLA_ESTADO, RUTA_BASE_TAB, PAGINAS_TAB, año_viejo, año_actual):
    """ Cierra las cifras de la línea /Archivo de año_viejo y devuelve la marca a corriente (un solo guardado). """
    p_tab = pywikibot.Page(site, TABLA_ESTADO)
    original = p_tab.get(force=True)
    parsed = wtp.parse(original)
    línea = next((t for t in parsed.templates if t.name.strip().endswith("/Archivo")
                  and t.get_arg("1") and t.get_arg("1").value.strip() == str(año_viejo)), None)
    if línea is None:
        raise ValueError(f"no se encontró la línea /Archivo de {año_viejo}")

    for cod, sufijo in PAGINAS_TAB.items():
        arg = línea.get_arg(cod)
        m = re.fullmatch(r'(\d+)\s*\+\s*(-?\d+)', arg.value.strip()) if arg else None
        if not m:
            continue
        base = f"{RUTA_BASE_TAB}{sufijo}/{año_viejo}"
        if pywikibot.Page(site, f"{base}/01").exists():       # archivo mensual: meses anteriores + diciembre
            dic = pywikibot.Page(site, f"{base}/12")
            total = int(m.group(1)) + (contar_respuestas_en_wikitexto(dic.text) if dic.exists() else 0)
        else:                                                  # archivo anual: se cuenta la página entera
            anual = pywikibot.Page(site, base)
            total = contar_respuestas_en_wikitexto(anual.text) if anual.exists() else int(m.group(1)) + int(m.group(2))
        línea.set_arg(cod, str(total))
        print(f" -> [AUDITORÍA] {año_viejo} [{cod}]: {total}")

    p_tab.text = PATRÓN_MARCA.sub(_marca(año_actual, "corriente"), str(parsed), count=1)
    p_tab.save(summary=f"Bot: AUDITORÍA ANUAL: Cerrando las cifras de {año_viejo}.", minor=True)