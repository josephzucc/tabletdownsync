# -*- coding: utf-8 -*-
"""
REGLAS DE DETECCION
===================
Cada regla busca un patron en el codigo VBA (expresion regular, sin distinguir mayusculas) y dice:
  - nivel: la categoria MINIMA a la que obliga si aparece ("adaptar", "reescribir" o "sustituir").
           Usa "info" si solo quieres contarla sin que cambie la categoria.
  - horas: horas que se suman UNA vez si aparece en el archivo.
  - horas_cada: horas que se suman POR CADA aparicion (0 si no).
  - explicacion: lo que veras en el informe.

Para anadir una regla, copia una linea, cambia el id (unico, en MAYUSCULAS), el patron y el resto.
Para desactivar una, ponle un # delante (como un comentario).

El nivel de cada regla es JUICIO TECNICO (conocimiento de oficio sobre lo que LibreOffice soporta), no un dato medido.
Si en tus pruebas algo funciona mejor o peor, cambia aqui el nivel.

Las reglas "DE ESTRUCTURA" (al final) no miran el codigo, sino partes del archivo (controles ActiveX, Power Query,
vinculos a otros libros...). Las rellena office.py y access.py; aqui solo se describen.
"""

R = r"(?im)"   # prefijo: sin distinguir mayusculas y ^ / $ por linea

REGLAS_CODIGO = [
    # id,                 nivel,        horas, horas_cada, patron, explicacion
    dict(id="API_WINDOWS", nivel="sustituir", horas=2, horas_cada=1,
         patron=R + r"^\s*(public\s+|private\s+)?declare\s+(ptrsafe\s+)?(function|sub)\b",
         explicacion="Llama a la API de Windows (Declare). No existe en Linux ni en LibreOffice: hay que sustituir "
                     "cada funcion por otra cosa."),
    dict(id="OUTLOOK", nivel="sustituir", horas=4, horas_cada=0,
         patron=R + r"outlook\.application|createobject\(\s*\"outlook\.|olmailitem|\.createitem\(",
         explicacion="Automatiza Outlook (enviar o leer correo). En LibreOffice no hay Outlook: se cambia por envio SMTP, "
                     "por el correo de openDesk o se deja en Office."),
    dict(id="SAP_GUI", nivel="sustituir", horas=8, horas_cada=0,
         patron=R + r"sapgui|scriptingengine|guiapplication",
         explicacion="Automatiza SAP GUI por scripting. Solo funciona en Windows con SAP GUI instalado."),
    dict(id="ACCESS_DESDE_FUERA", nivel="sustituir", horas=4, horas_cada=0,
         patron=R + r"access\.application|\bdocmd\.",
         explicacion="Manda ordenes a una aplicacion Access (DoCmd / Access.Application). Depende de Access."),
    dict(id="OTRA_APP_OFFICE", nivel="reescribir", horas=2, horas_cada=0,
         patron=R + r"(createobject|getobject)\(\s*\"(word|excel|powerpoint)\.(application|document|sheet)",
         explicacion="Abre y maneja otra aplicacion de Office por COM (p. ej. Excel genera un Word). En LibreOffice se "
                     "reescribe con su API (UNO)."),
    dict(id="ADO", nivel="reescribir", horas=3, horas_cada=0,
         patron=R + r"adodb\.|createobject\(\s*\"adodb|\bnew\s+adodb\b",
         explicacion="Accede a bases de datos con ADO. LibreOffice no tiene ADO: se reescribe con su conexion de base de "
                     "datos (SDBC) o con Python."),
    dict(id="DAO", nivel="reescribir", horas=3, horas_cada=0,
         patron=R + r"\bdao\.|dbengine|\bcurrentdb\b|\.openrecordset\b",
         explicacion="Accede a bases de datos con DAO (motor de Access). Igual que ADO: se reescribe."),
    dict(id="CADENA_CONEXION", nivel="reescribir", horas=1, horas_cada=0,
         patron=R + r"\b(provider|driver|dsn|dbq|data source|initial catalog)\s*=\s*[^;\"\n]+;|"
                    r"\bserver\s*=\s*[^;\"\n]+;\s*(database|initial catalog|uid|user id|trusted_connection)\s*=",
         explicacion="Contiene una cadena de conexion a una base de datos. Mira en 'dependencias externas' a que "
                     "servidor o archivo apunta: puede estar en otra red o dominio."),
    dict(id="WEB_COM", nivel="reescribir", horas=2, horas_cada=0,
         patron=R + r"internetexplorer\.application|msxml2\.|winhttp\.|xmlhttp|serverxmlhttp",
         explicacion="Llama a la web con componentes de Windows (MSXML, WinHttp, Internet Explorer). Se reescribe."),
    dict(id="WSCRIPT_SHELL", nivel="reescribir", horas=1, horas_cada=0,
         patron=R + r"wscript\.(shell|network)|\bshell\s*\(|\bshellexecute\b",
         explicacion="Ejecuta programas o comandos de Windows. Hay que ver que programa lanza y si existe en Linux."),
    dict(id="SENDKEYS", nivel="reescribir", horas=1, horas_cada=0,
         patron=R + r"\bsendkeys\b",
         explicacion="Simula pulsaciones de teclado (SendKeys). Fragil incluso en Office; en LibreOffice se rehace."),
    dict(id="ONTIME", nivel="reescribir", horas=1, horas_cada=0,
         patron=R + r"application\.ontime",
         explicacion="Programa tareas a una hora (Application.OnTime). En LibreOffice se hace de otra forma."),
    dict(id="TABLAS_DINAMICAS", nivel="reescribir", horas=2, horas_cada=0,
         patron=R + r"\.pivottables\b|\.pivotcaches\b|\.querytables\b|\.listobjects\b",
         explicacion="Maneja tablas dinamicas, tablas de Excel o consultas de datos desde el codigo. El soporte VBA de "
                     "LibreOffice no cubre bien estos objetos."),
    dict(id="MENUS_CINTA", nivel="reescribir", horas=2, horas_cada=0,
         patron=R + r"commandbars|iribboncontrol|ribbonui",
         explicacion="Crea menus o botones de la cinta de opciones. En LibreOffice se rehacen como barra de "
                     "herramientas o extension."),
    dict(id="COMBINAR_CORRESPONDENCIA", nivel="reescribir", horas=2, horas_cada=0,
         patron=R + r"\.mailmerge\b|contentcontrols|\.formfields\b",
         explicacion="Combinacion de correspondencia, controles de contenido o campos de formulario de Word. Funcionan "
                     "distinto en LibreOffice Writer."),
    dict(id="FSO_DICCIONARIO", nivel="adaptar", horas=1, horas_cada=0,
         patron=R + r"scripting\.filesystemobject|scripting\.dictionary",
         explicacion="Usa FileSystemObject o Dictionary (componentes de Windows). Se cambian por las funciones de "
                     "archivos y colecciones de LibreOffice."),
    dict(id="ABRE_OTROS_ARCHIVOS", nivel="adaptar", horas=0.5, horas_cada=0,
         patron=R + r"workbooks\.open|documents\.open|workbooks\(\s*\"|getobject\(\s*\"[a-z]:",
         explicacion="Abre otros libros o documentos. Mira 'referencias cruzadas': si esos archivos cambian de nombre, "
                     "formato o carpeta en la migracion, esto se rompe."),
    dict(id="RUTA_WINDOWS", nivel="adaptar", horas=0.5, horas_cada=0,
         patron=R + r"\"[a-z]:\\[^\"\n]|\"\\\\[a-z][\w.-]+\\",
         explicacion="Contiene rutas de Windows escritas a mano (C:\\..., \\\\servidor\\...). En Linux o en la nube "
                     "cambian."),
    dict(id="ARRANQUE_AUTOMATICO", nivel="info", horas=0, horas_cada=0,
         patron=R + r"^\s*(private\s+|public\s+)?sub\s+(auto_open|auto_close|autoopen|autoexec|autonew|autoclose|"
                    r"workbook_open|workbook_beforeclose|document_open|document_new|document_close)\b",
         explicacion="Se ejecuta solo al abrir o cerrar el archivo. Importa saber que hace antes de migrarlo."),
    dict(id="EVENTOS_HOJA", nivel="adaptar", horas=0.5, horas_cada=0,
         patron=R + r"^\s*(private\s+)?sub\s+(worksheet_|workbook_sheet)(change|selectionchange|calculate|"
                    r"beforedoubleclick|beforerightclick)\b",
         explicacion="Reacciona a cambios en las hojas (eventos). LibreOffice tiene eventos parecidos pero no iguales."),
    dict(id="CADENA_PROCEDIMIENTOS", nivel="info", horas=0, horas_cada=0,
         patron=R + r"application\.run\b|^\s*call\s+\w+",
         explicacion="Llama a otros procedimientos (Call / Application.Run). Muchas apariciones indican una cadena de "
                     "pasos que hay que migrar entera y probar en orden."),
]

# Reglas de estructura: las aplican office.py y access.py segun lo que encuentran dentro del archivo.
REGLAS_ESTRUCTURA = {
    "USERFORM":        dict(nivel="reescribir", horas=0,
                            explicacion="Tiene formularios de VBA (UserForms). Se redibujan como dialogos de "
                                        "LibreOffice; las horas van por formulario (ajustes.py)."),
    "ACTIVEX":         dict(nivel="reescribir", horas=2,
                            explicacion="Tiene controles ActiveX en las hojas o el documento. LibreOffice los convierte "
                                        "solo en parte."),
    "POWER_QUERY":     dict(nivel="sustituir", horas=4,
                            explicacion="Usa Power Query (Obtener y transformar datos). LibreOffice no lo tiene."),
    "CONEXIONES_DATOS": dict(nivel="reescribir", horas=2,
                            explicacion="Tiene conexiones de datos guardadas (ODBC/OLE DB) que se refrescan desde "
                                        "fuera."),
    "VINCULOS_LIBROS": dict(nivel="adaptar", horas=0.5,
                            explicacion="Tiene formulas vinculadas a otros libros. Funcionan en LibreOffice si los "
                                        "otros archivos siguen en la misma ruta."),
    "CINTA_PROPIA":    dict(nivel="reescribir", horas=2,
                            explicacion="Trae una cinta de opciones propia (customUI). Se rehace en LibreOffice."),
    "FIRMA_VBA":       dict(nivel="adaptar", horas=0.5,
                            explicacion="El proyecto VBA esta firmado digitalmente. La firma se pierde al migrar."),
    "MACROS_XLM":      dict(nivel="reescribir", horas=2,
                            explicacion="Tiene macros antiguas de Excel 4 (XLM), anteriores a VBA."),
    "COMPLEMENTO":     dict(nivel="reescribir", horas=4,
                            explicacion="Es un complemento (add-in) que se carga para todos los documentos. En "
                                        "LibreOffice seria una extension."),
    "ACCESS_COMPILADO": dict(nivel="sustituir", horas=0,
                            explicacion="Access compilado (.mde/.accde): no trae el codigo fuente. Hay que pedir el "
                                        "original o rehacerlo."),
    "ACCESS_APLICACION": dict(nivel="sustituir", horas=0,
                            explicacion="Base de Access con formularios, informes o codigo: es una aplicacion. "
                                        "LibreOffice Base no la sustituye bien; se rehace (base de datos + interfaz)."),
    "ACCESS_SOLO_DATOS": dict(nivel="adaptar", horas=0,
                            explicacion="Base de Access solo con tablas y consultas: se pasan los datos a otra base "
                                        "(LibreOffice Base, SQLite, PostgreSQL)."),
    "ACCESS_VINCULADA": dict(nivel="reescribir", horas=0,
                            explicacion="Tiene tablas vinculadas a otras bases de datos o servidores (ver "
                                        "'dependencias externas')."),
    "ACCESS_AUTOEXEC": dict(nivel="info", horas=0,
                            explicacion="Tiene una macro AutoExec: se ejecuta sola al abrir la base."),
    "VBA_ILEGIBLE":    dict(nivel="reescribir", horas=0,
                            explicacion="Tiene VBA pero no se pudo leer el codigo (formato antiguo, cifrado o danado). "
                                        "Hay que revisarlo a mano."),
    "CIFRADO":         dict(nivel="info", horas=0,
                            explicacion="El archivo esta cifrado con contrasena: no se pudo analizar por dentro."),
}

# Referencias a bibliotecas (Herramientas > Referencias en el editor de VBA) que delatan dependencias de Windows.
# Se buscan en el nombre de la biblioteca. nivel y explicacion como arriba.
REGLAS_REFERENCIAS = [
    dict(patron=r"outlook", nivel="sustituir", explicacion="Biblioteca de Outlook"),
    dict(patron=r"activex data objects|adodb", nivel="reescribir", explicacion="Biblioteca ADO (bases de datos)"),
    dict(patron=r"dao |data access objects|access database engine", nivel="reescribir", explicacion="Biblioteca DAO"),
    dict(patron=r"sap", nivel="sustituir", explicacion="Biblioteca de SAP"),
    dict(patron=r"scripting runtime", nivel="adaptar", explicacion="Microsoft Scripting Runtime (FSO, Dictionary)"),
    dict(patron=r"xml|winhttp|internet controls", nivel="reescribir", explicacion="Bibliotecas web de Windows"),
    dict(patron=r"word \d|excel \d|powerpoint \d|access \d", nivel="info", explicacion="Otra aplicacion de Office"),
]
