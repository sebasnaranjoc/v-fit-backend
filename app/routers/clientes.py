"""Endpoints para los clientes."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app import crud, schemas, seguridad
from app.database import get_db

# El empleado puede consultar y DAR DE ALTA clientes: sin eso no podría
# facturarle a alguien que llega nuevo al mostrador. Modificar o borrar los
# existentes sí es del administrador.
router = APIRouter(
    prefix="/clientes",
    tags=["Clientes"],
    dependencies=[Depends(seguridad.usuario_actual)],
)


@router.get("", response_model=list[schemas.Cliente])
def listar_clientes(db: Session = Depends(get_db)):
    return crud.get_clientes(db)


@router.get("/{cliente_id}", response_model=schemas.Cliente)
def obtener_cliente(cliente_id: int, db: Session = Depends(get_db)):
    cliente = crud.get_cliente(db, cliente_id)
    if cliente is None:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    return cliente


@router.post("", response_model=schemas.Cliente, status_code=status.HTTP_201_CREATED)
def crear_cliente(data: schemas.ClienteCreate, db: Session = Depends(get_db)):
    # El email es UNIQUE en la BD; comprobamos antes para dar un error claro.
    if crud.get_cliente_por_email(db, data.email) is not None:
        raise HTTPException(status_code=400, detail="Ya existe un cliente con ese email")
    return crud.create_cliente(db, data)


@router.put(
    "/{cliente_id}",
    response_model=schemas.Cliente,
    dependencies=[Depends(seguridad.solo_admin)],
)
def actualizar_cliente(
    cliente_id: int, data: schemas.ClienteUpdate, db: Session = Depends(get_db)
):
    cliente = crud.get_cliente(db, cliente_id)
    if cliente is None:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")

    # El email es UNIQUE: si lo cambian por el de otro cliente, avisamos claro.
    if data.email is not None:
        otro = crud.get_cliente_por_email(db, data.email)
        if otro is not None and otro.id != cliente.id:
            raise HTTPException(
                status_code=400, detail="Ya existe otro cliente con ese email"
            )

    return crud.update_cliente(db, cliente, data)


@router.delete(
    "/{cliente_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(seguridad.solo_admin)],
)
def eliminar_cliente(cliente_id: int, db: Session = Depends(get_db)):
    cliente = crud.get_cliente(db, cliente_id)
    if cliente is None:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")

    # Un cliente con ventas es parte del histórico: borrarlo dejaría ventas
    # huérfanas (y la llave foránea no lo permite).
    n = crud.contar_ventas_de_cliente(db, cliente_id)
    if n:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"No se puede eliminar a '{cliente.nombre}': tiene {n} venta(s) "
                "registrada(s). Borrar el cliente rompería el histórico."
            ),
        )

    crud.delete_cliente(db, cliente)
