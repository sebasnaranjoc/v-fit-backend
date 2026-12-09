"""
Endpoints para los productos (el catálogo de suplementos).

El empleado gestiona el catálogo —crea productos, ajusta el precio de venta y
el stock— pero NO ve ni puede tocar el precio de COMPRA: es lo que le cuesta
el producto al dueño, el mismo dato que se le oculta en los reportes.

Ocultar la ganancia en /reportes pero dejar el costo visible aquí sería cerrar
la puerta y dejar la ventana abierta: con el catálogo delante, el margen de
cada artículo se calcula de cabeza.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app import crud, models, schemas, seguridad
from app.database import get_db

router = APIRouter(
    prefix="/productos",
    tags=["Productos"],
    dependencies=[Depends(seguridad.usuario_actual)],
)


def _a_schema(producto: models.Producto, ver_costos: bool) -> schemas.Producto:
    """Convierte el producto a su forma pública, anulando el costo si procede."""
    datos = schemas.Producto.model_validate(producto)
    if not ver_costos:
        datos.precio_compra = None
    return datos


def _quitar_precio_compra(data, ver_costos: bool):
    """
    Descarta el precio de compra que mande un empleado.

    Se ignora en vez de rechazar la petición entera: el formulario del empleado
    ni siquiera enseña ese campo, así que si llega es por un cliente antiguo o
    por alguien trasteando, y lo razonable es guardar el resto del producto.

    Con exclude_unset=True (que es como crud.update_producto lee los cambios),
    sacar el campo de model_fields_set basta para que ni se mire.
    """
    if not ver_costos:
        data.model_fields_set.discard("precio_compra")
    return data


@router.get("", response_model=list[schemas.Producto])
def listar_productos(
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    usuario: models.Usuario = Depends(seguridad.usuario_actual),
):
    # skip y limit llegan como parámetros de consulta: /productos?skip=0&limit=20
    ver_costos = seguridad.es_admin(usuario)
    return [
        _a_schema(p, ver_costos)
        for p in crud.get_productos(db, skip=skip, limit=limit)
    ]


@router.get("/{producto_id}", response_model=schemas.Producto)
def obtener_producto(
    producto_id: int,
    db: Session = Depends(get_db),
    usuario: models.Usuario = Depends(seguridad.usuario_actual),
):
    producto = crud.get_producto(db, producto_id)
    if producto is None:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    return _a_schema(producto, seguridad.es_admin(usuario))


@router.post("", response_model=schemas.Producto, status_code=status.HTTP_201_CREATED)
def crear_producto(
    data: schemas.ProductoCreate,
    db: Session = Depends(get_db),
    usuario: models.Usuario = Depends(seguridad.usuario_actual),
):
    # Validamos que la categoría exista antes de crear el producto.
    if crud.get_categoria(db, data.categoria_id) is None:
        raise HTTPException(status_code=400, detail="La categoría indicada no existe")

    ver_costos = seguridad.es_admin(usuario)
    if not ver_costos:
        # ProductoCreate tiene precio_compra con default 0, así que aquí no
        # basta con descartar el campo: hay que fijarlo explícitamente.
        # Un producto creado por un empleado entra con costo 0, y el dueño lo
        # completa después (los reportes avisan de los productos sin costo).
        data.precio_compra = 0

    return _a_schema(crud.create_producto(db, data), ver_costos)


@router.put("/{producto_id}", response_model=schemas.Producto)
def actualizar_producto(
    producto_id: int,
    data: schemas.ProductoUpdate,
    db: Session = Depends(get_db),
    usuario: models.Usuario = Depends(seguridad.usuario_actual),
):
    producto = crud.get_producto(db, producto_id)
    if producto is None:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    if data.categoria_id is not None and crud.get_categoria(db, data.categoria_id) is None:
        raise HTTPException(status_code=400, detail="La categoría indicada no existe")

    ver_costos = seguridad.es_admin(usuario)
    # Un empleado no puede cambiar el costo: si lo manda, se ignora y el
    # producto conserva el que ya tenía.
    data = _quitar_precio_compra(data, ver_costos)

    return _a_schema(crud.update_producto(db, producto, data), ver_costos)


@router.delete(
    "/{producto_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(seguridad.solo_admin)],
)
def eliminar_producto(producto_id: int, db: Session = Depends(get_db)):
    producto = crud.get_producto(db, producto_id)
    if producto is None:
        raise HTTPException(status_code=404, detail="Producto no encontrado")

    # Un producto que ya se vendió no se borra: sus líneas de venta guardan el
    # precio y el costo históricos. Para sacarlo del catálogo, desactívalo
    # (activo = false): desaparece del formulario de venta y de los listados
    # de inventario, pero los reportes siguen cuadrando.
    n = crud.contar_ventas_de_producto(db, producto_id)
    if n:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"No se puede eliminar '{producto.nombre}': aparece en {n} "
                "línea(s) de venta. Desactívalo en su lugar."
            ),
        )

    crud.delete_producto(db, producto)
