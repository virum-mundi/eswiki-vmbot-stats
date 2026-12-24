
# ARCHIVO ANUAL DEL PANEL DE CONTROL: al cambiar de año guarda una copia del panel del año que termina en Wikipedia:Bibliotecarios/Panel de control/Archivo/AAAA
# Lo llama vmbot_stats_panel.py en el primer pase del año nuevo, antes de reiniciar losm arcadores.
# El año del panel es el de su título (Año actual: '''AAAA''') o, si falta, el de las estampas de las plantillas /Totales de borr, ocul, bloq, prot y flag.
# Si es anterio al año actual, se archiva y el script del panel pone el año actual en el título. Si el archivo ya existe, no se toca.

import re
import pywikibot

GRIS_LETRA = "#a0aec0"           # letra de los botones redondos de la izquierda
GRIS_LOGO = "#a0aec0"            # fondo del logo de la esquina superior izquierda
GRIS_RESOLVER = "#aaaaaa"        # la palabra "resolver" de las tarjetas de arriba
GRIS_ARCHIVO = "#aaaaaa"         # la palabra "Archivo" que se añade al título
RAYA = "—"                       # valor de las tarjetas de arriba
PREFIJOS_30D = ("u2", "u4")      # ids de {{/Usuario|...}} de las columnas de 30 días (se quedan solo con el id)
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
    # 1) Botones redondos de la izquierd: sin enlace, letra más gris; el de arriba, con los colores del os demás
    t = sub(r'\[\[[^\]|]+\|(<span style="display: flex; width: 32px[^"]*">[^<]*</span>)\]\]',
            lambda m: m.group(1).replace("#718096", GRIS_LETRA), t, "botones con enlace", 3)
    t = sub(r"background-color: #e6f2ff; color: #1d8cf8; border: 1px solid #1d8cf8;",
            f"background-color: #f4f7f9; color: {GRIS_LETRA}; border: 1px solid #e1e8ed;", t, "botón superior", 1)

    # 2) Fondo del logo: de azul a gris
    t = sub(r'(<div style="[^"]*?)background-color: #1d8cf8;([^"]*">\[\[Archivo:Wikipedia Administrator\.svg)',
            lambda m: m.group(1) + f"background-color: {GRIS_LOGO};" + m.group(2), t, "fondo del logo", 1)

    # 3) Fecha final del enlace de xtools (-MM-DD actuales -> -12-31) y {{CURRENTYEAR}} -> año en texto
    t = sub(r"-\s*\{\{\s*CURRENTMONTH2\s*\}\}\s*-\s*\{\{\s*CURRENTDAY2\s*\}\}", "-12-31", t,
            "mes y día del enlace de xtools", 1, re.I)
    t = sub(r"\{\{\s*CURRENTYEAR\s*\}\}", str(año), t, "{{CURRENTYEAR}}", None, re.I)

    # 3) Columnas de 30 días: las plantillas /Usuario se quedan solo con el id (la propia plantilla se encarga del texto)
    p30 = "|".join(re.escape(x) for x in PREFIJOS_30D)
    t = sub(r"\{\{\s*/Usuario\s*\|\s*((?:" + p30 + r")\d)\s*(?:\|[^{}]*)?\}\}", r"{{../../Usuario|\1}}", t,
            "plantillas /Usuario de 30 días", 6)

    # 5) Plantillas {{/xxx}} -> {{../../xxx}}
    t = sub(r"\{\{\s*/", "{{../../", t, "plantillas {{/...", None)

    # 6) Tarjetas de arriba (urg...): valores a raya; enlaces de "resolver" sin enlace y en gris
    t = sub(r'(<div id="urg\w+" class="vmp-num">).*?(</div>)', lambda m: m.group(1) + RAYA + m.group(2), t,
            "valores de las tarjetas de arriba", 8, re.S)
    t = sub(r"\[\[[^\]|]+\|('''resolver''')\]\]",
            lambda m: f'<span style="color: {GRIS_RESOLVER}">' + m.group(1) + "</span>", t, "enlaces de resolver")

    # 7) Rankings: título de la columna del año y enlaces "ver todo"
    t = sub(r">Año en curso</div>", ">Datos anuales</div>", t, "títulos de las columnas del año", 2)
    t = sub(r"\[\[xtools:adminstats/es\.wikipedia\.org\|ver todo\]\]", "&nbsp;", t,
            "enlace de xtools de la 2.ª columna", 1)
    t = sub(r"\[\[(Wikipedia:Bibliotecarios/Estadísticas de ediciones administrativas manuales)\|ver todo\]\]",
            lambda m: "[[" + m.group(1) + "/Archivo/" + str(año) + "|ver todo]]", t,
            "enlace de ediciones manuales", 1)

    # 8) Título: "| Archivo" en gris al final del título (antes del año)
    t = sub(r'(<span style="font-size: 16px; font-weight: bold; color: #2d3748;">Panel de control de los bibliotecarios.*?)(</span>)(?=\s*<span style="font-size: 12px)',
            lambda m: m.group(1) + ' <span style="color: #bbbbbb"><small>|</small></span> <span style="color: ' + GRIS_ARCHIVO + '">Archivo</span>' + m.group(2),
            t, "título del panel (| Archivo)", 1, re.S)

    # Comprobación final: lo que no debería quedar
    for patrón, qué in ((r"\{\{\s*CURRENT(?:YEAR|MONTH2|DAY2)", "queda algún {{CURRENT...}}"),
                        (r"\{\{\s*/", "queda alguna plantilla {{/..."),
                        (r"#1d8cf8", "queda algún azul #1d8cf8"),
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