#------------------------------------------#
#         CONFIGURACIÓN COMPARTIDA         #
#------------------------------------------#

PANEL = "Wikipedia:Bibliotecarios/Panel de control"
TABLA_STATS = "Wikipedia:Bibliotecarios/Estadísticas de ediciones administrativas manuales"    # Desactivada la de divs (prueba): "Usuario:VMBot-Stats/Taller/Prueba1"
TABLA_ESTADO = "Wikipedia:Bibliotecarios/Estado actual del tablón de los bibliotecarios"
LOG_CIERRES = "Usuario:VMBot-Stats/backlog"
LOG_TOTALES = "Usuario:VMBot-Stats/datalog"
LOG_DASHBRD = "Usuario:VMBot-Stats/dashlog"
ALMACEN = "Usuario:VMBot-Stats/Almacén"

CAT_PRUEBA = "Categoría:Wikipedia:Pruebas estadísticas"

PAGINA_VEC = "Wikipedia:Vandalismo en curso"
PAGINA_VEC2 = "Wikipedia:Vandalismo en curso (nuevo)"
CATEGORIA_CDB = "Categoría:Wikipedia:Consultas de borrado"
CATEGORIA_CAB = "Categoría:Wikipedia:Votaciones en curso"
PREFIJO_CDB = "Wikipedia:Consultas de borrado/"
PREFIJO_CAB = "Wikipedia:Candidaturas a bibliotecario/"
CATEGORIA_REG = "Categoría:Wikipedia:Páginas pendientes de registro estadístico"
RUTA_BASE_TAB = "Wikipedia:Tablón de anuncios de los bibliotecarios/Portal/Archivo/"
RUTA_BASE_TAB2 = "Wikipedia:Propuestas:Funciones y procedimientos/Formulario de solicitud en las secciones del TAB/Archivo/"

SECCIONES_TAB = {
     "Miscelánea": "TABMISC",
     "Nombres_inapropiados_y_vandalismo_persistente": "TABCCVP",
     "Violaciones_de_etiqueta": "TABETQT",
     "3RR": "TABG3RR",
     "Protección_de_artículos": "TABPROT",
     "Solicitudes_de_restauración": "TABREST",
     "Solicitudes_de_nueva_consulta": "TABNCDB",
     "Fusión_de_historiales": "TABFUTR",
     "Permisos": "TABFLAG"
 }

SECCIONES_TAB2 = {
    "Miscelánea": "TABMISC",
    "Denuncias_vandalismo_y_cuentas": "TABCCVP",
    "Denuncias_reglas_etiqueta": "TABETQT",
    "Denuncias_guerras_de_edición": "TABG3RR",
    "Solicitudes_ocultación_ediciones": "TABOCUL",
    "Solicitudes_protección_páginas": "TABPROT",
    "Solicitudes_restauración_páginas": "TABREST",
    "Solicitudes_nueva_consulta": "TABNCDB",
    "Solicitudes_fusiones_y_traslados": "TABFUTR",
    "Peticiones_de_permisos": "TABFLAG"
}

BOT_PROPIO = "vmbot-stats"
BOT_TAB = "periodibot"
BOT_VEC = "jembot"
BOT_VEC_R = "bot: revisando"
TAG_171 = "Cdb prorrogada"      # (etiqueta consulta prorrogada)
TAG_175 = "Desbloqueo revisado" # (etiqueta desbloqueo revisado)

COLUMNA_VBETA = "V02BETA"

ALMACEN_DSB = {"rechazo", "aprobación", "archivo", "exención", "filtro"}
ALMACEN_CDB = {"MANTENER", "BORRAR", "NEUTRALIZAR", "FUSIONAR", "TRASLADAR", "SUSPENDIDA", "CANCELADA", "ARCHIVADA"}
CODIGO_VEC2 = "VECVER2"
ALMACEN_V02 = set(SECCIONES_TAB2.values()) | {"TABEDIT", CODIGO_VEC2}