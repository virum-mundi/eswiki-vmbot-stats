
# MOTOR RECUENTO DE DIFFS EN HISTORIALES - PASOS 4 (TAB) y 5 (VEC)
# Se comparan las entradas borradas en todas las ediciones de un bot archivador posteriores a las fechas de control.
# También contiene las reglas de puntuación de un hilo del tablón (puntuar_hilo), que usa la auditoría mensual.
# Solo cuentan como archivado las ediciones del bot archivador (en VEC, además, con el filtro de resumen). Ningún otro usuario ni bot
# modifica los hilos, así que cualquier otra desaparición de un hilo es una anomalía (la avisa la comprobación de log.py).

import re
import pywikibot
import wikitextparser as wtp
from datetime import datetime, timezone
from collections import Counter, defaultdict
import vmbot_stats_t1_sysop as so
import vmbot_stats_t1_archv as ar

def _utc(ts):
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)

#_________________________ Puntos de esta ejecución por fecha, para el registro de 30 días (datalog) _________________________
REGISTRO = {}       # {usuario: {AAAAMMDD: n}}; se llena al puntuar hilos y acciones; lo lee el script principal

def registrar(usr, fecha=None):
    """ Un punto para "usr" en la fecha de su firma (si no hay fecha, hoy). """
    día = (fecha or datetime.now(timezone.utc)).strftime("%Y%m%d")
    d = REGISTRO.setdefault(usr, {})
    d[día] = d.get(día, 0) + 1

#_________________________ Reglas de puntuación de un hilo del tablon _________________________
def puntuar_hilo(site, hilo, con_año=False, con_fecha=False):
    biblio_sección = None
    fecha_hilo = None          # fecha de la firma de la respuesta del bibliotecario
    biblios_tabedit_hilo = set()
    parsed_hilo = wtp.parse(hilo)

    template_admintab = None
    for t_wtp in parsed_hilo.templates:
        nom_plantilla = t_wtp.name.strip()
        if nom_plantilla and (nom_plantilla[0].upper() + nom_plantilla[1:] == "Admintab"):
            template_admintab = t_wtp
            break

    if template_admintab:
        p2_val = ""
        p3_val = ""
        for arg in template_admintab.arguments:
            arg_nom = arg.name.strip()
            if arg_nom == "2": p2_val = arg.value.strip()
            elif arg_nom == "3": p3_val = arg.value.strip()

        if p2_val:
            firmas_p2 = so.firmas_con_fecha(site, p2_val)
            if firmas_p2:
                biblio_sección, fecha_hilo = firmas_p2[-1]

        if p3_val:
            txt_p3_limpio = re.sub(r'<!--[\s\S]*?-->', '', p3_val).strip()
            firmas_p3 = so.es_firma(site, txt_p3_limpio)
            for f_p3 in firmas_p3:
                if f_p3 != biblio_sección:
                    biblios_tabedit_hilo.add(f_p3)
    else:
        match_resp_c = re.search(r';\s*Respuesta\s*:?\s*([\s\S]*)', hilo, re.IGNORECASE)
        if match_resp_c:
            txt_resp_limpio = re.sub(r'<!--[\s\S]*?-->', '', match_resp_c.group(1)).strip()
            firmas_resp = so.firmas_con_fecha(site, txt_resp_limpio)
            if firmas_resp:
                biblio_sección, fecha_hilo = firmas_resp[-1]

    for t_wtp in parsed_hilo.templates:
        nom_t_limpio = t_wtp.name.strip()
        if nom_t_limpio and (nom_t_limpio[0].upper() + nom_t_limpio[1:] == "Admin"):
            p1_adm = ""
            if t_wtp.get_arg("1"): p1_adm = t_wtp.get_arg("1").value.strip()
            elif t_wtp.arguments: p1_adm = t_wtp.arguments[0].value.strip()

            if p1_adm:
                u_adm = p1_adm.replace("_", " ").strip()
                if u_adm:
                    nom_adm = u_adm[0].upper() + u_adm[1:]
                    if nom_adm != biblio_sección:
                        biblios_tabedit_hilo.add(nom_adm)

    if con_fecha:
        return biblio_sección, biblios_tabedit_hilo, fecha_hilo
    if con_año:
        return biblio_sección, biblios_tabedit_hilo, (fecha_hilo.year if fecha_hilo else None)
    return biblio_sección, biblios_tabedit_hilo

def sumar_puntos_hilo(col_sysop, biblio_sección, biblios_tabedit_hilo, totales_bibliotecarios, recuentos_locales_tab):
    if biblio_sección:
        if col_sysop not in totales_bibliotecarios:
            totales_bibliotecarios[col_sysop] = {}
        totales_bibliotecarios[col_sysop][biblio_sección] = totales_bibliotecarios[col_sysop].get(biblio_sección, 0) + 1
        recuentos_locales_tab[biblio_sección] = recuentos_locales_tab.get(biblio_sección, 0) + 1

    for b_edit in biblios_tabedit_hilo:
        if "TABEDIT" not in totales_bibliotecarios:
            totales_bibliotecarios["TABEDIT"] = {}
        totales_bibliotecarios["TABEDIT"][b_edit] = totales_bibliotecarios["TABEDIT"].get(b_edit, 0) + 1
        recuentos_locales_tab[b_edit] = recuentos_locales_tab.get(b_edit, 0) + 1

#_________________________ TAB: hilos borrados entre dos versiones _________________________
def _hilos_por_título(txt):
    grupos = defaultdict(list)
    for h in re.split(r'(?m)^(?===+[^=]+==+\s*$)', txt):
        m = re.match(r'^(==+[^=]+==+)', h.strip())
        if m:
            grupos[m.group(1).strip()].append(h)
    return grupos

def hilos_desaparecidos(txt_antes, txt_después):
    """ Hilos de txt_antes que ya no están en txt_después. Se compara por título; solo cuando un título tenía varios hilos y alguno ha desaparecido, se mira el texo completo (incluida la ;Respuesta firmada, con fecha y hora) para saber cuál. """
    antes, después = _hilos_por_título(txt_antes), _hilos_por_título(txt_después)
    out = []
    for t, hs in antes.items():
        n = len(hs) - len(después.get(t, []))      # cuántos hilos con este título han desaparecido
        if n <= 0:
            continue
        if len(hs) == 1:                           # título único: basta el título
            out.append(hs[0]); continue
        quedan = Counter(h.strip() for h in después.get(t, []))
        for h in hs:
            if n == 0:
                break
            if quedan[h.strip()] > 0:
                quedan[h.strip()] -= 1             # este sigue en la página
            else:
                out.append(h); n -= 1
    return out

def contar_hilos_borrados(site, txt_antes, txt_después, col_sysop, totales_bibliotecarios, recuentos_locales_tab,
                         año_actual=None, totales_prev=None):
    for ha in hilos_desaparecidos(txt_antes, txt_después):
        biblio_sección, biblios_tabedit_hilo, fecha_hilo = puntuar_hilo(site, ha, con_fecha=True)
        año_hilo = fecha_hilo.year if fecha_hilo else None
        clase = ar.clasificar_año(año_hilo, año_actual, totales_prev is not None)
        if clase != "descartar" and fecha_hilo:   # registro de 30 días: cuenta tambien el año anterior; sin fecha de respuesta (param. 2) no cuenta
            for u in ([biblio_sección] if biblio_sección else []) + list(biblios_tabedit_hilo):
                registrar(u, fecha_hilo)
        if clase == "actual":
            sumar_puntos_hilo(col_sysop, biblio_sección, biblios_tabedit_hilo, totales_bibliotecarios, recuentos_locales_tab)
        elif clase == "previo":
            print(f" [hilo firmado en {año_hilo}: va a la tabla archivada]", end="")
            sumar_puntos_hilo(col_sysop, biblio_sección, biblios_tabedit_hilo, totales_prev, {})
        else:
            print(f" [hilo firmado en {año_hilo}: descartado]", end="")

#_________________________ VEC: bloques "Acción administrativa" _________________________
def bloques_acción_vec(texto):
    bloques = []
    for hilo in re.split(r'(?m)^(?==+[^=\n]+=+[ \t]*$)', texto):
        m = re.search(r'(?m)^\*\s*Acción administrativa', hilo)
        if m:
            bloques.append(hilo[m.start():].strip())
    return bloques

def contar_acciones_vec(site, txt_antes, txt_después, totales_vec, recuentos_locales_vec,
                        año_actual=None, totales_vec_prev=None):
    set_después = set(bloques_acción_vec(txt_después))

    for bloque in bloques_acción_vec(txt_antes):
        if bloque in set_después:
            continue
        firmas = so.firmas_con_fecha(site, bloque)
        if firmas:
            último_biblio, fecha_firma = firmas[-1]
            año_firma = fecha_firma.year
            clase = ar.clasificar_año(año_firma, año_actual, totales_vec_prev is not None)
            if clase != "descartar":      # registro de 30 días: cuenta también el año anterior
                registrar(último_biblio, fecha_firma)
            if clase == "actual":
                recuentos_locales_vec[último_biblio] = recuentos_locales_vec.get(último_biblio, 0) + 1
                totales_vec[último_biblio] = totales_vec.get(último_biblio, 0) + 1
            elif clase == "previo":
                print(f" [acción firmada en {año_firma}: va a la tabla archivada]", end="")
                totales_vec_prev[último_biblio] = totales_vec_prev.get(último_biblio, 0) + 1
            else:
                print(f" [acción firmada en {año_firma}: descartada]", end="")

#_________________________ Recorrido de las ediciones del bot archivador _________________________
def analizar_ediciones_bot(site, título_página, etiqueta, fecha, contador, usuario_bot, tope=500, filtro_comentario=None, hasta=None):
    # Ventana de lectura [fecha, hasta): el minuto de /Fechas cuenta; "hasta" (inicio del minuto de esta ejecución) no. Así la ventana de la ejecución siguiente empieza justo donde acaba esta, aunque el bot archivador edite mientras el script corre.
    recuentos = {}
    print(f"* en [{etiqueta}]:", end="")
    if fecha is None:
        print(" sin fecha válida en /Fechas, se omite.")
        return recuentos

    if hasta is not None:
        print(f" (de {fecha:%d-%m %H:%M} a {hasta:%d-%m %H:%M} UTC, sin incluir el final)", end="")
    page = pywikibot.Page(site, título_página)
    revs_bot = []
    n_rev = 0
    llegó_a_fecha = False
    try:
        for r in page.revisions(total=tope):
            n_rev += 1
            ts = _utc(r.timestamp)
            if ts.replace(second=0, microsecond=0) < fecha:       # anterior al minuto de /Fechas: ya contado
                llegó_a_fecha = True
                break
            if hasta is not None and ts >= hasta:                 # posterior al inicio de este minuto: lo leerá la siguiente ejecución (tengo que comprobarlo)
                continue
            if (r.user or "").lower() != usuario_bot.lower():
                continue
            if filtro_comentario and not (r.comment and filtro_comentario in r.comment.lower()):
                continue
            revs_bot.append(r)
    except Exception:
        print(" error de conexión.")
        return recuentos

    if n_rev >= tope and not llegó_a_fecha:
        print(f" AVISO: el historial supera {tope} ediciones y no llega a la fecha de /Fechas; puede haber ediciones del bot sin revisar.", end="")

    if not revs_bot:
        print(" -> sin cambios.")
        return recuentos

    revs_bot.reverse()
    if len(revs_bot) > 1:
        print(f" ({len(revs_bot)} ediciones del bot pendientes)", end="")

    for rev in revs_bot:
        if not rev.parentid:
            continue
        try:
            txt_después = page.get_revision(rev.revid, content=True).text
            txt_antes = page.get_revision(rev.parentid, content=True).text
        except Exception:
            print(" error: versión oculta por un bibliotecario.")
            continue
        contador(txt_antes, txt_después, recuentos)

    if not recuentos:
        print(" -> sin cambios.")
        return recuentos

    print(" -> cambios detectados:")
    for biblio, cuenta_acciones in recuentos.items():
        palabra_acción = "acción archivada" if cuenta_acciones == 1 else "acciones archivadas"
        print(f"   Se han sumado {cuenta_acciones} {palabra_acción} de [{biblio}].")
    return recuentos