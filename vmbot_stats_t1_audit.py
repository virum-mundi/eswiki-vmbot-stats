
# CAMBIO DE AÑO para Script 1: archiva la tabla del año anterior y reinicia la tabla actual.
# Se ejecuta ANTES del script principal. Si el año de /Actual coincide con el actual, no hace nada.
#  1. Copia el contenido de la tabla en TABLA_STATS/Archivo/AAAA (pisándola si ya existe), quitando Actual, /Intro, /Archivo y /Fechas y poniendo en su lugar un aviso y un encabezado con el año.
#  2. En la tabla actual pone a 0 los contadores de todas las plantillas /Sysop, deja /Fechas tal cual y fija en /Actual el año nuevo y control=1.

import re
from datetime import datetime, timezone
import pywikibot
from vmbot_stats_config import TABLA_STATS, COLUMNA_VBETA

RESUMEN = "Bot: Nuevo año detectado, archivando tabla y reiniciando. ¡Feliz Año Nuevo!"
AVISO_ARCHIVO = ('{{Aviso|encabezado=<div style="padding: 4px; text-align: center">Esta es una página de archivo de la tabla estadística</div>|imagen=}}')
CABECERA_ARCHIVO = ('<div style="text-align: center; margin-top: 30px">\'\'\'<big>Tabla estadística de YYYY (archivo)</big>\'\'\'<br>Archivado por [[Usuario:VMBot-Stats|VMBot]]</div>')

# Cambio en vez de importar que sean todos parámetros locales, así no se dispersa.
# Plantillas de la tabla, con subpágina relativa ({{/Sysop|...}}) o ruta completa. Sin llaves anidadas (¿se dice amindadas? no lo sé).
_PLANTILLAS_ARCHIVO = re.compile(r'\{\{\s*[^{}|]*?/(Actual|Intro|Archivo|Fechas)\s*(?:\|[^{}]*)?\}\}\n?')
_PLANTILLA_ACTUAL = re.compile(r'\{\{\s*[^{}|]*?/Actual\s*(?:\|[^{}]*)?\}\}')
_PLANTILLA_SYSOP = re.compile(r'\{\{\s*[^{}|]*?/Sysop\s*\|[^{}]*\}\}')
_RESTO_PLANTILLAS = re.compile(r'\{\{\s*[^{}|]*?/(?:Actual|Intro|Archivo|Fechas)\b')
_AÑO_ACTUAL = re.compile(r'\{\{\s*[^{}|]*?/Actual\s*\|\s*(\d{4})\s*[|}]')
# parámetro con nombre (no numérico) y valor numérico: |TABMISC = 3
_PARAM_VBETA = re.compile(r'(\|\s*' + re.escape(COLUMNA_VBETA) + r'\s*=\s*)\d+(?:\+\d+)?(?=\s*[|}])')   # V02BETA tiene formato a+b (TAB2+VEC2): se reinicia a 0+0
_PARAM_NUMÉRICO = re.compile(r'(\|\s*(?!\d+\s*=)[^|={}\s]+\s*=\s*)\d+(?=\s*[|}])')


def preparar_archivo(texto, año):
    cabecera = AVISO_ARCHIVO + "\n" + CABECERA_ARCHIVO.replace("YYYY", str(año))
    colocada = [False]
    def _sub(m):
        salto = "\n" if m.group(0).endswith("\n") else ""
        if m.group(1) in ("Actual", "Intro") and not colocada[0]:
            colocada[0] = True
            return cabecera + salto
        return ""
    nuevo = _PLANTILLAS_ARCHIVO.sub(_sub, texto)
    if not colocada[0]:
        raise ValueError("No se encontró ninguna plantilla /Actual ni /Intro que sustituir.")
    if _RESTO_PLANTILLAS.search(nuevo):
        raise ValueError("Queda alguna plantilla /Actual, /Intro, /Archivo o /Fechas sin tratar (¿llaves anidadas?).")
    return nuevo.replace("bibliotecarios]]", "bibliotecarios/Archivo]]")

# Fila entera (con su salto de línea) de una plantilla /Sysop marcada como ex bibliotecario.
_FILA_EX = re.compile(r'(?m)^[ \t]*\{\{\s*[^{}|]*?/Sysop\s*\|[^{}]*\|\s*stat\s*=\s*\$ex\s*(?:\|[^{}]*)?\}\}[ \t]*\r?\n')

def reiniciar_tabla(texto, año_nuevo):
    texto = _FILA_EX.sub('', texto)    # los ex bibliotecarios quedan solo en el archivo
    texto = _PLANTILLA_SYSOP.sub(lambda m: _PARAM_NUMÉRICO.sub(r'\g<1>0', _PARAM_VBETA.sub(r'\g<1>0+0', m.group(0))), texto)

    def _actual(m):
        s = re.sub(r'(\|\s*)\d{4}(?=\s*[|}])', rf'\g<1>{año_nuevo}', m.group(0), count=1)
        if re.search(r'\|\s*control\s*=', s):
            return re.sub(r'(\|\s*control\s*=\s*)[^|}]*', r'\g<1>1', s, count=1)
        return s[:-2] + "|control=1" + s[-2:]
    texto = _PLANTILLA_ACTUAL.sub(_actual, texto, count=1)

    m = _AÑO_ACTUAL.search(texto)
    if not m or int(m.group(1)) != año_nuevo:
        raise ValueError("No se ha podido fijar el año nuevo en /Actual.")
    return texto

def copiar_plantilla_sysop(site, año):
    orig = pywikibot.Page(site, f"{TABLA_STATS}/Sysop")
    dest = pywikibot.Page(site, f"{TABLA_STATS}/Archivo/{año}/Sysop")
    dest.text = orig.text
    dest.save(summary=f"Bot: Creando plantilla Sysop para el archivo de {año}.", minor=False)
    print(f"-> Plantilla copiada en [[{dest.title()}]].")

def crear_categoría_cdb(site, año):
    cat = pywikibot.Page(site, f"Categoría:Wikipedia:Consultas de borrado de {año}")
    if not cat.exists():
        cat.text = f"{{{{CDBCat}}}}\n{{{{Categoría contenedor}}}}\n\n[[Categoría:Wikipedia:{año}]]\n[[Categoría:Wikipedia:Consultas de borrado por año]]"
        cat.save(summary="Bot: Creando categoría pendiente de consultas de borrado.", minor=False)

def main():
    site = pywikibot.Site('es', 'wikipedia')
    año_actual = datetime.now(timezone.utc).year

    p_tab = pywikibot.Page(site, TABLA_STATS)
    original = p_tab.text
    m = _AÑO_ACTUAL.search(original)
    if not m:
        print("No se encuentra el año en la plantilla /Actual de la tabla. Cambio de año omitido.")
        return
    año_tab = int(m.group(1))
    if año_tab == año_actual:
        print(f"La tabla ya es de {año_actual}. Nada que hacer.")
        return
    if año_tab > año_actual:
        print(f"AVISO: la tabla es de {año_tab}, posterior al año actual ({año_actual}). Cambio de año omitido.")
        return

    print(f"NUEVO AÑO DETECTADO: tabla de {año_tab}, año actual {año_actual}.")
    texto_archivo = preparar_archivo(original, año_tab)
    texto_nuevo = reiniciar_tabla(original, año_actual)

    # 0) Plantilla Sysop del archivo
    copiar_plantilla_sysop(site, año_tab)
    
    # 1) Archivo (primero: si falla, la tabla sigue intacta y se reintenta en la siguente ejecución)
    p_arch = pywikibot.Page(site, f"{TABLA_STATS}/Archivo/{año_tab}")
    existía = p_arch.exists()
    p_arch.text = texto_archivo
    p_arch.save(summary=RESUMEN, minor=False)
    print(f"-> Tabla de {año_tab} archivada en [[{p_arch.title()}]]" + (" (pisaba una página existente)." if existía else "."))

    # 2) Reinicio de la tabla actual
    p_tab.text = texto_nuevo
    p_tab.save(summary=RESUMEN, minor=False)
    print(f"-> Tabla reiniciada para {año_actual}. ¡Feliz Año Nuevo!")

    # 3) Categoría de las consultas de borrado del año nuevo
    crear_categoría_cdb(site, año_actual)


if __name__ == "__main__":
    main()