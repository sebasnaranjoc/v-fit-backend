"""
Endpoints para las categorías.

Un APIRouter es como un "mini FastAPI" que agrupa rutas relacionadas.
Luego, en main.py, lo conectamos a la aplicación principal.

'Depends(get_db)' es INYECCIÓN DE DEPENDENCIAS: FastAPI ejecuta get_db,
obtiene una sesión de base de datos y nos la pasa como parámetro 'db'.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app import crud, schemas, seguridad
from app.database import get_db

# Cualquiera con sesión puede LEER las categorías (el formulario de producto
# las necesita); crearlas y borrarlas es cosa del administrador.
router = APIRouter(
    prefix="/categorias",
    tags=["Categorías"],
    dependencies=[Depends(seguridad.usuario_actual)],
)


@router.get("", response_model=list[schemas.Categoria])
def listar_categorias(db: Session = Depends(get_db)):
    return crud.get_categorias(db)


@router.get("/{categoria_id}", response_model=schemas.Categoria)
def obtener_categoria(categoria_id: int, db: Session = Depends(get_db)):
    categoria = crud.get_categoria(db, categoria_id)
    if categoria is None:
        raise HTTPException(status_code=404, detail="Categoría no encontrada")
    return categoria


@router.post(
    "",
    response_model=schemas.Categoria,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(seguridad.solo_admin)],
)
def crear_categoria(data: schemas.CategoriaCreate, db: Session = Depends(get_db)):
    return crud.create_categoria(db, data)


@router.put(
    "/{categoria_id}",
    response_model=schemas.Categoria,
    dependencies=[Depends(seguridad.solo_admin)],
)
def actualizar_categoria(
    categoria_id: int, data: schemas.CategoriaUpdate, db: Session = Depends(get_db)
):
    categoria = crud.get_categoria(db, categoria_id)
    if categoria is None:
        raise HTTPException(status_code=404, detail="Categoría no encontrada")
    return crud.update_categoria(db, categoria, data)


@router.delete(
    "/{categoria_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(seguridad.solo_admin)],
)
def eliminar_categoria(categoria_id: int, db: Session = Depends(get_db)):
    categoria = crud.get_categoria(db, categoria_id)
    if categoria is None:
        raise HTTPException(status_code=404, detail="Categoría no encontrada")

    # Si la categoría tiene productos, el DELETE rompería la llave foránea y
    # PostgreSQL devolvería un 500 sin explicación. Avisamos con un 409.
    n = crud.contar_productos_de_categoria(db, categoria_id)
    if n:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"No se puede eliminar la categoría '{categoria.nombre}': tiene "
                f"{n} producto(s) asociado(s). Muévelos a otra categoría primero."
            ),
        )

    crud.delete_categoria(db, categoria)
