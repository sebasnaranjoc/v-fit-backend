"""
Endpoints de Cuentas: cierre diario, semanal y mensual, y su catálogo de conceptos.

Toda la lógica (periodos, sugerencias, reglas de cierre) está en
app/cuentas.py; aquí solo se traducen sus errores a HTTP:
  ValueError            -> 400 (datos inválidos)
  OperacionNoPermitida  -> 409 (el estado del cierre no lo permite)

Los periodos se piden con CUALQUIER día que caiga dentro: ?fecha=2026-10-29
devuelve ese día, la semana del lunes 26 al domingo 1 o el mes de octubre,
según la periodicidad de la ruta. Sin fecha, el periodo de hoy.
"""

from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import crud, cuentas, fechas, models, schemas, seguridad
from app.database import get_db

# Desde cuándo se aceptan periodos. El negocio no tiene cuentas anteriores, y
# sin un piso (y un techo: ver _dia) una fecha como 9999-12-31 desbordaba las
# cuentas de fechas y respondía un error 500.
FECHA_MINIMA = date(2000, 1, 1)

# Arriendo, sueldos y lo que le queda al dueño: nada de esto es del mostrador.
# Los endpoints que ESCRIBEN piden además el usuario (la misma dependencia;
# FastAPI la resuelve una sola vez por petición) para anotar quién fue.
router = APIRouter(
    prefix="/cuentas",
    tags=["Cuentas"],
    dependencies=[Depends(seguridad.solo_admin)],
)


def _dia(fecha: date | None = None) -> date:
    """
    El día que identifica el periodo pedido (?fecha=...); sin fecha, hoy.

    Se usa como dependencia en todos los endpoints de cierres, así el rango
    permitido se valida en un solo sitio.
    """
    hoy = fechas.hoy()
    if fecha is None:
        return hoy
    if fecha < FECHA_MINIMA or fecha > hoy + timedelta(days=366):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"La fecha debe estar entre el {FECHA_MINIMA:%d/%m/%Y} y un año "
                "después de hoy."
            ),
        )
    return fecha


def _ejecutar(db: Session, operacion, *args, **kwargs):
    """Corre una operación de app/cuentas.py convirtiendo sus errores en HTTP."""
    try:
        return operacion(db, *args, **kwargs)
    except cuentas.OperacionNoPermitida as error:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(error))
    except ValueError as error:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(error))
    except IntegrityError:
        # No debería pasar (las operaciones que escriben van de a una, ver
        # cuentas._candado), pero si la base rechaza el cambio es preferible
        # un mensaje que se entienda a un error 500.
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Este periodo cambió mientras lo guardabas. Recarga la página e inténtalo otra vez.",
        )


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
    dia: date = Depends(_dia),
    db: Session = Depends(get_db),
):
    """
    El cierre del periodo que contiene 'fecha'.

    Siempre responde, aunque no se haya guardado nada: en ese caso llega con
    estado 'sin_registrar' y con los valores del periodo anterior sugeridos.
    """
    return cuentas.detalle(db, periodicidad, dia)


@router.put("/{periodicidad}", response_model=schemas.CierreDetalle)
def guardar_cierre(
    periodicidad: schemas.Periodicidad,
    data: schemas.CierreGuardar,
    dia: date = Depends(_dia),
    db: Session = Depends(get_db),
    usuario: models.Usuario = Depends(seguridad.solo_admin),
):
    """Guarda los valores como borrador: el periodo sigue abierto."""
    return _ejecutar(db, cuentas.guardar, periodicidad, dia, data, usuario=usuario)


@router.post("/{periodicidad}/cerrar", response_model=schemas.CierreDetalle)
def cerrar_cierre(
    periodicidad: schemas.Periodicidad,
    data: schemas.CierreGuardar,
    dia: date = Depends(_dia),
    db: Session = Depends(get_db),
    usuario: models.Usuario = Depends(seguridad.solo_admin),
):
    """Guarda lo que hay en pantalla y cierra el periodo en un solo paso."""
    return _ejecutar(db, cuentas.cerrar, periodicidad, dia, data, usuario=usuario)


@router.post("/{periodicidad}/reabrir", response_model=schemas.CierreDetalle)
def reabrir_cierre(
    periodicidad: schemas.Periodicidad,
    dia: date = Depends(_dia),
    db: Session = Depends(get_db),
    usuario: models.Usuario = Depends(seguridad.solo_admin),
):
    """Vuelve a abrir un cierre para corregirlo."""
    return _ejecutar(db, cuentas.reabrir, periodicidad, dia, usuario=usuario)
