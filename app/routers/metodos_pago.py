"""Endpoints para los métodos de pago (Nequi, Daviplata, Efectivo, ...)."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app import crud, schemas, seguridad
from app.database import get_db

# El empleado necesita LEERLOS para cobrar; administrarlos es del dueño.
router = APIRouter(
    prefix="/metodos-pago",
    tags=["Métodos de pago"],
    dependencies=[Depends(seguridad.usuario_actual)],
)


@router.get("", response_model=list[schemas.MetodoPago])
def listar_metodos_pago(db: Session = Depends(get_db)):
    return crud.get_metodos_pago(db)


@router.get("/{metodo_id}", response_model=schemas.MetodoPago)
def obtener_metodo_pago(metodo_id: int, db: Session = Depends(get_db)):
    metodo = crud.get_metodo_pago(db, metodo_id)
    if metodo is None:
        raise HTTPException(status_code=404, detail="Método de pago no encontrado")
    return metodo


@router.post(
    "",
    response_model=schemas.MetodoPago,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(seguridad.solo_admin)],
)
def crear_metodo_pago(data: schemas.MetodoPagoCreate, db: Session = Depends(get_db)):
    return crud.create_metodo_pago(db, data)


@router.put(
    "/{metodo_id}",
    response_model=schemas.MetodoPago,
    dependencies=[Depends(seguridad.solo_admin)],
)
def actualizar_metodo_pago(
    metodo_id: int, data: schemas.MetodoPagoUpdate, db: Session = Depends(get_db)
):
    metodo = crud.get_metodo_pago(db, metodo_id)
    if metodo is None:
        raise HTTPException(status_code=404, detail="Método de pago no encontrado")
    return crud.update_metodo_pago(db, metodo, data)


@router.delete(
    "/{metodo_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(seguridad.solo_admin)],
)
def eliminar_metodo_pago(metodo_id: int, db: Session = Depends(get_db)):
    metodo = crud.get_metodo_pago(db, metodo_id)
    if metodo is None:
        raise HTTPException(status_code=404, detail="Método de pago no encontrado")

    # Con ventas asociadas no se puede borrar, pero sí DESACTIVAR: deja de
    # aparecer al crear ventas nuevas y el histórico se conserva.
    n = crud.contar_ventas_de_metodo_pago(db, metodo_id)
    if n:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"No se puede eliminar '{metodo.nombre}': tiene {n} venta(s) "
                "asociada(s). Desactívalo en su lugar."
            ),
        )

    crud.delete_metodo_pago(db, metodo)
