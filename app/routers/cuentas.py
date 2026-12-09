"""
Endpoints de Cuentas: cierre semanal, cierre mensual y su catálogo de conceptos.

Toda la lógica (periodos, sugerencias, reglas de cierre) está en
app/cuentas.py; aquí solo se traducen sus errores a HTTP:
  ValueError            -> 400 (datos inválidos)
  OperacionNoPermitida  -> 409 (el estado del cierre no lo permite)

Los periodos se piden con CUALQUIER día que caiga dentro: ?fecha=2026-10-29
devuelve la semana del lunes 26 al domingo 1. Sin fecha, el periodo de hoy.
"""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app import crud, cuentas, fechas, schemas, seguridad
from app.database import get_db

# Arriendo, sueldos y lo que le queda al dueño: nada de esto es del mostrador.
router = APIRouter(
    prefix="/cuentas",
    tags=["Cuentas"],
    dependencies=[Depends(seguridad.solo_admin)],
)


def _ejecutar(db: Session, operacion, *args):
    """Corre una operación de app/cuentas.py convirtiendo sus errores en HTTP."""
    try:
        return operacion(db, *args)
    except cuentas.OperacionNoPermitida as error:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(error))
    except ValueError as error:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(error))


# ---------------------------- Conceptos -----------------------------
# Van antes que /{periodicidad}: si no, "conceptos" se tomaría como una
# periodicidad y respondería 422.
@router.get("/conceptos", response_model=list[schemas.ConceptoGasto])
def listar_conceptos(
    periodicidad: schemas.Periodicidad | None = None, db: Session = Depends(get_db)
):
    """Todos los conceptos (también los inactivos), en el orden de pantalla."""
    return crud.get_conceptos_gasto(db, periodicidad)


@router.post(
    "/conceptos",
    response_model=schemas.ConceptoGasto,
    status_code=status.HTTP_201_CREATED,
)
def crear_concepto(data: schemas.ConceptoGastoCreate, db: Session = Depends(get_db)):
    if crud.get_concepto_gasto_por_nombre(db, data.periodicidad, data.nombre):
        raise HTTPException(
            status_code=400,
            detail=f"Ya existe un concepto {data.periodicidad} llamado '{data.nombre}'",
        )
    return crud.create_concepto_gasto(db, data)


@router.put("/conceptos/{concepto_id}", response_model=schemas.ConceptoGasto)
def actualizar_concepto(
    concepto_id: int, data: schemas.ConceptoGastoUpdate, db: Session = Depends(get_db)
):
    concepto = crud.get_concepto_gasto(db, concepto_id)
    if concepto is None:
        raise HTTPException(status_code=404, detail="Concepto no encontrado")
    if data.nombre is not None:
        otro = crud.get_concepto_gasto_por_nombre(db, concepto.periodicidad, data.nombre)
        if otro is not None and otro.id != concepto.id:
            raise HTTPException(
                status_code=400, detail=f"Ya existe otro concepto llamado '{data.nombre}'"
            )
    return crud.update_concepto_gasto(db, concepto, data)


@router.delete("/conceptos/{concepto_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_concepto(concepto_id: int, db: Session = Depends(get_db)):
    """Solo se borra si ningún cierre lo usa; si no, hay que desactivarlo."""
    concepto = crud.get_concepto_gasto(db, concepto_id)
    if concepto is None:
        raise HTTPException(status_code=404, detail="Concepto no encontrado")
    usos = crud.contar_gastos_de_concepto(db, concepto_id)
    if usos:
        raise HTTPException(
            status_code=409,
            detail=(
                f"'{concepto.nombre}' aparece en {usos} valor(es) de cierres "
                "anteriores. Desactívalo para que no salga en los cierres nuevos."
            ),
        )
    crud.delete_concepto_gasto(db, concepto)


# ----------------------------- Cierres ------------------------------
@router.get("/{periodicidad}/historial", response_model=list[schemas.CierreResumen])
def historial(
    periodicidad: schemas.Periodicidad,
    limite: int = Query(default=12, ge=1, le=60),
    db: Session = Depends(get_db),
):
    """Los últimos cierres guardados, del más reciente al más viejo."""
    return cuentas.historial(db, periodicidad, limite)


@router.get("/{periodicidad}", response_model=schemas.CierreDetalle)
def obtener_cierre(
    periodicidad: schemas.Periodicidad,
    fecha: date | None = None,
    db: Session = Depends(get_db),
):
    """
    El cierre del periodo que contiene 'fecha'.

    Siempre responde, aunque no se haya guardado nada: en ese caso llega con
    estado 'sin_registrar' y con los valores del periodo anterior sugeridos.
    """
    return cuentas.detalle(db, periodicidad, fecha or fechas.hoy())


@router.put("/{periodicidad}", response_model=schemas.CierreDetalle)
def guardar_cierre(
    periodicidad: schemas.Periodicidad,
    data: schemas.CierreGuardar,
    fecha: date | None = None,
    db: Session = Depends(get_db),
):
    """Guarda los valores como borrador: el periodo sigue abierto."""
    return _ejecutar(db, cuentas.guardar, periodicidad, fecha or fechas.hoy(), data)


@router.post("/{periodicidad}/cerrar", response_model=schemas.CierreDetalle)
def cerrar_cierre(
    periodicidad: schemas.Periodicidad,
    data: schemas.CierreGuardar,
    fecha: date | None = None,
    db: Session = Depends(get_db),
):
    """Guarda lo que hay en pantalla y cierra el periodo en un solo paso."""
    return _ejecutar(db, cuentas.cerrar, periodicidad, fecha or fechas.hoy(), data)


@router.post("/{periodicidad}/reabrir", response_model=schemas.CierreDetalle)
def reabrir_cierre(
    periodicidad: schemas.Periodicidad,
    fecha: date | None = None,
    db: Session = Depends(get_db),
):
    """Vuelve a abrir un cierre para corregirlo."""
    return _ejecutar(db, cuentas.reabrir, periodicidad, fecha or fechas.hoy())
