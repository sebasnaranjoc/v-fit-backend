"""Endpoints para las ventas (lo que se le vende a un cliente)."""

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    HTTPException,
    Response,
    UploadFile,
    status,
)
from sqlalchemy.orm import Session

from app import crud, factura, fechas, importer, mailer, models, schemas, seguridad
from app.database import get_db

# Un EMPLEADO solo trabaja con lo del día: registra ventas y consulta las de
# hoy. El histórico, la importación masiva y los cambios de estado son del
# administrador.
router = APIRouter(
    prefix="/ventas",
    tags=["Ventas"],
    dependencies=[Depends(seguridad.usuario_actual)],
)


def _venta_visible(
    db: Session, venta_id: int, usuario: models.Usuario
) -> models.Venta:
    """
    Carga la venta comprobando que este usuario pueda verla.

    404 si no existe; 403 si existe pero es de otro día y quien pregunta es un
    empleado. Se responde 403 y no 404 a propósito: los ids de venta son un
    SERIAL consecutivo, así que no hay nada que ocultar sobre su existencia, y
    un "no encontrada" haría pensar que se perdieron datos. Con el 403 el
    empleado lee exactamente qué pasa.
    """
    venta = crud.get_venta(db, venta_id)
    if venta is None:
        raise HTTPException(status_code=404, detail="Venta no encontrada")
    if not seguridad.es_admin(usuario) and not fechas.es_de_hoy(venta.fecha):
        raise HTTPException(
            status_code=403,
            detail="Solo puedes consultar las ventas de hoy.",
        )
    return venta


def _a_schema(venta: models.Venta, ver_costos: bool) -> schemas.Venta:
    """
    Convierte la venta a su forma pública.

    Para un empleado, el costo de cada línea sale en null: es el mismo dato
    que se le oculta en el catálogo y en los reportes.
    """
    datos = schemas.Venta.model_validate(venta)
    if not ver_costos:
        for linea in datos.detalles:
            linea.costo_unitario = None
    return datos


@router.get("", response_model=list[schemas.Venta])
def listar_ventas(
    db: Session = Depends(get_db),
    usuario: models.Usuario = Depends(seguridad.usuario_actual),
):
    """El histórico completo para el administrador; solo hoy para el empleado."""
    admin = seguridad.es_admin(usuario)
    ventas = crud.get_ventas(db, dia=None if admin else fechas.hoy())
    return [_a_schema(v, admin) for v in ventas]


@router.get("/{venta_id}", response_model=schemas.Venta)
def obtener_venta(
    venta_id: int,
    db: Session = Depends(get_db),
    usuario: models.Usuario = Depends(seguridad.usuario_actual),
):
    venta = _venta_visible(db, venta_id, usuario)
    return _a_schema(venta, seguridad.es_admin(usuario))


@router.post("", response_model=schemas.Venta, status_code=status.HTTP_201_CREATED)
def crear_venta(
    data: schemas.VentaCreate,
    db: Session = Depends(get_db),
    usuario: models.Usuario = Depends(seguridad.usuario_actual),
):
    """
    Registra una venta.

    El total lo calcula el servidor con los precios actuales; las formas de
    pago que mandes deben sumar exactamente ese total (pueden ser varias:
    parte en efectivo y parte por Nequi, por ejemplo).

    El cliente es opcional; si viene, tiene que existir.
    """
    if (
        data.cliente_id is not None
        and crud.get_cliente(db, data.cliente_id) is None
    ):
        raise HTTPException(status_code=400, detail="El cliente indicado no existe")
    try:
        return _a_schema(crud.create_venta(db, data), seguridad.es_admin(usuario))
    except ValueError as error:
        # crud.create_venta lanza ValueError si falta stock, si el producto no
        # existe, o si las formas de pago no suman el total de la venta.
        # Lo convertimos en un error HTTP 400 con un mensaje entendible.
        db.rollback()
        raise HTTPException(status_code=400, detail=str(error))


@router.post(
    "/importar",
    response_model=schemas.ImportacionResultado,
    dependencies=[Depends(seguridad.solo_admin)],
)
async def importar_ventas(
    archivo: UploadFile = File(...), db: Session = Depends(get_db)
):
    """
    Carga masiva de ventas desde un Excel (el 'Registro.xlsx').

    Columnas obligatorias: FECHA, CLIENTE, METODO DE PAGO, ITEM, TOTAL.
    Columna opcional: COSTO (lo que te costó a ti ese ítem). Sin ella, las
    ventas importadas quedan con costo 0 y aparecen como ganancia del 100%;
    el resultado te dice cuántas filas quedaron así.
    """
    nombre = (archivo.filename or "").lower()
    if not nombre.endswith((".xlsx", ".xlsm")):
        raise HTTPException(
            status_code=400,
            detail="El archivo debe ser un Excel (.xlsx).",
        )

    contenido = await archivo.read()
    if not contenido:
        raise HTTPException(status_code=400, detail="El archivo está vacío.")

    try:
        resultado = importer.importar_ventas(db, contenido)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))

    return resultado


@router.patch(
    "/{venta_id}/estado",
    response_model=schemas.Venta,
    dependencies=[Depends(seguridad.solo_admin)],
)
def cambiar_estado_venta(
    venta_id: int, data: schemas.VentaUpdateEstado, db: Session = Depends(get_db)
):
    """
    Cambia el estado de la venta. Cancelar devuelve el stock al inventario;
    revivir una venta cancelada lo vuelve a descontar (si alcanza).
    """
    venta = crud.get_venta(db, venta_id)
    if venta is None:
        raise HTTPException(status_code=404, detail="Venta no encontrada")
    try:
        return _a_schema(crud.update_estado_venta(db, venta, data.estado), True)
    except ValueError as error:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(error))


# ============================== FACTURA ==============================
# La factura se arma a partir de la venta cuando se pide, no se guarda como
# archivo: los datos que importan (precios, montos, fecha) ya quedaron
# congelados en detalle_venta y pago_venta al registrar la venta, así que el
# PDF sale idéntico siempre. Ver el comentario de app/factura.py.


def _pdf_de_la_venta(
    db: Session, venta_id: int, usuario: models.Usuario
) -> tuple[models.Venta, bytes]:
    """
    Carga la venta, genera su PDF y devuelve ambos.

    Pasa por _venta_visible, así que un empleado tampoco puede sacar la
    factura de una venta de otro día: era la vía por la que se escapaba.
    """
    venta = _venta_visible(db, venta_id, usuario)

    cliente, nombres_producto, nombres_metodo = crud.datos_para_factura(db, venta)
    pdf = factura.generar_pdf(venta, cliente, nombres_producto, nombres_metodo)
    return venta, pdf


@router.get(
    "/{venta_id}/factura",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}}},
)
def descargar_factura(
    venta_id: int,
    db: Session = Depends(get_db),
    usuario: models.Usuario = Depends(seguridad.usuario_actual),
):
    """
    Devuelve la factura de la venta en PDF.

    Se manda como 'inline' para que el navegador la abra en una pestaña en vez
    de descargarla a ciegas; el nombre del archivo se respeta si el usuario
    decide guardarla.
    """
    _, pdf = _pdf_de_la_venta(db, venta_id, usuario)
    archivo = factura.nombre_archivo(venta_id)
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{archivo}"',
            # Sin esto el navegador no puede leer el nombre del archivo al
            # descargarlo desde el dashboard (petición de otro origen).
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )


@router.post("/{venta_id}/factura/enviar", response_model=schemas.EnvioFacturaResultado)
def enviar_factura_por_correo(
    venta_id: int,
    tareas: BackgroundTasks,
    db: Session = Depends(get_db),
    usuario: models.Usuario = Depends(seguridad.usuario_actual),
    en_segundo_plano: bool = False,
):
    """
    Envía la factura al correo del cliente.

    Requiere tener el SMTP configurado en el .env; mientras no lo esté,
    responde 503 diciendo qué variable falta (ver app/mailer.py).

    Con ?en_segundo_plano=true la respuesta no espera al servidor de correo:
    FastAPI manda el mensaje después de responder. Es más ágil, pero entonces
    un fallo del SMTP solo queda en los logs, no llega al usuario.
    """
    venta, pdf = _pdf_de_la_venta(db, venta_id, usuario)
    cliente, _, _ = crud.datos_para_factura(db, venta)
    if cliente is None:
        raise HTTPException(
            status_code=409,
            detail="Esta venta no tiene cliente, así que no hay a qué correo enviarla.",
        )

    listo, motivo = mailer.esta_configurado()
    if not listo:
        # 503: el problema es del servidor (falta configuración), no de la
        # petición. El mensaje dice exactamente qué hacer.
        raise HTTPException(status_code=503, detail=motivo)

    numero = factura.numero_factura(venta.id)
    archivo = factura.nombre_archivo(venta.id)
    argumentos = (cliente.email, cliente.nombre, numero, pdf, archivo)

    if en_segundo_plano:
        tareas.add_task(mailer.enviar_factura, *argumentos)
        return schemas.EnvioFacturaResultado(
            enviado=True,
            destinatario=cliente.email,
            numero_factura=numero,
            mensaje=f"La factura {numero} se está enviando a {cliente.email}.",
        )

    try:
        mailer.enviar_factura(*argumentos)
    except mailer.EmailNoConfigurado as error:
        raise HTTPException(status_code=503, detail=str(error))
    except mailer.EmailFallo as error:
        # 502: el servidor de correo (un tercero) falló.
        raise HTTPException(status_code=502, detail=str(error))

    return schemas.EnvioFacturaResultado(
        enviado=True,
        destinatario=cliente.email,
        numero_factura=numero,
        mensaje=f"Factura {numero} enviada a {cliente.email}.",
    )
