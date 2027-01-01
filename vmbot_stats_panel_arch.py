
# ARCHIVO ANUAL DEL PANEL DE CONTROL: al cambiar de año guarda una copia del panel del año que termina en Wikipedia:Bibliotecarios/Panel de control/Archivo/AAAA
# Lo llama vmbot_stats_panel.py en el primer pase del año nuevo, antes de reiniciar losm arcadores.
# El año del panel es el de su título (Año actual: '''AAAA''') o, si falta, el de las estampas de las plantillas /Totales de borr, ocul, bloq, prot y flag.
# Si es anterio al año actual, se archiva y el script del panel pone el año actual en el título. Si el archivo ya existe, no se toca.

import re
import pywikibot

GRIS_LETRA = "#a0aec0"           # letra de los botones redondos de la izquierda
GRIS_LOGO = "#a0aec0"            # fondo del logo de la esquina superior izquierda
GRIS_RESOLVER = "#aaaaaa"        # "inactivo" y "archivado" en el pie de las tarjetas
GRIS_ARCHIVO = "#aaaaaa"         # la palabra "Archivo" que se añade al título
RAYA = "—"                       # valor de las tarjetas de arriba
CLAVES_CON_ESTAMPA = ("borr", "ocul", "bloq", "prot", "flag")
PATRON_TITULO = re.compile(r"(Año actual:\s*''')(\d{4})(''')")      # cabecera del panel: Año actual: '''YYYY'''

def año_del_título(texto):
    m = PATRON_TITULO.search(texto)
    return int(m.group(2)) if m else None

def poner_año_título(texto, año_actual):
    m = PATRON_TITULO.search(texto)
    if not m or int(m.group(2)) >= año_actual:
        return texto
    return texto[:m.start(2)] + str(año_actual) + texto[m.end(2):]

def año_de_estampas(texto):
    patrón = (r"\{\{\s*/Totales\s*\|\s*(?:" + "|".join(CLAVES_CON_ESTAMPA) + r")\s*\|[^{}]*?\|\s*(\d{14})\s*\}\}")
    años = [int(m.group(1)[:4]) for m in re.finditer(patrón, texto)]
    return max(años) if años else None

def transformar(texto, año):
    avisos = []

    def sub(patrón, repl, t, nombre, esperado=None, flags=0):
        t2, n = re.subn(patrón, repl, t, flags=flags)
        if (esperado is None and n == 0) or (esperado is not None and n != esperado):
            avisos.append(f"{nombre}: se esperaban {'al menos 1' if esperado is None else esperado} y hay {n}")
        return t2

    t = texto
    # 1) Botones redondos de la izquierda: sin enlace y letra gris
    t = sub(r'\[\[[^\]|]+\|<span (title="[^"]*" class="vmp-navlink")>([^<]*)</span>\]\]',
            lambda m: f'<span {m.group(1)} style="color: {GRIS_LETRA}">{m.group(2)}</span>', t, "botones con enlace", 4)
    t = sub(r'class="vmp-nav vmp-nav-on">([^<]*)</div>',
            lambda m: f'class="vmp-nav"><span class="vmp-navlink" style="color: {GRIS_LETRA}">{m.group(1)}</span></div>', t, "botón superior", 1)

    # 2) Fondo del logo: de azul a gris
    t = sub(r'<div class="vmp-logo">', f'<div class="vmp-logo" style="background-color: {GRIS_LOGO}">', t, "fondo del logo", 1)

    # 3) Fecha final del enlace de xtools (-MM-DD actuales -> -12-31) y {{CURRENTYEAR}} -> año en texto
    t = sub(r"-\s*\{\{\s*CURRENTMONTH2\s*\}\}\s*-\s*\{\{\s*CURRENTDAY2\s*\}\}", "-12-31", t,
            "mes y día del enlace de xtools", 1, re.I)
    t = sub(r"\{\{\s*CURRENTYEAR\s*\}\}", str(año), t, "{{CURRENTYEAR}}", None, re.I)

    # 4) Columnas de 30 días: en el archivo no tienen sentido, se quitan enteras (título, filas y "ver todo")
    t = sub(r'<div class="vmp-list">\s*<div class="vmp-list-head">Últimos 30 días</div>.*?<div class="vmp-more">[^\n]*?</div>\s*</div>[ \t]*\n',
            '', t, "columnas de 30 días", 2, re.S)

    # La columna del año conserva su ancho (media caja): rejilla de dos columnas con la segunda vacía; en pantallas estrechas, una sola
    t = sub(r'<div class="vmp-cols">',
            '<div class="vmp-cols" style="display: grid; grid-template-columns: repeat(auto-fill, minmax(max(240px, 40%), 1fr))">',
            t, "ancho de las columnas", 2)

    # 5) Plantillas {{/xxx}} -> {{../../xxx}}
    t = sub(r"\{\{\s*/", "{{../../", t, "plantillas {{/...", None)

    # 6) Tarjetas de arriba (vmp-act): valores a raya; enlaces de "resolver" sin enlace y en gris
    t = sub(r'(<div class="vmp-card vmp-act">\s*<div><div class="vmp-label">.*?</div><div class="vmp-num">).*?(</div>)',
            lambda m: m.group(1) + RAYA + m.group(2), t, "valores de las tarjetas de arriba", 8, re.S)
    inactivo = f"<span style=\"color: {GRIS_RESOLVER}\">''inactivo''</span>"
    t = sub(r"\[\[[^\]|]+\|'''resolver'''\]\]", lambda m: inactivo, t, "enlaces de resolver", 7)
    t = sub(r'(<div class="vmp-foot">)inactivo(</div>)', lambda m: m.group(1) + inactivo + m.group(2), t, "inactivo de la tarjeta Otros", 1)
    # 6b) "ver tabla" se quita entero, para que la tarjeta quede como las demás de arriba
    t = sub(r'<div class="vmp-sub">\[\[[^\]]*\|ver tabla\]\]</div>', '', t, "enlace ver tabla", 1)
    # 6c) Tarjetas de abajo: los enlaces del pie pasan a ser el texto "archivado" (cursiva, mismo gris que "resolver")
    t = sub(r'(<div class="vmp-foot">)[^\n]*\[[^\n]*(</div>)',
            lambda m: m.group(1) + f"<span style=\"color: {GRIS_RESOLVER}\">''archivado''</span>" + m.group(2),
            t, "pies de las tarjetas de abajo", 8)

    # 7) Rankings: título de la columna del año y enlaces "ver todo"
    t = sub(r">Año en curso</div>", ">Datos anuales</div>", t, "títulos de las columnas del año", 2)
    t = sub(r"\[\[(Wikipedia:Bibliotecarios/Estadísticas de ediciones administrativas manuales)\|ver todo\]\]",
            lambda m: "[[" + m.group(1) + "/Archivo/" + str(año) + "|ver todo]]", t,
            "enlace de ediciones manuales", 1)

    # 8) Título: "| Archivo" en gris al final del título
    t = sub(r'(<span class="vmp-head-title">[^<]*)(</span>)',
            lambda m: m.group(1) + f' <span style="color: #bbbbbb"><small>|</small></span> <span style="color: {GRIS_ARCHIVO}">Archivo</span>' + m.group(2),
            t, "título del panel (| Archivo)", 1)

    t = t.replace("bibliotecarios]]", "bibliotecarios/Archivo]]")    # categoría de archivo
    # Comprobación final: lo que no debería quedar
    for patrón, qué in ((r"\{\{\s*CURRENT(?:YEAR|MONTH2|DAY2)", "queda algún {{CURRENT...}}"),
                        (r"\{\{\s*/", "queda alguna plantilla {{/..."),
                        (r"vmp-nav-on", "queda algún botón resaltado"),
                        (r"Últimos 30 días", "queda alguna columna de 30 días"),
                        (r"adminstats/es\.wikipedia\.org\|", "queda el enlace de xtools sin fechas")):
        if re.search(patrón, t, re.I):
            avisos.append(qué)
    return t, avisos

def archivar_si_procede(site, título_panel, texto_panel, año_actual):
    año = año_del_título(texto_panel)
    if año is None:
        año = año_de_estampas(texto_panel)
        print("   AVISO [archivo]: no se encontró el año en el título (Año actual: '''AAAA'''); se usa el de las estampas.")
    if año is None or año >= año_actual:
        return False
    título = f"{título_panel}/Archivo/{año}"
    pág = pywikibot.Page(site, título)
    if pág.exists():
        print(f"   [archivo] {título} ya existe: no se vuelve a crear.")
        return False
    texto, avisos = transformar(texto_panel, año)
    for a in avisos:
        print(f"   AVISO [archivo]: {a}")
    pág.text = texto
    pág.save(summary=f"Bot: Archivando el panel de control de {año}.")
    print(f"   [archivo] creada [[{título}]].")
    return True