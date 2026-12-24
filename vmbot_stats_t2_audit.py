
# AUDITORÍA ANUAL para Script 2: Archivado del año saliente del TAB (no toca el estado actual del tablon).
# Inserta bajo la tabla los históricos del año saliente: TOTAL de entradas de cada sección.
# Se activa la primera edición del año nuevo (cuando la tabla ya se ha reinjiciado manualmente mediante plantilla).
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

def ejecutar_cambio_anual_tablon(site, TABLA_STATS, PAGINAS_TAB, año_actual, año_tab):
    print(f"\n[ALERTA ANUAL] Detectado cambio de año ({año_tab} -> {año_actual}). Inicializando reajustes...")
    p_tab = pywikibot.Page(site, TABLA_STATS)
    txt_t = p_tab.text
    parsed = wtp.parse(txt_t)

    totales_antes_de_dic = {}
    totales_solo_dic = {}

    for cod in PAGINAS_TAB.keys():
        totales_antes_de_dic[cod] = 0
        totales_solo_dic[cod] = 0

    for t in parsed.templates:
        if es_partab(t):
            cod_m = t.get_arg("1").value.strip() if t.get_arg("1") else ""
            if cod_m in totales_antes_de_dic:
                val_arch = t.get_arg("ARCH").value.strip() if t.get_arg("ARCH") else "0"
                match_fracción = re.search(r'^(\d+)\s*\+\s*(\d+)$', val_arch)
                if match_fracción:
                    totales_antes_de_dic[cod_m] = int(match_fracción.group(1))
                    totales_solo_dic[cod_m] = int(match_fracción.group(2))
                else:
                    totales_antes_de_dic[cod_m] = int(val_arch) if val_arch.isdigit() else 0
                    totales_solo_dic[cod_m] = 0

    línea_archivo_nueva = f"{{{{/Archivo|{año_tab}"
    for cod_m in PAGINAS_TAB.keys():
        x_previo = totales_antes_de_dic[cod_m]
        y_dic = totales_solo_dic[cod_m]
        línea_archivo_nueva += f"|{cod_m}={x_previo}+{y_dic}"
    línea_archivo_nueva += "}}"

    txt_mod = txt_t
    txt_mod = re.sub(
        r'<!--\s*NO BORRAR\s*--\s*Marca-año:\d{4}/corriente\s*-->',
        f'<!--NO BORRAR -- Marca-año:{año_actual}/control-bot-->',
        txt_mod
    )

    patrón_contenedor = r'(\{\{\s*lista de columnas dinámica[\s\S]*?contenido\s*=\s*)([\s\S]*?)(\}\})'
    match_cont = re.search(patrón_contenedor, txt_mod, re.IGNORECASE)
    if not match_cont:
        print(f" -> AVISO: no se encontró el contenedor de archivos históricos; no se añade la línea de {año_tab}.")
    elif f"/Archivo|{año_tab}" in match_cont.group(2):
        print(f" -> La línea del archivo histórico de {año_tab} ya existe; no se añade de nuevo.")
    else:
        i = match_cont.start(2)
        txt_mod = txt_mod[:i] + f"{línea_archivo_nueva}\n" + txt_mod[i:]
        print(f" -> Plantilla del archivo histórico de {año_tab} creada en formato X+Y.")

    parsed_mod = wtp.parse(txt_mod)
    params_a_resetear = ["A0", "A1", "A2", "A3", "A9", "P0", "P1", "P2", "P3", "P9", "RE"]
    for t in parsed_mod.templates:
        if es_partab(t):
            for p_k in params_a_resetear:
                t.set_arg(p_k, "0")
            t.set_arg("ARCH", "0+0")

    p_tab.text = str(parsed_mod)
    p_tab.save(summary="Bot: AUDITORÍA ANUAL: Ejecutando ajustes anuales de la tabla de estado del tablón.", minor=True)
    print(" -> Reajuste anual de la tabla completado. Continuará con normalidad.")
    return p_tab.text

def recalcular_diciembre_anterior(site, txt_página, RUTA_BASE_TAB, PAGINAS_TAB, año_viejo, año_actual):
    parsed = wtp.parse(txt_página)

    dict_auditoría_dic = {}
    for cod_m, sufijo in PAGINAS_TAB.items():
        page_dic = pywikibot.Page(site, f"{RUTA_BASE_TAB}{sufijo}/{año_viejo}/12")
        cuenta_dic = contar_respuestas_en_wikitexto(page_dic.text) if page_dic.exists() else 0
        dict_auditoría_dic[cod_m] = cuenta_dic
        print(f" -> [AUDITORÍA] Calculadas {cuenta_dic} respuestas reales para diciembre de [{cod_m}].")

    for t in parsed.templates:
        if t.name.strip().endswith("/Archivo"):
            arg_año = t.get_arg("1").value.strip() if t.get_arg("1") else ""
            if arg_año == str(año_viejo):
                for cod_m, cuenta_real_dic in dict_auditoría_dic.items():
                    if t.get_arg(cod_m):
                        val_param = t.get_arg(cod_m).value.strip()
                        match_v = re.search(r'^(\d+)\s*\+\s*(\d+)$', val_param)
                        if match_v:
                            val_x = int(match_v.group(1))
                            suma_final_cerrada = val_x + cuenta_real_dic
                            t.set_arg(cod_m, str(suma_final_cerrada))
                break

    txt_página = str(parsed)
    txt_página = re.sub(
        r'<!--\s*NO BORRAR\s*--\s*Marca-año:\d{4}/control-bot\s*-->',
        f'<!--NO BORRAR -- Marca-año:{año_actual}/corriente-->',
        txt_página
    )
    return txt_página