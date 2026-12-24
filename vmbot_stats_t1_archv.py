
# PUNTOS DEL AÑO ANTERIOR - solo para script 1
# Decide si un punto va a la tabla actual o a la archivada (según el año del cierre o de la firma) y, para los del año anterior, los suma directamente en TABLA_STATS/Archivo/AAAA (si existe).

import re
import pywikibot
import vmbot_stats_t1_sysop as so

# Mismas columnas que suman el TOTAL en el script principal y en la auditoría mensual (definidas en sysop)
COLUMNAS_TOTAL = so.COLUMNAS_SUMA
_FILA = so._FILA_SYSOP

# ----- A qué tabla va un punto -----
def clasificar_año(año, año_actual, hay_previo=True):
    if año is None or año_actual is None:
        return "actual"
    a, b = int(año), int(año_actual)
    if a >= b:
        return "actual"
    if a == b - 1 and hay_previo:
        return "previo"
    return "descartar"

def año_de_marca(marca):
    m = re.match(r'\s*(\d{4})\d{4,10}\s*$', marca or "")
    return int(m.group(1)) if m else None

# ----- Sumar puntos a una tabla existente -----
_valor, _poner = so._valor, so._poner

def sumar_a_tabla(site, texto, puntos):
    pts = {}
    for col, dic in puntos.items():
        for u, n in dic.items():
            nu = so.normalizar(u)
            pts.setdefault(col, {})[nu] = pts.get(col, {}).get(nu, 0) + n
    en_tabla = so.nombres_en_tabla(texto)
    so.trasladar_renombrados(site, list(pts.values()), excluir=en_tabla)   # firmas antiguas de usuarios renombrados
    candidatos = {u for dic in pts.values() for u in dic}

    for usr in sorted(candidatos, key=so.clave_orden):
        if usr not in en_tabla and so.es_sysop(site, usr):
            print(f"-> Nuevo bibliotecario detectado en la tabla archivada: [{usr}]. Se añade.")
            texto = so.añadir_sysop_a_tabla(texto, usr)
            en_tabla.add(usr)

    líneas = texto.split('\n')
    acciones, afectados = 0, set()
    for i, ln in enumerate(líneas):
        m = _FILA.match(ln)
        if not m:
            continue
        usr = so.normalizar(m.group(1))
        fila = ln
        for col, dic in pts.items():
            n = dic.get(usr, 0)
            if n:
                fila, antes, después = so.sumar_a_columna(fila, col, n)      # (V02BETA con formato a+b: columnas virtuales VBETA_TAB / VBETA_VEC)
                acciones += n
                afectados.add(usr)
                print(f"   [{usr}] {col}: {antes} -> {después} (año anterior)")
        if fila != ln:
            fila = _poner(fila, "TOTAL", sum(_valor(fila, c) for c in COLUMNAS_TOTAL))
            líneas[i] = fila
    return '\n'.join(líneas), acciones, afectados, sorted(candidatos - en_tabla)

def trasladar_al_archivo(site, tabla_stats, año, puntos):
    pág = pywikibot.Page(site, f"{tabla_stats}/Archivo/{año}")
    if not pág.exists():
        print(f"-> No existe [[{pág.title()}]]: no se pueden trasladar los puntos de {año}.")
        return False
    nuevo, acciones, afectados, sin_fila = sumar_a_tabla(site, pág.text, puntos)
    for u in sin_fila:
        print(f"-> [{u}] no tiene fila en la tabla archivada (y no es bibliotecario): no se suma.")
    if not acciones:
        print("-> Ninguna fila /Sysop de la tabla archivada coincide con los puntos. No se guarda nada.")
        return False
    txt_cont = "1 acción" if acciones == 1 else f"{acciones} acciones"
    txt_bib = "1 bibliotecario" if len(afectados) == 1 else f"{len(afectados)} bibliotecarios"
    resumen = f"Bot: Añadiendo {txt_cont} de {año} para {txt_bib}."
    pág.text = nuevo
    pág.save(summary=resumen, minor=True)
    print(f"\nTABLA ARCHIVADA ACTUALIZADA\n->Resumen:\"{resumen}\"")
    return True