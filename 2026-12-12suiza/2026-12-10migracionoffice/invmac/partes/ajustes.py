# -*- coding: utf-8 -*-
"""
AJUSTES DE INVMAC
=================
Todos los numeros que deciden la clasificacion y las horas estan aqui, para que los cambies sin tocar el resto del
programa. Despues de cambiar algo, vuelve a lanzar el analisis: no hace falta nada mas.

Las horas son ESTIMACIONES INICIALES (juicio tecnico, no datos medidos). Calibralas con tus propios casos: cuando
migres un archivo, apunta las horas reales y ajusta estos valores.
"""

# --- Que archivos se analizan --------------------------------------------------------------------------------------
# Extensiones que se miran. El tipo real se decide por los primeros bytes del archivo (no por la extension), pero solo
# se abren archivos con estas extensiones para no perder tiempo con fotos, PDF, etc.
EXT_EXCEL = {".xls", ".xlsm", ".xlsb", ".xlsx", ".xlt", ".xltm", ".xltx", ".xla", ".xlam"}
EXT_WORD = {".doc", ".docm", ".docx", ".dot", ".dotm", ".dotx"}
EXT_POWERPOINT = {".ppt", ".pptm", ".pptx", ".pot", ".potm", ".ppa", ".ppam", ".pps", ".ppsm"}
EXT_ACCESS = {".mdb", ".accdb", ".mde", ".accde", ".mda", ".accda"}
EXT_TODAS = EXT_EXCEL | EXT_WORD | EXT_POWERPOINT | EXT_ACCESS

# Complementos (add-ins): se cargan en Office para todos los documentos; siempre se marcan aparte.
EXT_COMPLEMENTO = {".xla", ".xlam", ".ppa", ".ppam", ".mda", ".accda"}
# Access compilado: no lleva el codigo fuente; solo se puede sustituir.
EXT_ACCESS_COMPILADO = {".mde", ".accde"}

# Archivos mas grandes que esto (en MB) se anotan pero no se abren (para no agotar la memoria de la tableta).
TAMANO_MAXIMO_MB = 200

# --- Umbrales de clasificacion -------------------------------------------------------------------------------------
# Lineas de codigo (sin lineas vacias ni comentarios) a partir de las cuales ya no basta con "adaptar".
LINEAS_MAX_ADAPTAR = 150
# Lineas a partir de las cuales un archivo se considera "aplicacion" aunque no tenga otras dependencias.
LINEAS_APLICACION = 1500

# Un archivo que nadie ha modificado en estos anos se propone para RETIRAR (hay que confirmarlo con su dueno).
# Pon 0 para desactivar esta regla.
ANOS_SIN_CAMBIOS_RETIRAR = 5

# --- Horas de esfuerzo por categoria (ESTIMACIONES) ----------------------------------------------------------------
# horas = base + por_100_lineas * (lineas / 100) + por_formulario * formularios + extras de las reglas (reglas.py)
HORAS = {
    "funciona tal cual": {"base": 0.1, "por_100_lineas": 0.0, "por_formulario": 0.0},
    "adaptar":           {"base": 1.0, "por_100_lineas": 0.5, "por_formulario": 2.0},
    "reescribir":        {"base": 4.0, "por_100_lineas": 3.0, "por_formulario": 4.0},
    "sustituir":         {"base": 16.0, "por_100_lineas": 2.0, "por_formulario": 4.0},
    "retirar":           {"base": 0.25, "por_100_lineas": 0.0, "por_formulario": 0.0},
}
# Extras solo para Access (se suman en "sustituir" y "reescribir").
HORAS_ACCESS = {
    "por_informe": 2.0,          # cada informe (report) que hay que rehacer
    "por_consulta": 0.25,        # cada consulta guardada
    "por_tabla_local": 0.25,     # cada tabla que hay que pasar a otra base de datos
    "por_tabla_vinculada": 1.0,  # cada tabla vinculada a otra base o servidor
    "por_macro_access": 1.0,     # cada macro de Access (no VBA)
}

# --- Lotes de migracion --------------------------------------------------------------------------------------------
# Orden en que conviene migrar. El lote 0 no se migra (se retira).
LOTES = {
    "retirar": 0,
    "funciona tal cual": 1,
    "adaptar": 2,
    "reescribir": 3,
    "sustituir": 4,
}
NOMBRE_LOTE = {
    0: "Lote 0 - retirar (confirmar con el departamento y archivar)",
    1: "Lote 1 - abrir en LibreOffice y comprobar",
    2: "Lote 2 - adaptar (VBASupport y correcciones pequenas)",
    3: "Lote 3 - reescribir (Basic de LibreOffice o Python)",
    4: "Lote 4 - sustituir (otra aplicacion o base de datos); mientras, sigue en Microsoft Office",
}

# Orden de gravedad de las categorias (de menos a mas). No cambies los nombres: los usan reglas.py y clasificar.py.
ORDEN_CATEGORIAS = ["funciona tal cual", "adaptar", "reescribir", "sustituir"]

# --- Informe -------------------------------------------------------------------------------------------------------
ANCHO_INFORME = 121           # caracteres por linea del informe .txt
MAX_ARCHIVOS_DETALLE = 300    # cuantos archivos se detallan en el informe (todos van en la hoja .csv)
