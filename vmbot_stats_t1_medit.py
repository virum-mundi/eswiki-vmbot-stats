
# AUDITORÍA MENSUAL para Script 1: contador reactivo del TAB.
# Se activa en la primera ejecución de cada mes (cuando cambia el mes respecto al parámetro 'control').
# Recuenta desde cero todo el año (páginas mensuales o, si no existen, la página anual de cada sección) con las mismas reglas que el recuento diario, y PISA los valores de la tabla.

import pywikibot
import re
import wikitextparser as wtp
from datetime import datetime, timezone
import vmbot_stats_t1_sysop as so
import vmbot_stats_t1_diffs as dh
from vmbot_stats_config import TABLA_STATS, RUTA_BASE_TAB, SECCIONES_TAB

HORA_MINIMA_AUDITORIA = (0, 30)   # UTC: PeriodiBOT archiva cada día entre las 00:03 y las ~00:20; con las páginas en movimiento el recuento no es fiable

COLUMNAS_TOTAL = so.COLUMNAS_SUMA
_FILA = so._FILA_SYSOP

_valor, _poner = so._valor, so._poner      # mismas funciones que la tabla (V02BETA tiene formato a+b)

def contar_archivo(site, ruta, col_sysop, totales):
    page = pywikibot.Page(site, ruta)
    if not page.exists():
        return False
    txt = re.sub(r'\[\[Categoría:[\s\S]*?\]\]', '', page.text)
    for hilo in re.split(r'(?m)^(?===+[^=]+==+\s*$)', txt):
        if not re.match(r'^==+[^=]+==+', hilo.strip()):
            continue
        biblio_sección, biblios_tabedit = dh.puntuar_hilo(site, hilo)
        dh.sumar_puntos_hilo(col_sysop, biblio_sección, biblios_tabedit, totales, {})
    return True

def barrido_anual(site, RUTA_BASE_TAB, SECCIONES_TAB, año, mes_hasta):
    totales = {}
    columnas_auditadas = set()
    for sufijo, col_sysop in SECCIONES_TAB.items():
        n_páginas = 0
        for mes in range(1, mes_hasta + 1):
            if contar_archivo(site, f"{RUTA_BASE_TAB}{sufijo}/{año}/{str(mes).zfill(2)}", col_sysop, totales):
                n_páginas += 1
        origen = "mensuales"
        if not n_páginas and contar_archivo(site, f"{RUTA_BASE_TAB}{sufijo}/{año}", col_sysop, totales):
            n_páginas, origen = 1, "anual"
        if n_páginas:
            columnas_auditadas.add(col_sysop)
            totales.setdefault(col_sysop, {})
            print(f"* en [{col_sysop}]: auditado ({origen}: {n_páginas}).")
        else:
            print(f"* en [{col_sysop}]: sin páginas mensuales ni anual, no se audita.")
    if len(columnas_auditadas) < len(SECCIONES_TAB):
        totales.pop("TABEDIT", None)          # no se puede recalcular si falta alguna sección
    else:
        columnas_auditadas.add("TABEDIT")
        totales.setdefault("TABEDIT", {})
    return totales, columnas_auditadas

def pisar_tabla(site, texto_tabla, totales, columnas):
    en_tabla = so.nombres_en_tabla(texto_tabla)
    candidatos = {u for col in columnas for u in totales.get(col, {})}
    for usr in sorted(candidatos, key=so.clave_orden):
        if so.normalizar(usr) not in en_tabla and so.es_sysop(site, usr):
            print(f"-> Nuevo bibliotecario detectado: [{usr}]. Se añade a la tabla.")
            texto_tabla = so.añadir_sysop_a_tabla(texto_tabla, usr)
            en_tabla.add(so.normalizar(usr))

    líneas = texto_tabla.split('\n')
    for i, ln in enumerate(líneas):
        m = _FILA.match(ln)
        if not m:
            continue
        usr = so.normalizar(m.group(1))
        fila = ln
        for col in sorted(columnas):
            actual = _valor(fila, col)
            nuevo = totales.get(col, {}).get(usr, 0)
            if nuevo != actual:
                print(f"   [{usr}] {col}: {actual} -> {nuevo}")
                fila = _poner(fila, col, nuevo)
        if fila != ln:
            fila = _poner(fila, "TOTAL", sum(_valor(fila, c) for c in COLUMNAS_TOTAL))
            líneas[i] = fila
    return '\n'.join(líneas)

def auditar(site, parsed_stats, RUTA_BASE_TAB, SECCIONES_TAB, año_tab, mes_actual, fecha_str, ahora):
    año = int(año_tab)
    mes_hasta = ahora.month if año == ahora.year else 12
    totales, columnas = barrido_anual(site, RUTA_BASE_TAB, SECCIONES_TAB, año, mes_hasta)

    for tm in parsed_stats.templates:
        nom_tm = tm.name.strip()
        if nom_tm == "/Actual" or nom_tm.endswith("/Actual"):
            tm.set_arg("control", mes_actual)
        elif nom_tm == "/Fechas" or nom_tm.endswith("/Fechas"):
            for col in columnas:
                if col != "TABEDIT":
                    tm.set_arg(col, fecha_str)
    return pisar_tabla(site, str(parsed_stats), totales, columnas)


_ACTUAL = re.compile(r'\{\{\s*[^{}|]*?/Actual\s*(?:\|[^{}]*)?\}\}')
_AÑO = re.compile(r'\|\s*(\d{4})\s*(?=[|}])')
_CONTROL = re.compile(r'\|\s*control\s*=\s*([^|}\s]*)')

def _leer_actual(texto):
    """Devuelve (año_tab, control) de la plantilla /Actual, leídos con regex (sin parsear toda la tabla)."""
    m = _ACTUAL.search(texto)
    if not m:
        return None, None
    plantilla = m.group(0)
    a = _AÑO.search(plantilla)
    c = _CONTROL.search(plantilla)
    return (a.group(1) if a else None), (c.group(1) if c else None)

def crear_categoría_cdb(site, año, mes):
    nombre = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()[mes - 1]
    cat = pywikibot.Page(site, f"Categoría:Wikipedia:Consultas de borrado de {nombre} de {año}")
    if not cat.exists():
        cat.text = f"{{{{CDBCat}}}}\n[[Categoría:Wikipedia:Consultas de borrado de {año}|{mes}]]"
        cat.save(summary="Bot: Creando categoría pendiente de consultas de borrado.", minor=False)

def main():
    site = pywikibot.Site('es', 'wikipedia')
    ahora = datetime.now(timezone.utc)
    mes_actual = str(ahora.month)
    fecha_str = ahora.strftime("%d-%m %H:%M")

    crear_categoría_cdb(site, ahora.year, ahora.month)    # antes de las comprobaciones: también en enero

    p_tab = pywikibot.Page(site, TABLA_STATS)
    texto = p_tab.text
    año_tab, control = _leer_actual(texto)

    # Comprobaciones previas, solo con regex: la tabla no se parsea si no hay que auditar
    if año_tab is None:
        print("No se encuentra la plantilla /Actual en la tabla. Auditoría omitida.")
        return
    if año_tab != str(ahora.year):
        print(f"El año de la tabla ({año_tab}) no coincide con el actual ({ahora.year}). Auditoría omitida.")
        return
    if control == mes_actual:
        print(f"Auditoría del mes {mes_actual} ya realizada (control={control}). Nada que hacer.")
        return

    if (ahora.hour, ahora.minute) < HORA_MINIMA_AUDITORIA:
        print(f"Auditoría mensual pendiente (control={control!r} -> {mes_actual}), pero PeriodiBOT puede estar archivando: se hará a partir de las "
              f"{HORA_MINIMA_AUDITORIA[0]:02d}:{HORA_MINIMA_AUDITORIA[1]:02d} UTC.")
        return

    print(f"AUDITORÍA MENSUAL: control={control!r} -> {mes_actual}")
    parsed = wtp.parse(texto)
    nuevo = auditar(site, parsed, RUTA_BASE_TAB, SECCIONES_TAB, año_tab, mes_actual, fecha_str, ahora)
    if nuevo != texto:
        p_tab.text = nuevo
        p_tab.save(summary="Bot: Auditoría mensual de la tabla.", minor=True)
        print("TABLA AUDITADA Y GUARDADA")
    else:
        print("La auditoría no ha cambiado nada en la tabla.")

if __name__ == "__main__":
    main()