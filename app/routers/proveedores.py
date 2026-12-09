"""
Endpoints del directorio de proveedores.

Es un CRUD sin vueltas: la tabla no la referencia nadie, así que aquí no hay
comprobaciones de dependencias antes de borrar como en productos o clientes.
Lo único que se valida es que no se repita el nombre.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app import crud, schemas, seguridad
from app.database import get_db

# La agenda de proveedores es del dueño: condiciones de compra, notas de
# precios... nada del mostrador la necesita. Router entero solo para admin.
router = APIRouter(
    prefix="/proveedores",
    tags=["Proveedores"],
    dependencies=[Depends(seguridad.solo_admin)],
)


@router.get("", response_model=list[schemas.Proveedor])
def listar_proveedores(db: Session = Depends(get_db)):
    """Todos los proveedores, ordenados por nombre."""
    return crud.get_proveedores(db)


@router.get("/{proveedor_id}", response_model=schemas.Proveedor)
def obtener_proveedor(proveedor_id: int, db: Session = Depends(get_db)):
    proveedor = crud.get_proveedor(db, proveedor_id)
    if proveedor is None:
        raise HTTPException(status_code=404, detail="Proveedor no encontrado")
    return proveedor


@router.post("", response_model=schemas.Proveedor, status_code=status.HTTP_201_CREATED)
def crear_proveedor(data: schemas.ProveedorCreate, db: Session = Depends(get_db)):
    # El nombre es UNIQUE en la BD; comprobamos antes para dar un error claro.
    if crud.get_proveedor_por_nombre(db, data.nombre) is not None:
        raise HTTPException(
            status_code=400, detail=f"Ya existe un proveedor llamado '{data.nombre}'"
        )
    return crud.create_proveedor(db, data)


@router.put("/{proveedor_id}", response_model=schemas.Proveedor)
def actualizar_proveedor(
    proveedor_id: int, data: schemas.ProveedorUpdate, db: Session = Depends(get_db)
):
    proveedor = crud.get_proveedor(db, proveedor_id)
    if proveedor is None:
        raise HTTPException(status_code=404, detail="Proveedor no encontrado")

    # Si le cambian el nombre por el de otro proveedor, avisamos claro.
    if data.nombre is not None:
        otro = crud.get_proveedor_por_nombre(db, data.nombre)
        if otro is not None and otro.id != proveedor.id:
            raise HTTPException(
                status_code=400,
                detail=f"Ya existe otro proveedor llamado '{data.nombre}'",
            )

    return crud.update_proveedor(db, proveedor, data)


@router.delete("/{proveedor_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_proveedor(proveedor_id: int, db: Session = Depends(get_db)):
    """
    Borra el proveedor de verdad.

    Aquí sí se puede borrar sin miedo (a diferencia de productos o clientes):
    nada apunta a esta tabla, así que no hay histórico que romper. Aun así,
    desde el dashboard se puede *archivar* (activo = false) si solo se quiere
    sacar de la vista.
    """
    proveedor = crud.get_proveedor(db, proveedor_id)
    if proveedor is None:
        raise HTTPException(status_code=404, detail="Proveedor no encontrado")
    crud.delete_proveedor(db, proveedor)
