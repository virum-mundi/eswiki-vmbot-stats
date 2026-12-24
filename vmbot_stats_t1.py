#-----------------------------------------------------------------------------------------------------------------------------------------#
# SCRIPT PRINCIPAL de actualización de EDICIONES SYSOP MANUALES: [[WP:Bibliotecarios/Estadísticas de ediciones administrativas manuales]] #
#-----------------------------------------------------------------------------------------------------------------------------------------#
import pywikibot
from pywikibot import pagegenerators
import wikitextparser as wtp
import re
import sys
from datetime import datetime, timezone, timedelta
import vmbot_stats_t1_crawl as cc
import vmbot_stats_t1_diffs as dh
import vmbot_stats_t1_sysop as so
import vmbot_stats_t1_archv as ar
import vmbot_stats_t1_medit as mo  # para ahorrar recursos, en esta vesrsión incluyo la auditoría mensual como parte del proceso proncipal; ya no directamente en yml.
import vmbot_stats_datalog as lg
import vmbot_stats_fixer as fx
import vmbot_stats_t1_utalk as ud
import vmbot_stats_panel as pn
from vmbot_stats_config import (TABLA_STATS, PAGINA_VEC, LOG_CIERRES, CATEGORIA_CDB, CATEGORIA_CAB, PREFIJO_CDB, PREFIJO_CAB, CAT_PRUEBA, CATEGORIA_REG, RUTA_BASE_TAB, SECCIONES_TAB, BOT_TAB, BOT_VEC, BOT_VEC_R, LOG_TOTALES, ALMACEN, ALMACEN_DSB, ALMACEN_CDB)

site = pywikibot.Site('es', 'wikipedia')
ahora = datetime.now(timezone.utc)
año_actual = str(ahora.year)
año_previo = str(ahora.year - 1)
mes_actual = str(ahora.month)
fecha_str = ahora.strftime("%d-%m %H:%M")
HASTA_MINUTO = ahora.replace(second=0, microsecond=0)   # las ediciones de los bots archivadores se leen hasta el inicio de este minuto (sin incluirlo); la próxima ejecución parte de él
PAG_TABLA = pywikibot.Page(site, TABLA_STATS)   # UNA sola lectura de la tabla por ejecución: todas las funciones usan su texto en caché (antes eran 4 lecturas idénticas)

# Añadir todo esto luego a la página del bot:
# Ahorro de consultas a Wikimedia: el bot corre cada 5 minutos, pero las tareas lentas se hacen UNA vez al día: primera pasada después de HORA_LENTA_UTC.
# La marca de la franja (AAAAMMDDHH, UTC) se guarda en datalog al terminar bien.
# Ssi una ejecución se salta, la ventana de lectura la siguiente vez se cubre todo lo pendiente (la ventana va desde la /Fechas hasta ahora).
# Si el archivador del TAB pasara más de una hora más tarde, sus ediciones se contarían al día siguiente.
# Con --forzar-tab o --forzar-lentas (spbre todo para pruebas por cmd), las ediciones lentas se hacen en cualquier pasada y no se toca la marca.
HORA_LENTA_UTC = 2
BLOQUE_LENTAS = "Ejecución TAB y VEC"
FORZAR_LENTAS = "--forzar-tab" in sys.argv or "--forzar-lentas" in sys.argv

def franja_lenta(ahora):
    """ Inicio (UTC) de la franja diaria vigente: HORA_LENTA_UTC de hoy, o la de ayer si todavía no se ha llegado a esa hora. """
    inicio = ahora.replace(hour=HORA_LENTA_UTC, minute=0, second=0, microsecond=0)
    return inicio if ahora >= inicio else inicio - timedelta(days=1)

def toca_lentas(texto_control, ahora):
    """ True si todavía no se han hecho las tareas lentas en la franja vigente (o si no hay marca: primera vez). """
    if FORZAR_LENTAS:
        return True
    marcas = [m for m in cc.leer_viñetas(texto_control, BLOQUE_LENTAS, "") if re.fullmatch(r"\d{10}", m)]
    if not marcas:
        return True
    return franja_lenta(ahora) > datetime.strptime(max(marcas), "%Y%m%d%H").replace(tzinfo=timezone.utc)

def guardar_marca_lentas(site, ahora):
    """Anota la franja actual en el bloque de backlog (se vuelve a leer la página para no pisar lo que haya cambiado entretanto)."""
    pág = pywikibot.Page(site, LOG_CIERRES)
    try:
        texto = pág.get(force=True)
    except pywikibot.exceptions.NoPageError:
        texto = ""
    nuevo = cc.poner_viñetas(texto, BLOQUE_LENTAS, [franja_lenta(ahora).strftime("%Y%m%d%H")])
    if nuevo is None:
        return
    pág.text = nuevo
    pág.save(summary="Bot: Actualizando marca de las tareas de ejecución diaria única.", minor=True)

# Añadir luego a documentación en la página del bot:
# Resoluciones (parámetro 3 de {{desbloqueo revisado}}) con plantilla propia en el almacén: {{/datos|…|resolución|n}}. Son las de ALMACEN_DSB (config).
# se comparan sin distinguir mayúsculas, pero EXACTAS: sin quitar tildes ("exencion" no es "exención") ni signos. Cualquier otro valor no vacío se cuenta en "misc".
# Los códigos de CDB (parámetro 9 de {{ActualCDB}}, texto libre) solo suman en las plantillas de ALMACEN_CDB (config); cualquier otro va a "otros".
# Así un código mal escrito (por ejemplo "archivo", que es de desbloqueos) nunca suma en la plantilla de otro proceso.

def clave_resolución(valor):
    """Parámetro 3 de {{desbloqueo revisado}} -> clave de /datos: una de ALMACEN_DSB, "misc" si es otra cosa, "" si está vacío."""
    v = (valor or "").strip().lower()
    return v if v in ALMACEN_DSB or not v else "misc"

def destino_cdb(código, claves_datos):
    """ Código (parámetro 9 de {{ActualCDB}}) -> (clave de /datos, nº de parámetro, parte). parte = None (número plano) o 0 / 1 (valor a+b).
        BORRAR y BORRARX comparten la plantilla "borrar" (parámetro 3, formato a+b): BORRAR a la izquierda y BORRARX a la derecha.
        Otro código de ALMACEN_CDB con /datos propia -> esa, parámetro 3. Cualquier otro -> "otros". """
    k = (código or "").strip().upper()
    if k == "BORRARX":
        return ("borrar", 3, 1)
    if k == "BORRAR":
        return ("borrar", 3, 0)
    if k in ALMACEN_CDB and k.lower() in claves_datos:
        return (k.lower(), 3, None)
    return ("otros", 3, None)

def obtener_año_tabla():
    txt_t = PAG_TABLA.text
    parsed_tabla = wtp.parse(txt_t)
    año_tab = str(datetime.now(timezone.utc).year)
    for tm in parsed_tabla.templates:
        if tm.name.strip() == "/Actual" or tm.name.strip().endswith("/Actual"):
            if tm.arguments:
                año_tab = tm.arguments[0].value.strip()
                break
    return año_tab

def convertir_fecha_tabla_a_timestamp(val_fecha_tabla, año_tab):
    m = re.search(r'(\d{2})-(\d{2})\s+(\d{2}):(\d{2})', val_fecha_tabla or "")
    if not m:
        return None
    día, mes, hora, minuto = map(int, m.groups())
    try:
        ts = datetime(int(año_tab), mes, día, hora, minuto, tzinfo=timezone.utc)
    except ValueError:
        return None
    if ts > ahora:  # fecha del año anterior: tras el cambio de año, /Fechas conserva las viejas
        try:
            ts = ts.replace(year=ts.year - 1)
        except ValueError:
            return None
    return ts

def leer_fechas_tabla(año_tab):
    parsed = wtp.parse(PAG_TABLA.text)
    fechas = {}
    for t in parsed.templates:
        if t.name.strip().endswith("/Fechas"):
            for a in t.arguments:
                fechas[a.name.strip()] = convertir_fecha_tabla_a_timestamp(a.value, año_tab)
            break
    return fechas

def título_tab(sufijo):
    return f"{RUTA_BASE_TAB}{sufijo}/Actual"

def analizar_tablón(site, RUTA_BASE_TAB, SECCIONES_TAB, fechas, totales_prev=None):
    totales_bibliotecarios = {}
    for sufijo, col_sysop in SECCIONES_TAB.items():
        contador = lambda antes, después, rec: dh.contar_hilos_borrados(site, antes, después, col_sysop, totales_bibliotecarios, rec, int(año_actual), totales_prev)
        dh.analizar_ediciones_bot(site, título_tab(sufijo), col_sysop, fechas.get(col_sysop), contador, BOT_TAB, hasta=HASTA_MINUTO)
    return totales_bibliotecarios

def analizar_vandalismo(site, PAGINA_VEC, fechas, totales_prev=None):
    totales_vec = {}
    contador = lambda antes, después, rec: dh.contar_acciones_vec(site, antes, después, totales_vec, rec, int(año_actual), totales_prev)
    dh.analizar_ediciones_bot(site, PAGINA_VEC, "VECRESP", fechas.get("VECRESP"), contador, BOT_VEC, tope=2000, filtro_comentario=BOT_VEC_R, hasta=HASTA_MINUTO)
    return totales_vec    

_datalog_cerrado = False

def cerrar_datalog(puntos_log, fuentes_vivas, archivados, solo_panel=False, completo=True):
    """ Pasos 6 y 7. Auditoría mensual y luego, con la página datalog en memoria: bloques firmas y cierres (log) -> panel -> UN solo guardado.
        solo_panel=True (el recuento no pudo correr): se omiten la auditoría y el log, y el panel sigue funcionando.
        completo=False (pasadas rápidas, sin TAB ni VEC): sin auditoría y sin leer lo shilos vivos (el bloque firmas no se toca, porque se recalcula entero y solo
        cuadra con lo archivado en las pasadas que cuentan TAB y VEC); los puntos de la pasada (desbloqueos, CDB, CAB) SÍ se suman al bloque cierres, así no se pierden
        los de las pasadas intermedias. El panel sigue funcionando. """
    global _datalog_cerrado
    _datalog_cerrado = True
    if not solo_panel and completo:
        print("\n__________________________| PASO 6: AUDITORÍA MENSUAL |__________________________\n")
        try:
            mo.main()
        except Exception as e:
            print(f"Error en la auditoría mensual: {e}")
    print("\n__________________________| PASO 7: DATALOG Y PANEL |__________________________\n")
    vivos = None if (solo_panel or not completo) else lg.preparar_registro(site, ahora, fuentes_vivas)     # lo lento, antes de leer la página
    try:
        original = pywikibot.Page(site, LOG_TOTALES).get(force=True)
    except Exception as e:
        print(f"No se pudo leer el datalog ({e}). No se actualizan ni el registro ni el panel en esta ejecución.")
        if not solo_panel:
            print(f"PUNTOS PENDIENTES para cierres (añadir a mano): {puntos_log}")
        return
    texto = original
    if not solo_panel:
        try:
            texto = lg.aplicar_registro(site, texto, ahora, puntos_log, vivos, archivados=archivados)
        except Exception as e:
            print(f"Error al actualizar el registro de {lg.DIAS} días: {e}")
    try:
        pn.LEÍDAS.update(lg.TEXTOS_VIVOS)             # VEC ya leído al calcular los hilos vivos: el panel no lo vuelve a pedir
        try:
            pn.LEÍDAS[TABLA_STATS] = PAG_TABLA.text    # la tabla (con lo que se hay guardado en esta ejecución): el panel no la vuelve a pedir
        except Exception:
            pass
        texto = pn.ejecutar(texto)
    except Exception as e:
        print(f"Error en el panel: {e}")
    x = lg.contar_cambios(original, texto, "30d-botones")
    y = lg.contar_cambios(original, texto, "30d-manuales:firmas", "30d-manuales:cierres")
    resumen = lg.resumen_marcas(x, y)
    if lg.guardar_datalog(site, LOG_TOTALES, original, texto, resumen) is False and not solo_panel:
        print(f"PUNTOS PENDIENTES para cierres (añadir a mano): {puntos_log}")

def iniciar_repaso_estadístico():
    año_tab = obtener_año_tabla()
    if año_tab != año_actual:
        print("!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!")
        print(f"AVISO: El año actual ({año_actual}) no coincide con el año de la plantilla ({año_tab}).")
        print(f"El bot pausará hasta que se hayan ejecutado las instrucciones en la página de estadísticas.")
        print("EJECUCIÓN ABORTADA.")
        print("!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!")
        cerrar_datalog({}, [], {}, solo_panel=True)    # el panel sigue funcionando
        return
    print(f"\n===========================================================================")
    print(f"                      VMBot-Stats para acciones admin                      ")
    print(f"===========================================================================\n")
    # Añdir luego a documentación:
    # Año de cada desbloqueo = el de su marca (parámetro 5 de {{desbloqueo revisado}}, AAAAMMDDHHMMSS). Cuenta el año de la plantilla {{/Actual|AAAA|...}} de la tabla
    # (el bot ya abortó arriba si no coincide con el año del reloj) y el inmediatamente anterior (cierres que el bot procesa ya en el año nuevo):
    # Sus puntos van a la tabla archivada. Cualquier otro año se ignora por completo (no se suma ni se traslada al archivo).
    año_desb = año_tab
    año_desb_prev = str(int(año_tab) - 1)
    fechas_tab = leer_fechas_tabla(año_tab)      # (se usa más abajo en los pasos 4 y 5)
    t_ccdb_reg, t_ecdb_reg, t_ccab_reg = {}, {}, {}
    p_ccdb, p_ecdb, p_ccab = {}, {}, {}      # puntos del año anterior (van a la tabla archivada)
    t_param_tab_prev, t_vec_prev = {}, {}

    recuentos_almacén = {}      # resolución -> n (desbloqueos, paso 3)
    códigos_cdb = {}            # código del parámetro 9 de {{ActualCDB}} -> n (CDB, paso 1)
    t_param_tab, t_ecdbt_tab, t_vecresp = {}, {}, {}      # TAB y VEC (pasos 4 y 5): vacíos si esta pasada no los hace

    control = cc.PáginaControl(site, LOG_CIERRES)
    lentas = toca_lentas(control.texto, ahora)      # pasos 4 y 5 (TAB y VEC): una vez al día
    print(f"\n______________________________| PASO 1: CDB |______________________________")
    print(f"\nBuscando CdB recién cerradas en la categoría consultas...\n")
    cc.barrido_categoría(site, CATEGORIA_CDB, control, "CdB en curso", PREFIJO_CDB, "CierreCDB", t_ccdb_reg, t_ecdb_reg,
                         año_actual=int(año_actual), totales_prev=p_ccdb, ediciones_prev=p_ecdb, códigos_almacén=códigos_cdb)

    print(f"\n______________________________| PASO 2: CAB |______________________________")
    print(f"\nBuscando CAB recién cerradas en la categoría votaciones...\n")
    cc.barrido_categoría(site, CATEGORIA_CAB, control, "CAB abiertas", PREFIJO_CAB, "TESCierreCAB", t_ccab_reg, año_actual=int(año_actual), totales_prev=p_ccab)
    control.guardar()

    print(f"\n_____________________________| PASO 3: DSBLQ |_____________________________")
    print(f"\nEjecutando barrido de desbloqueos resueltos (registro del filtro antiabusos)...\n")
    # SOLO LECTURA: no se modifica ninguna página de usuario.
    # Cada plantilla {{desbloqueo revisado}} con marca (parámetro 5) en la ventana [marca, HASTA_MINUTO) suma un punto a su sysop (parámetro 4);
    # si una misma página tiene varias, se suman TODAS.
    # Hay dos marcas, una por página que se escribe (tabla: /Fechas DESBLOQ; almacén: <!--Fecha-->): ver vmbot_stats_t1_utalk.py.
    fecha_desb = fechas_tab.get("DESBLOQ")
    desde_tabla = fecha_desb.strftime(ud.FORMATO) if fecha_desb else None
    desde_almacén = ud.leer_marca_almacén(pywikibot.Page(site, ALMACEN).text)
    if desde_tabla is None:
        print("-> AVISO: DESBLOQ sin fecha válida en /Fechas; los desbloqueos no se suman en la tabla.")
    if desde_almacén is None:
        print("-> AVISO: falta la marca <!--Fecha--AAAAMMDDHHMMSS--> en el almacén; los desbloqueos no se suman allí.")
    hasta = HASTA_MINUTO.strftime(ud.FORMATO)
    t_desb_reg, p_desb, recuentos_almacén = ud.contar_desbloqueos(site, desde_tabla, desde_almacén, hasta, (año_desb, año_desb_prev), so.normalizar, clave_resolución)
    hubo_desb = bool(t_desb_reg or p_desb or recuentos_almacén)
    if not hubo_desb: print("-> Sin cambios.")

    print("\n_____________________________| PASO X: FECHAS CDB |_____________________________")
    print("\nPasando la fecha de {{admin|f=}} a {{ActualCDB}} en las consultas de prueba...\n")
    try:
        fx.fechar_consultas_prueba(site, CAT_PRUEBA, PREFIJO_CDB)
    except Exception as e:
        print(f"Error en el paso X: {e}")

    if lentas:
        print(f"\n______________________________| PASO 4: TAB |______________________________")
        print(f"\nComparando historiales en el TAB...\n")
        t_param_tab = analizar_tablón(site, RUTA_BASE_TAB, SECCIONES_TAB, fechas_tab, t_param_tab_prev)
        t_ecdbt_tab = t_param_tab.pop("TABEDIT", {})

        print(f"\n______________________________| PASO 5: VEC |______________________________")
        print(f"\nComparando historiales en VEC...\n")
        t_vecresp = analizar_vandalismo(site, PAGINA_VEC, fechas_tab, t_vec_prev)
    
    else:
        print(f"\n-> TAB y VEC (pasos 4 y 5): se hacen una vez al día y ya se hicieron en la franja de las {franja_lenta(ahora):%d-%m %H:%M} UTC. Se omiten en esta pasada.\n")

    print(f"\n______________________________| PASO  FINAL |______________________________")
    print(f"\nCalculando los totales en la TES...")
    p_tab = PAG_TABLA
    txt_t = p_tab.text

    # Firmas con un nombre antiguo (usuarios renombrados): sus puntos pasan al nombre actual
    so.trasladar_renombrados(site, [t_desb_reg, t_ccdb_reg, t_ecdb_reg, t_ccab_reg, t_ecdbt_tab, t_vecresp, *t_param_tab.values()])

    # Comprobando: Usuarios sumados en esta ejecución que no tienen fila en la tabla
    usuarios_con_puntos = set(t_desb_reg) | set(t_ccdb_reg) | set(t_ecdb_reg) | set(t_ccab_reg) | set(t_ecdbt_tab) | set(t_vecresp)
    for u_dict in t_param_tab.values():
        usuarios_con_puntos |= set(u_dict)
    en_tabla = so.nombres_en_tabla(txt_t)
    fusiones = []
    nuevos = []
    for usr in sorted(usuarios_con_puntos, key=so.clave_orden):
        if so.normalizar(usr) not in en_tabla and so.es_sysop(site, usr):
            print(f"-> Nuevo bibliotecario detectado: [{usr}]. Se añade a la tabla.")
            nuevos.append(usr)
            txt_t = so.añadir_sysop_a_tabla(txt_t, usr)
            en_tabla.add(so.normalizar(usr))
            # Si es un cambio de nombre, se fusiona la fila antigua (que ya no existe) en la nueva
            txt_t, antiguo = so.absorber_nombre_antiguo(site, txt_t, usr)
            if antiguo:
                print(f"-> Fila de [{antiguo}] fusionada en [{so.normalizar(usr)}] (cambio de nombre).")
                en_tabla.discard(antiguo)
                fusiones.append(antiguo)
    # Filas de usuarios que ya no son bibliotecarios: se les añade |stat=$ex (una consulta por lote; si ya tienen "stat", no se tocan)
    txt_t, marcados = so.marcar_exsysops(site, txt_t)
    for nom in marcados:
        print(f"-> [{nom}] ya no es bibliotecario: se añade |stat={so.MARCA_EX} a su fila.")
    if txt_t != p_tab.text:        # si se ha añadido al mnos una fila nueva o se ha marcado a algún exbibliotecario
        try:
            partes = []
            if nuevos: partes.append("Nuevo bibliotecario detectado" + (" (cambio de nombre fusionado)" if fusiones else ""))
            if marcados: partes.append("1 exbibliotecario marcado" if len(marcados) == 1 else f"{len(marcados)} exbibliotecarios marcados")
            p_tab.text = txt_t
            p_tab.save(summary="Bot: " + " y ".join(partes) + ". Tabla actualizada.", minor=not nuevos)
            print("-> Tabla guardada (nuevo bibliotecario y/o exbibliotecarios marcados).")
        except Exception as e:
            print(f"Error al guardar los cambios de bibliotecarios: {e}")

    # Puntos del año anterior (columna -> {usuario: n}); se trasladan a la tabla archivada tras guardar la actual
    puntos_prev = {"DESBLOQ": p_desb, "CDBCERR": p_ccdb, "CDBEDIT": p_ecdb, "CABTERM": p_ccab, "VECRESP": t_vec_prev}
    puntos_prev.update(t_param_tab_prev)
    puntos_prev = {c: d for c, d in puntos_prev.items() if d}

    parsed_tabla = wtp.parse(txt_t); cambio_global_tabla = False; total_acciones_acumuladas = 0; b_afectados_global = set()
    for t in parsed_tabla.templates:
        if t.name.strip().endswith("/Sysop") or t.name.strip() == "/Sysop":
            usr = ""; dict_v = {}
            for a in t.arguments:
                n = a.name.strip(); v = a.value.strip(); dict_v[n] = v
                if n == "1": usr = v
            if not usr: continue
            v_desb = int(dict_v.get("DESBLOQ", 0)) if dict_v.get("DESBLOQ", "").isdigit() else 0
            v_ccdb = int(dict_v.get("CDBCERR", 0)) if dict_v.get("CDBCERR", "").isdigit() else 0
            v_ecdb = int(dict_v.get("CDBEDIT", 0)) if dict_v.get("CDBEDIT", "").isdigit() else 0
            v_ccab = int(dict_v.get("CABTERM", 0)) if dict_v.get("CABTERM", "").isdigit() else 0
            v_misc = int(dict_v.get("TABMISC", 0)) if dict_v.get("TABMISC", "").isdigit() else 0
            v_ccvp = int(dict_v.get("TABCCVP", 0)) if dict_v.get("TABCCVP", "").isdigit() else 0
            v_etqt = int(dict_v.get("TABETQT", 0)) if dict_v.get("TABETQT", "").isdigit() else 0
            v_g3rr = int(dict_v.get("TABG3RR", 0)) if dict_v.get("TABG3RR", "").isdigit() else 0
            v_ocul = int(dict_v.get("TABOCUL", 0)) if dict_v.get("TABOCUL", "").isdigit() else 0
            v_prot = int(dict_v.get("TABPROT", 0)) if dict_v.get("TABPROT", "").isdigit() else 0
            v_rest = int(dict_v.get("TABREST", 0)) if dict_v.get("TABREST", "").isdigit() else 0
            v_ncdb = int(dict_v.get("TABNCDB", 0)) if dict_v.get("TABNCDB", "").isdigit() else 0
            v_fuhs = int(dict_v.get("TABFUTR", 0)) if dict_v.get("TABFUTR", "").isdigit() else 0
            v_flag = int(dict_v.get("TABFLAG", 0)) if dict_v.get("TABFLAG", "").isdigit() else 0
            v_rvec = int(dict_v.get("VECRESP", 0)) if dict_v.get("VECRESP", "").isdigit() else 0
            v_tcdb = int(dict_v.get("CDBTODO", 0)) if dict_v.get("CDBTODO", "").isdigit() else 0
            v_etab = int(dict_v.get("TABEDIT", 0)) if dict_v.get("TABEDIT", "").isdigit() else 0
            v_tab2 = so.suma_valor(dict_v.get(so.COLUMNA_VBETA, ""))      # V02BETA (a+b) lo escribe vbeta; aquí solo suma en TOTAL
            v_str = str(t); n_str = v_str; fila_cambio = False; acciones_esta_fila = 0
            if usr in t_desb_reg: v_desb += t_desb_reg[usr]; acciones_esta_fila += t_desb_reg[usr]; fila_cambio = True; n_str = re.sub(r'(\|\s*DESBLOQ\s*=\s*)([^\s|}]*)', rf'\g<1>{v_desb}', n_str) if "DESBLOQ" in n_str else n_str.replace("}}", f"|DESBLOQ = {v_desb}}}")
            if usr in t_ccdb_reg: v_ccdb += t_ccdb_reg[usr]; acciones_esta_fila += t_ccdb_reg[usr]; fila_cambio = True; n_str = re.sub(r'(\|\s*CDBCERR\s*=\s*)([^\s|}]*)', rf'\g<1>{v_ccdb}', n_str) if "CDBCERR" in n_str else n_str.replace("}}", f"|CDBCERR = {v_ccdb}}}")
            if usr in t_ecdb_reg: v_ecdb += t_ecdb_reg[usr]; acciones_esta_fila += t_ecdb_reg[usr]; fila_cambio = True; n_str = re.sub(r'(\|\s*CDBEDIT\s*=\s*)([^\s|}]*)', rf'\g<1>{v_ecdb}', n_str) if "CDBEDIT" in n_str else n_str.replace("}}", f"|CDBEDIT = {v_ecdb}}}")
            if usr in t_ccab_reg: v_ccab += t_ccab_reg[usr]; acciones_esta_fila += t_ccab_reg[usr]; fila_cambio = True; n_str = re.sub(r'(\|\s*CABTERM\s*=\s*)([^\s|}]*)', rf'\g<1>{v_ccab}', n_str) if "CABTERM" in n_str else n_str.replace("}}", f"|CABTERM = {v_ccab}}}")
            for col, u_dict in t_param_tab.items():
                if usr in u_dict:
                    sumar = u_dict[usr]; acciones_esta_fila += sumar; fila_cambio = True
                    if col == "TABMISC": v_misc += sumar; v_act_num = v_misc
                    elif col == "TABCCVP": v_ccvp += sumar; v_act_num = v_ccvp
                    elif col == "TABETQT": v_etqt += sumar; v_act_num = v_etqt
                    elif col == "TABG3RR": v_g3rr += sumar; v_act_num = v_g3rr
                    elif col == "TABOCUL": v_ocul += sumar; v_act_num = v_ocul
                    elif col == "TABPROT": v_prot += sumar; v_act_num = v_prot
                    elif col == "TABREST": v_rest += sumar; v_act_num = v_rest
                    elif col == "TABNCDB": v_ncdb += sumar; v_act_num = v_ncdb
                    elif col == "TABFUTR": v_fuhs += sumar; v_act_num = v_fuhs
                    elif col == "TABFLAG": v_flag += sumar; v_act_num = v_flag
                    n_str = re.sub(r'(\|\s*' + col + r'\s*=\s*)([^\s|}]*)', rf'\g<1>{v_act_num}', n_str) if col in n_str else n_str.replace("}}", f"|{col} = {v_act_num}}}")
            if usr in t_ecdbt_tab: v_etab += t_ecdbt_tab[usr]; acciones_esta_fila += t_ecdbt_tab[usr]; fila_cambio = True; n_str = re.sub(r'(\|\s*TABEDIT\s*=\s*)([^\s|}]*)', rf'\g<1>{v_etab}', n_str) if "TABEDIT" in n_str else n_str.replace("}}", f"|TABEDIT = {v_etab}}}")
            if usr in t_vecresp: v_rvec += t_vecresp[usr]; acciones_esta_fila += t_vecresp[usr]; fila_cambio = True; n_str = re.sub(r'(\|\s*VECRESP\s*=\s*)([^\s|}]*)', rf'\g<1>{v_rvec}', n_str) if "VECRESP" in str(t) else str(t).replace("}}", f"|VECRESP = {v_rvec}}}")
            if fila_cambio:
                b_afectados_global.add(usr); total_acciones_acumuladas += acciones_esta_fila
                tot_global = v_misc + v_ccvp + v_etqt + v_g3rr + v_ocul + v_prot + v_rest + v_ncdb + v_fuhs + v_flag + v_rvec + v_tcdb + v_desb + v_tab2 + v_ccab + v_ccdb + v_ecdb + v_etab
                n_str = re.sub(r'(\|\s*TOTAL\s*=\s*)([^\s|}]*)', rf'\g<1>{tot_global}', n_str) if "TOTAL" in n_str else n_str.replace("}}", f"|TOTAL = {tot_global}}}")
                txt_t = txt_t.replace(v_str, n_str); cambio_global_tabla = True
                print(f"Sysop: {usr} -> Contadores actualizados; nuevo total: {tot_global}")
    if cambio_global_tabla or puntos_prev:
        for t in parsed_tabla.templates:
            if t.name.strip().endswith("/Fechas") or t.name.strip() == "/Fechas":
                v_str_f = str(t); n_str_f = v_str_f
                if t_desb_reg or p_desb: n_str_f = re.sub(r'(\|\s*DESBLOQ\s*=\s*)([^|}]*)', rf'\g<1>{fecha_str}', n_str_f)
                if t_ccdb_reg: n_str_f = re.sub(r'(\|\s*CDBCERR\s*=\s*)([^|}]*)', rf'\g<1>{fecha_str}', n_str_f)
                if t_ecdb_reg: n_str_f = re.sub(r'(\|\s*CDBEDIT\s*=\s*)([^|}]*)', rf'\g<1>{fecha_str}', n_str_f)
                if t_ccab_reg: n_str_f = re.sub(r'(\|\s*CABTERM\s*=\s*)([^|}]*)', rf'\g<1>{fecha_str}', n_str_f)
                if t_ecdbt_tab: n_str_f = re.sub(r'(\|\s*TABEDIT\s*=\s*)([^|}]*)', rf'\g<1>{fecha_str}', n_str_f)
                if t_vecresp: n_str_f = re.sub(r'(\|\s*VECRESP\s*=\s*)([^|}]*)', rf'\g<1>{fecha_str}', n_str_f)
                for col in t_param_tab.keys(): n_str_f = re.sub(r'(\|\s*' + re.escape(col) + r'\s*=\s*)([^|}]*)', rf'\g<1>{fecha_str}', n_str_f)
                for col in puntos_prev: n_str_f = re.sub(r'(\|\s*' + re.escape(col) + r'\s*=\s*)([^|}]*)', rf'\g<1>{fecha_str}', n_str_f)
                txt_t = txt_t.replace(v_str_f, n_str_f)
    guardado_ok = False
    if cambio_global_tabla or puntos_prev:
        try:
            n_b = len(b_afectados_global)
            txt_cont = "1 acción" if total_acciones_acumuladas == 1 else f"{total_acciones_acumuladas} acciones"
            txt_bib = "1 bibliotecario" if n_b == 1 else f"{n_b} bibliotecarios"
            resumen = f"Bot: Actualizando {txt_cont} para {txt_bib}." if total_acciones_acumuladas else "Bot: Actualizando fechas de control."
            p_tab.text = txt_t; p_tab.save(summary=resumen, minor=True)
            guardado_ok = True
            print(f"\nTABLA ACTUALIZADA\n->Resumen:\"{resumen}\"")
        except Exception as e: print(f"Error: {e}")
    else: print("\n-> Los totales ya están al día.")

    # ALMACÉN DE DATOS ({{/datos|etiqueta|clave|n}} en ALMACEN): desbloqueos (paso 3, por resolución) y CDB (paso 1, por código de {{ActualCDB}}).
    # UN SOLO guardado por ejecución, DESPUÉS de guardar la tabla y solo si se guardó (los códigos de CDB no tienen marca propia: si la tabla fallara se sumarían dos veces).
    # Los desbloques llevan su marca en el propio almacén (<!--Fecha-->), que avanza en la misma edición que sus contadores: nunca se cuentan dos veces.
    # (TAB2 y VEC2 los anota vbeta, en su propio script).
    if (recuentos_almacén or códigos_cdb) and guardado_ok:
        print(f"\n-> Actualizando datos en el almacén del bot...")
        pag_almacén = pywikibot.Page(site, ALMACEN)
        texto_almacén = pag_almacén.text          # primero el texto (una página inexistente da ""): así exists() ya no hace otra consulta
        if recuentos_almacén and ud.leer_marca_almacén(texto_almacén) != desde_almacén:
            print("-> AVISO: la marca del almacén cambió durante la ejecución; los desbloqueos no se suman al almacén esta vez.")
            recuentos_almacén = {}
        if pag_almacén.exists():
            parsed_almacén = wtp.parse(texto_almacén)
            por_clave = {}                                  # clave (parámetro 2 en minúsculas) -> plantilla /datos (la primera)
            for t_alm in parsed_almacén.templates:
                if t_alm.name.strip().lower().endswith("/datos"):
                    p2_val = t_alm.get_arg("2").value.strip().lower() if t_alm.get_arg("2") else ""
                    if not p2_val and len(t_alm.arguments) >= 2:
                        p2_val = t_alm.arguments[1].value.strip().lower()
                    if p2_val:
                        por_clave.setdefault(p2_val, t_alm)

            incrementos = {}                                # (clave, nº de parámetro, parte) -> n
            for clave, n in recuentos_almacén.items():
                incrementos[(clave, 3, None)] = incrementos.get((clave, 3, None), 0) + n
            for cód, n in códigos_cdb.items():
                k = cód.strip().upper()
                if k and k not in ALMACEN_CDB and k != "BORRARX":
                    print(f"   -> [Almacén] AVISO: el código de CDB «{cód}» no está en ALMACEN_CDB: {n} consulta(s) se cuentan en «otros».")
                destino = destino_cdb(cód, por_clave)
                incrementos[destino] = incrementos.get(destino, 0) + n

            hubo_cambio_almacén = False
            for (clave, npar, parte), n in incrementos.items():
                t_alm = por_clave.get(clave)
                if t_alm is None:
                    print(f"   -> [Almacén] No hay plantilla /datos para «{clave}» (parámetro {npar}): {n} sin sumar.")
                    continue
                arg = t_alm.get_arg(str(npar))              # {{/datos|etiqueta|clave|contador}}; en "borrar" el contador es a+b (BORRAR+BORRARX)
                nuevo_alm, antes_alm = so.sumar_a_valor(arg.value.strip() if arg else "", n, parte)
                t_alm.set_arg(str(npar), nuevo_alm)
                parte_txt = "" if parte is None else (" (BORRARX)" if parte else " (BORRAR)")
                print(f"   -> [Almacén] {clave}{parte_txt}: {antes_alm} + {n} -> {nuevo_alm}")
                hubo_cambio_almacén = True

            if hubo_cambio_almacén:
                pag_almacén.text = str(parsed_almacén)
                if recuentos_almacén:                      # la marca avanza en la MISMA edición que los contadores
                    pag_almacén.text = ud.poner_marca_almacén(pag_almacén.text, hasta)
                pag_almacén.save(summary="Bot: Datos actualizados en el almacén (desbloqueos y CDB).", minor=True)

    # Puntos del año anterior: solo si la tabla actual (y sus /Fechas) se ha guardado, para no contarlos dos veces
    if puntos_prev:
        if guardado_ok:
            print(f"\n-> Puntos del año {año_previo} detectados. Se trasladan a la tabla archivada...")
            try:
                if not ar.trasladar_al_archivo(site, TABLA_STATS, int(año_previo), puntos_prev):
                    print(f"PUNTOS PENDIENTES para Archivo/{año_previo} (añadir a mano): {puntos_prev}")
            except Exception as e:
                print(f"Error al actualizar la tabla archivada: {e}")
                print(f"PUNTOS PENDIENTES para Archivo/{año_previo} (añadir a mano): {puntos_prev}")
        else:
            print("-> No se traslada nada al archivo porque la tabla actual no se guardó; se reintentará en la próxima ejecución.")

    # Las tareas lentas (TAB y VEC) se dan por hechas en esta franja solo si la tabla se ha guardado (o no había nada que guardar); si falla, la pasada siguiente las repite.
    if lentas and not FORZAR_LENTAS and (guardado_ok or not (cambio_global_tabla or puntos_prev)):
        try:
            guardar_marca_lentas(site, ahora)
        except Exception as e:
            print(f"-> ERROR al guardar la marca de las tareas lentas: {e}. Se repetirán en la próxima pasada.")

    # Registro de 30 días (página datalog): puntos por fecha de los cinco tipos
    #  - CDB (cierre y {{Admin}}), CAB y desbloqueos: se fechan hoy (también los del año anterior)
    #  - TAB y VEC archivados: los que acaba de puntuar dh (fecha de firma). Solo si la tabla se ha guardado: si no, /Fechas no avanza y la próxima ejecución volvería a detectarlos.
    hoy = ahora.strftime("%Y%m%d")
    puntos_log = {}
    for d in (t_desb_reg, p_desb, t_ccdb_reg, p_ccdb, t_ecdb_reg, p_ecdb, t_ccab_reg, p_ccab):
        for usr, n in d.items():
            puntos_log.setdefault(usr, {})[hoy] = puntos_log.get(usr, {}).get(hoy, 0) + n
    if guardado_ok:
        for usr, días in dh.REGISTRO.items():
            for f, n in días.items():
                puntos_log.setdefault(usr, {})[f] = puntos_log.get(usr, {}).get(f, 0) + n
    # Hilos todavía vivos en el TAB y en VEC -> bloque firmas
    fuentes_vivas = [(título_tab(s), "tab") for s in SECCIONES_TAB] + [(PAGINA_VEC, "vec")]
    cerrar_datalog(puntos_log, fuentes_vivas, dh.REGISTRO if guardado_ok else {}, completo=lentas)    # auditoría y firmas solo en la pasada diaria (con TAB y VEC)
    print(f"")

def arranque_registro():
    """ Una sola vez, ANTES de las ejecuciones normales: rellena el bloque cierres con los puntos de TAB y VEC de los
        últimos 30 días que ya están archivados (hasta la fecha de /Fechas de cada columna; lo posterior lo cuenta el script principal).
        Uso:  python vmbot_stats1.py --arranque """
    fechas = leer_fechas_tabla(obtener_año_tabla())
    fuentes = [(título_tab(s), "tab", BOT_TAB, None, fechas.get(c)) for s, c in SECCIONES_TAB.items()]
    fuentes.append((PAGINA_VEC, "vec", BOT_VEC, BOT_VEC_R, fechas.get("VECRESP")))
    lg.arranque(site, LOG_TOTALES, ahora, fuentes)

if __name__ == "__main__":
    if "--arranque" in sys.argv:
        arranque_registro()
    else:
        try:
            iniciar_repaso_estadístico()
        except Exception:
            if not _datalog_cerrado:          # aunque el recuento falle, el panel sigue funcionando
                print("\n[ERROR] El recuento falló: se ejecuta solo el panel.")
                try:
                    cerrar_datalog({}, [], {}, solo_panel=True)
                except Exception as e:
                    print(f"Error en el panel: {e}")
            raise