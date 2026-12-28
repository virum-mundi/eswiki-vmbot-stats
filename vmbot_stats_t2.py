#------------------------------------------------------------------------------------------------------------------------------#
# SCRIPT PRINCIPAL de actualización de ESTADO DEL TABLÓN: [[WP:Bibliotecarios/Estado actual del tablón de los bibliotecarios]] #
#------------------------------------------------------------------------------------------------------------------------------#

import pywikibot
import wikitextparser as wtp
import re
from datetime import datetime, timezone, timedelta
from pywikibot.textlib import TimeStripper
import vmbot_stats_t2_audit as au  # script de auditoría anual
from vmbot_stats_config import (LOG_CIERRES, TABLA_ESTADO, RUTA_BASE_TAB)

site = pywikibot.Site('es', 'wikipedia')
ahora_utc = datetime.now(timezone.utc)
año_actual = ahora_utc.year

PAGINAS_TAB = {
    "TABMISC": "Miscelánea",
    "TABCCVP": "Nombres inapropiados y vandalismo persistente",
    "TABETQT": "Violaciones de etiqueta",
    "TABG3RR": "3RR",
    "TABPROT": "Protección de artículos",
    "TABREST": "Solicitudes de restauración",
    "TABNCDB": "Solicitudes de nueva consulta",
    "TABFUTR": "Fusión de historiales",
    "TABFLAG": "Permisos"
}
MESES_ES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]

def limpiar_espacios_plantilla(nombre_p, wtp_obj):
    for t in wtp_obj.templates:
        if t.name.strip().lower() == nombre_p.lower():
            t.name = t.name.strip()
            for arg in t.arguments:
                arg.name = arg.name.strip()
                arg.value = arg.value.strip()
    return wtp_obj

def normalizar_plantilla_str(txt, nombre_p):
    primera = nombre_p[0]
    patrón = r'\{\{\s*[' + primera.upper() + primera.lower() + r']' + re.escape(nombre_p[1:]) + r'\s*(\||\s*\}\})'
    if re.search(patrón, txt):
        try:
            parsed = wtp.parse(txt)
            parsed = limpiar_espacios_plantilla(nombre_p, parsed)
            return str(parsed)
        except Exception:
            pass
    return txt

def calcular_categoría_tiempo(texto_entrada, ts, ahora_dt):
    líneas = texto_entrada.split('\n')
    texto_evaluar_firma = ""
    encontrado = False
    for idx, ln in enumerate(líneas):
        if re.search(r'^\s*;\s*Usuario\s+que', ln, re.IGNORECASE):
            texto_evaluar_firma = ln
            if idx + 1 < len(líneas):
                texto_evaluar_firma += f" {líneas[idx + 1]}"
            encontrado = True
            break
    if not encontrado:
        for idx, ln in enumerate(líneas):
            if re.search(r'Fecha\s+y\s+firma\s*:', ln, re.IGNORECASE):
                match_derecha = re.search(r'Fecha\s+y\s+firma\s*:\s*(.*)', ln, re.IGNORECASE)
                texto_evaluar_firma = match_derecha.group(1).strip() if match_derecha else ""
                if idx + 1 < len(líneas):
                    texto_evaluar_firma += f" {líneas[idx + 1]}"
                encontrado = True
                break
    if not encontrado or not ts.timestripper(texto_evaluar_firma):
        match_cuerpo_previo = re.search(r'^([\s\S]*?)(?=;\s*Respuesta)', texto_entrada, re.IGNORECASE)
        if match_cuerpo_previo:
            texto_cuerpo = match_cuerpo_previo.group(1)
            líneas_cuerpo = texto_cuerpo.split('\n')
            for ln_c in líneas_cuerpo:
                if ts.timestripper(ln_c):
                    texto_evaluar_firma = ln_c
                    break
    if not texto_evaluar_firma.strip(): return None
    fecha_dt = ts.timestripper(texto_evaluar_firma)
    if not fecha_dt: return None
    if fecha_dt.tzinfo is None: 
        fecha_dt = fecha_dt.replace(tzinfo=timezone.utc)
    días = (ahora_dt - fecha_dt).days
    if días <= 3: return "0"
    elif días <= 30: return "1"
    elif días <= 90: return "2"
    else: return "3"

def hay_estructura_mensual(sufijo):
    """ True si el archivo del año en curso ya está dividido por meses (existe .../AAAA/01). """
    return pywikibot.Page(site, f"{RUTA_BASE_TAB}{sufijo}/{año_actual}/01").exists()

def auditoría_histórica_arch(sufijo, ahora_dt, estructura_mensual):
    total_archivado = 0
    print(f" -> Calculando archivados del mes en curso ({MESES_ES[ahora_dt.month - 1]})...", end="")

    if not estructura_mensual:
        print(" estructura anual detectada")
        print(f"   -> Calculando archivados del año actual ({año_actual})...")
        page_anual = pywikibot.Page(site, f"{RUTA_BASE_TAB}{sufijo}/{año_actual}")
        if page_anual.text:
            total_archivado = au.contar_respuestas_en_wikitexto(page_anual.text)
        return total_archivado

    print()
    page_hist = pywikibot.Page(site, f"{RUTA_BASE_TAB}{sufijo}/{año_actual}/{ahora_dt.month:02d}")
    if page_hist.text:
        total_archivado = au.contar_respuestas_en_wikitexto(page_hist.text)
    return total_archivado

# La tabla vive en LOG_CIERRES, caso $tabla2 del #switch; la fecha (AAAAMMDDHHMMSS, UTC), en el caso $fecha2.
# El formato visible lo pone la wiki con {{#time:}}.
_PATRÓN_FECHA = re.compile(r'(\|\s*\$fecha2\s*=[ \t]*)(\d*)')

def _poner_fecha(texto, fecha):
    if _PATRÓN_FECHA.search(texto):
        return _PATRÓN_FECHA.sub(lambda m: m.group(1) + fecha, texto, count=1)
    nuevo, n = re.subn(r'[ \t]*(\|\s*\$tabla2\s*=)', lambda m: f" | $fecha2 = {fecha} {m.group(1)}", texto, count=1)
    if not n:
        raise ValueError(f"falta el caso $tabla2 en [[{LOG_CIERRES}]]")
    return nuevo

def componer_resumen(secciones, marcadores=0, especial=None):
    """ Resumen de edición del guardado de LOG_CIERRES. """
    if especial:
        return especial
    partes = []
    if secciones:
        partes.append(f"{secciones} {'sección' if secciones == 1 else 'secciones'} del estado del TAB")
    if marcadores:
        partes.append(f"{marcadores} {'marcador' if marcadores == 1 else 'marcadores'} del panel")
    return "Bot: Actualizando " + (" y ".join(partes) or "registro de fecha") + "."

def actualizar_tabla(txt_stats):
    """ Recibe el texto de LOG_CIERRES y devuelve (texto nuevo, nº de secciones cambiadas, resumen especial o None). NO guarda. """
    ahora_dt = ahora_utc
    ts = TimeStripper(site)
    parsed_stats = wtp.parse(txt_stats)

    print(f"\n===========================================================================")
    print(f"                        VMBot-Stats para estado TAB                        ")
    print(f"===========================================================================\n")
    print(f"Iniciando escaneo de los tablones activos:")
    
    # Cambio de año y auditoría de diciembre: la marca y el histórico viven en TABLA_ESTADO
    marca = au.PATRÓN_MARCA.search(pywikibot.Page(site, TABLA_ESTADO).get(force=True))
    if not marca or int(marca.group(1)) > año_actual:
        print(f" -> AVISO: falta la marca de año en [[{TABLA_ESTADO}]] (o no es válida). No se toca la tabla.")
        return txt_stats, 0, None
    cambio_anual = False
    if año_actual > int(marca.group(1)):
        txt_stats = au.ejecutar_cambio_anual_tablon(site, TABLA_ESTADO, txt_stats, PAGINAS_TAB, año_actual, int(marca.group(1)))
        cambio_anual = True
    elif ahora_dt.month == 1 and ahora_dt.day >= 10 and marca.group(2).lower() == "control-bot":
        print("\n[AUDITORÍA ANUAL] Etiqueta de control detectada.")
        try:
            au.recalcular_diciembre_anterior(site, TABLA_ESTADO, RUTA_BASE_TAB, PAGINAS_TAB, año_actual - 1, año_actual)
        except Exception as e:
            print(f" -> ERROR en la auditoría de diciembre ({e}). Se reintentará.")
    parsed_stats = wtp.parse(txt_stats)

    match_fecha = _PATRÓN_FECHA.search(txt_stats)
    fecha_vieja = match_fecha.group(2) if match_fecha else ""
    fecha_vieja_dt = datetime.strptime(fecha_vieja, "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc) if len(fecha_vieja) == 14 else None
    mes_tabla_str = MESES_ES[fecha_vieja_dt.month - 1] if fecha_vieja_dt else ""
    mes_actual_sistema_str = MESES_ES[ahora_dt.month - 1]
    
    es_nuevo_mes = (mes_tabla_str != "" and mes_tabla_str != mes_actual_sistema_str)
    entradas_stats = {}
    estructura_mensual = {}
    
    for cod, sufijo in PAGINAS_TAB.items():
        ruta_completa = f"{RUTA_BASE_TAB}{sufijo}/Actual"
        print(f"\n[{cod}]: {PAGINAS_TAB[cod]}")
        print(f" -> Calculando total de entradas en el tablón...")
        page = pywikibot.Page(site, ruta_completa)
        txt_page = page.text
        if not txt_page:
            print(f"   -> AVISO: La página no tiene contenido actual o no existe."); continue
        entradas_stats[cod] = {
            "A0":0, "A1":0, "A2":0, "A3":0, "A9":0,
            "P0":0, "P1":0, "P2":0, "P3":0, "P9":0,
            "RE":0, "ARCH":0
        }
        txt_page_limpio = re.sub(r'\[\[Categoría:[\s\S]*?\]\]', '', txt_page)
        entradas_solicitudes = re.split(r'(?m)^(?===+[^=]+==+\s*$)', txt_page_limpio)
        total_entradas_reales = 0
        for i, sec in enumerate(entradas_solicitudes):
            if i == 0 or not sec.strip(): continue
            total_entradas_reales += 1
            match_respuesta = re.search(r';\s*Respuesta\s*:?\s*([\s\S]*)', sec, re.IGNORECASE)
            es_resuelta = False
            es_procesada = False
            if match_respuesta:
                texto_bloque_resp = match_respuesta.group(1).strip()
                texto_bloque_resp = re.sub(r'<!--[\s\S]*?-->', '', texto_bloque_resp).strip()
                if texto_bloque_resp and "a rellenar por un bibliotecario" not in texto_bloque_resp.lower():
                    texto_bloque_resp = normalizar_plantilla_str(texto_bloque_resp, "admintab")
                    texto_bloque_resp = normalizar_plantilla_str(texto_bloque_resp, "en proceso")
                    texto_bloque_resp = normalizar_plantilla_str(texto_bloque_resp, "en curso")
                    parsed_sec = wtp.parse(texto_bloque_resp)
                    tiene_admintab_vacía = False
                    tiene_flag_en_trámite = False
                    for t in parsed_sec.templates:
                        nom_t = t.name.strip().lower()
                        if nom_t == "admintab":
                            args_reales = [a for a in t.arguments if a.value.strip()]
                            if not args_reales: tiene_admintab_vacía = True
                            else:
                                p_1 = t.get_arg("1").value.strip() if t.get_arg("1") else ""
                                if p_1 == "$0" or p_1.startswith("$0:"): tiene_flag_en_trámite = True
                        elif nom_t in ["en proceso", "en curso"]: tiene_flag_en_trámite = True
                    if tiene_flag_en_trámite: es_procesada = True
                    elif not tiene_admintab_vacía: es_resuelta = True
            if es_resuelta: entradas_stats[cod]["RE"] += 1
            else:
                rango = calcular_categoría_tiempo(sec, ts, ahora_dt)
                if rango is None:
                    llave_error = "P9" if es_procesada else "A9"
                    entradas_stats[cod][llave_error] += 1
                    continue
                estado_letra = "P" if es_procesada else "A"
                entradas_stats[cod][f"{estado_letra}{rango}"] += 1
        estructura_mensual[cod] = hay_estructura_mensual(sufijo)
        entradas_stats[cod]["ARCH"] = auditoría_histórica_arch(sufijo, ahora_dt, estructura_mensual[cod])
        cuando = "mes" if estructura_mensual[cod] else "AÑO (!)"
        print(f" -> Estado actual: total entradas: {total_entradas_reales}; suma archivados del {cuando}: {entradas_stats[cod]['ARCH']}")

    print(f"\n[PASO FINAL]: Analizando actualización de la tabla...\n")

    secciones_modificadas = 0
    
    for t_m in parsed_stats.templates:
        if au.es_partab(t_m):
            cod_m = t_m.get_arg("1").value.strip() if t_m.get_arg("1") else ""
            if not cod_m and len(t_m.arguments) > 0: cod_m = t_m.arguments[0].value.strip()
            if cod_m in entradas_stats:
                v_str_m = str(t_m)
                datos_nuevos = entradas_stats[cod_m]
                val_arch_actual_en_tabla = t_m.get_arg("ARCH").value.strip() if t_m.get_arg("ARCH") else "0"
                
                match_fracción = re.search(r'^(\d+)\s*\+\s*(\d+)$', val_arch_actual_en_tabla)
                if match_fracción:
                    val_x = int(match_fracción.group(1))
                else:
                    val_x = int(val_arch_actual_en_tabla) if val_arch_actual_en_tabla.isdigit() else 0
                
                sufijo_m = PAGINAS_TAB[cod_m]
                tiene_estructura_mensual = estructura_mensual[cod_m]
                
                if es_nuevo_mes:
                    print(f"[HITO NUEVO MES] Detectada discordancia de mes ({mes_tabla_str} -> {mes_actual_sistema_str}).")
                    print(f" -> Recalculando total de meses anteriores acumulados para [{cod_m}]...")
                    val_x_nuevo = 0
                    if ahora_dt.month > 1 and tiene_estructura_mensual:
                        for m_ant in range(1, ahora_dt.month):
                            p_h_ant = pywikibot.Page(site, f"{RUTA_BASE_TAB}{sufijo_m}/{año_actual}/{m_ant:02d}")
                            if p_h_ant.text: val_x_nuevo += au.contar_respuestas_en_wikitexto(p_h_ant.text)
                    val_x = val_x_nuevo
                
                if not tiene_estructura_mensual:
                    val_y = datos_nuevos["ARCH"] - val_x
                else:
                    val_y = datos_nuevos["ARCH"]
                
                for k_param, val_num in datos_nuevos.items():
                    if k_param == "ARCH":
                        t_m.set_arg("ARCH", f"{val_x}+{val_y}")
                    else:
                        t_m.set_arg(k_param, str(val_num))
                        
                if str(t_m) != v_str_m:
                    secciones_modificadas += 1
                    print(f"Editando datos actuales para [{cod_m}]...")

    txt_stats = str(parsed_stats)
    # sin fecha todavía (primera vez) o con 12 h de antigüedad: se escribe
    forzar_latido_12h = not fecha_vieja_dt or (ahora_dt - fecha_vieja_dt) >= timedelta(hours=12)

    cambio_datos_tabla = (secciones_modificadas > 0)
    if not (cambio_datos_tabla or forzar_latido_12h or cambio_anual):
        print("-> La tabla está al día; sin cambios.")
        return txt_stats, 0, None

    txt_stats = _poner_fecha(txt_stats, ahora_dt.strftime("%Y%m%d%H%M%S"))
    especial = None
    if cambio_anual:
        especial = "Bot: Ajuste anual de la tabla del tablón."
    elif es_nuevo_mes:
        especial = "Bot: Ejecutando ajuste mensual de los archivados de este año."
    return txt_stats, secciones_modificadas, especial

def analizar_solicitudes_tab():
    """ Uso suelto (python vmbot_stats_t2.py). En el workflow lo llama vmbot_stats_panel. """
    pág = pywikibot.Page(site, LOG_CIERRES)
    original = pág.get(force=True)
    nuevo, secciones, especial = actualizar_tabla(original)
    if nuevo != original:
        resumen = componer_resumen(secciones, especial=especial)
        pág.text = nuevo
        pág.save(summary=resumen, minor=True)
        print(f"\n¡Tabla actualizada! -> Resumen: '{resumen}'")

if __name__ == "__main__":
    analizar_solicitudes_tab()