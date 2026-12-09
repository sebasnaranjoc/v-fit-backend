"""
Cuentas del negocio: cierre semanal y cierre mensual.

Responde la pregunta que las ventas solas no responden: después de pagar el
arriendo, los sueldos y lo demás, ¿cuánto quedó?

--------------------------------------------------------------------------
Cómo se arma un cierre
--------------------------------------------------------------------------
    Ventas                          (las del sistema, sin las canceladas)
  - Costo de la mercancía vendida   (el costo guardado en cada línea)
  = Ganancia en ventas
  - Gastos                          (arriendo, sueldo, gastos extra...)
  = Utilidad
  - Ahorros                         (se aparta: no es un gasto)
  = Disponible                      (lo que queda libre)

Periodos:
  * La SEMANA va de lunes a domingo: se cierra el fin de semana.
  * El MES es la SUMA DE SUS SEMANAS: las que TERMINAN (su domingo) en ese
    mes. Octubre de 2026, por ejemplo, va del lunes 28 sep al domingo 25 oct.
    Ventas, ganancia y lo pagado en cada semana se suman tal cual, así que el
    mes siempre cuadra con sus semanas. Encima de eso, el mes tiene sus
    propias casillas para lo que se paga una vez al mes.

Estados:
  * sin_registrar: no se ha guardado nada (no hay fila en la tabla).
  * abierto: se puede editar; las ventas se calculan en vivo.
  * cerrado: no se edita; las ventas quedan congeladas en el momento del
    cierre. Si después cambia algo (se cancela una venta), la pantalla lo
    avisa con 'ventas_cambiaron' en vez de cambiar el resultado entregado.

Reglas para que los números cuadren:
  * Un mes solo se cierra cuando todas sus semanas están cerradas.
  * Una semana no se reabre si su mes ya está cerrado.
"""

from calendar import monthrange
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import case, func
from sqlalchemy.orm import Session, selectinload

from app import fechas, models, schemas

CERO = Decimal("0")

_MESES = ("ene", "feb", "mar", "abr", "may", "jun",
          "jul", "ago", "sep", "oct", "nov", "dic")


class OperacionNoPermitida(ValueError):
    """El estado del cierre no permite la operación (el router responde 409)."""


# ------------------------------ Periodos ------------------------------
def periodo(periodicidad: str, dia: date) -> tuple[date, date]:
    """(primer día, último día) de la semana o el mes que contiene 'dia'."""
    if periodicidad == "semanal":
        lunes = dia - timedelta(days=dia.weekday())
        return lunes, lunes + timedelta(days=6)
    primero = dia.replace(day=1)
    return primero, primero.replace(day=monthrange(dia.year, dia.month)[1])


def semanas_del_mes(primero: date) -> list[tuple[date, date]]:
    """Las semanas (lunes, domingo) cuyo domingo cae dentro del mes."""
    _, ultimo = periodo("mensual", primero)
    domingo = primero + timedelta(days=(6 - primero.weekday()))
    semanas = []
    while domingo <= ultimo:
        semanas.append((domingo - timedelta(days=6), domingo))
        domingo += timedelta(days=7)
    return semanas


def mes_de_semana(lunes: date) -> date:
    """El día 1 del mes en el que cuenta una semana: el de su domingo."""
    return (lunes + timedelta(days=6)).replace(day=1)


def _texto_semana(inicio: date, fin: date) -> str:
    """'6–12 oct' o '29 sep–5 oct'."""
    if inicio.month == fin.month:
        return f"{inicio.day}–{fin.day} {_MESES[fin.month - 1]}"
    return f"{inicio.day} {_MESES[inicio.month - 1]}–{fin.day} {_MESES[fin.month - 1]}"


def _texto_mes(primero: date) -> str:
    return f"{_MESES[primero.month - 1]} {primero.year}"


# ------------------------------- Ventas -------------------------------
def ventas_periodo(db: Session, inicio: date, fin: date) -> schemas.VentasPeriodo:
    """
    Ventas del periodo, calculadas en vivo.

    Mismo criterio que los reportes: las canceladas no cuentan, y el rango es
    [inicio 00:00, fin+1 00:00) para que PostgreSQL use ix_venta_fecha.
    """
    condiciones = [
        models.Venta.estado != schemas.ESTADO_CANCELADO,
        models.Venta.fecha >= datetime.combine(inicio, time.min),
        models.Venta.fecha < datetime.combine(fin + timedelta(days=1), time.min),
    ]
    n_ventas, total = (
        db.query(func.count(models.Venta.id), func.sum(models.Venta.total))
        .filter(*condiciones)
        .one()
    )
    costo, sin_costo = (
        db.query(
            func.sum(models.DetalleVenta.costo_unitario * models.DetalleVenta.cantidad),
            func.sum(case((models.DetalleVenta.costo_unitario == 0, 1), else_=0)),
        )
        .join(models.Venta, models.DetalleVenta.venta_id == models.Venta.id)
        .filter(*condiciones)
        .one()
    )
    ingresos = Decimal(total or 0)
    costo = Decimal(costo or 0)
    return schemas.VentasPeriodo(
        n_ventas=n_ventas or 0,
        ingresos=ingresos,
        costo=costo,
        ganancia_bruta=ingresos - costo,
        lineas_sin_costo=int(sin_costo or 0),
    )


def _sumar_ventas(partes: list[schemas.VentasPeriodo]) -> schemas.VentasPeriodo:
    return schemas.VentasPeriodo(
        n_ventas=sum(p.n_ventas for p in partes),
        ingresos=sum((p.ingresos for p in partes), CERO),
        costo=sum((p.costo for p in partes), CERO),
        ganancia_bruta=sum((p.ganancia_bruta for p in partes), CERO),
        lineas_sin_costo=sum(p.lineas_sin_costo for p in partes),
    )


def _ventas_actuales(
    db: Session, periodicidad: str, inicio: date, fin: date
) -> schemas.VentasPeriodo:
    """
    Las ventas que le corresponden hoy al periodo.

    Semana: las del lunes al domingo. Mes: la suma de lo que vale cada una de
    sus semanas (la foto de las cerradas, en vivo las abiertas), para que el
    mes cuadre siempre con lo que dicen las semanas.
    """
    if periodicidad == "semanal":
        return ventas_periodo(db, inicio, fin)
    partes = []
    for lunes, domingo in semanas_del_mes(inicio):
        ventas, _ = _ventas_de(db, _get_cierre(db, "semanal", lunes), "semanal", lunes, domingo)
        partes.append(ventas)
    return _sumar_ventas(partes)


def _ventas_de(
    db: Session, cierre: models.Cierre | None, periodicidad: str, inicio: date, fin: date
) -> tuple[schemas.VentasPeriodo, bool]:
    """
    Las ventas que valen para el cierre, y si cambiaron desde que se cerró.

    Abierto: en vivo. Cerrado: la foto guardada al cerrar.
    """
    en_vivo = _ventas_actuales(db, periodicidad, inicio, fin)
    if cierre is None or cierre.estado != schemas.ESTADO_CERRADO:
        return en_vivo, False

    ingresos = cierre.ventas_total or CERO
    costo = cierre.costo_ventas or CERO
    foto = schemas.VentasPeriodo(
        n_ventas=cierre.n_ventas or 0,
        ingresos=ingresos,
        costo=costo,
        ganancia_bruta=ingresos - costo,
        lineas_sin_costo=en_vivo.lineas_sin_costo,
    )
    cambiaron = (
        foto.n_ventas != en_vivo.n_ventas
        or foto.ingresos != en_vivo.ingresos
        or foto.costo != en_vivo.costo
    )
    return foto, cambiaron


# ------------------------------- Cierres ------------------------------
def _get_cierre(db: Session, periodicidad: str, inicio: date) -> models.Cierre | None:
    return (
        db.query(models.Cierre)
        .options(selectinload(models.Cierre.gastos).selectinload(models.GastoCierre.concepto))
        .filter(
            models.Cierre.periodicidad == periodicidad,
            models.Cierre.fecha_inicio == inicio,
        )
        .first()
    )


def _estado(cierre: models.Cierre | None) -> str:
    return cierre.estado if cierre is not None else schemas.ESTADO_SIN_REGISTRAR


def _sumar_gastos(gastos: list[models.GastoCierre]) -> tuple[Decimal, Decimal]:
    """(gastos, ahorro) de las líneas de un cierre."""
    gasto = sum((g.monto for g in gastos if not g.concepto.es_ahorro), CERO)
    ahorro = sum((g.monto for g in gastos if g.concepto.es_ahorro), CERO)
    return gasto, ahorro


def _semanas(
    db: Session, primero: date
) -> tuple[list[schemas.SemanaDelMes], list[schemas.GastoSemanalDelMes]]:
    """Las semanas del mes con sus totales, y sus gastos sumados por concepto."""
    semanas: list[schemas.SemanaDelMes] = []
    por_concepto: dict[int, schemas.GastoSemanalDelMes] = {}

    for lunes, domingo in semanas_del_mes(primero):
        cierre = _get_cierre(db, "semanal", lunes)
        ventas, _ = _ventas_de(db, cierre, "semanal", lunes, domingo)
        lineas = cierre.gastos if cierre is not None else []
        gasto, ahorro = _sumar_gastos(lineas)
        semanas.append(
            schemas.SemanaDelMes(
                fecha_inicio=lunes,
                fecha_fin=domingo,
                estado=_estado(cierre),
                ingresos=ventas.ingresos,
                ganancia_bruta=ventas.ganancia_bruta,
                gastos=gasto,
                ahorro=ahorro,
                disponible=ventas.ganancia_bruta - gasto - ahorro,
            )
        )
        for linea in lineas:
            fila = por_concepto.setdefault(
                linea.concepto_id,
                schemas.GastoSemanalDelMes(
                    concepto_id=linea.concepto_id,
                    nombre=linea.concepto.nombre,
                    es_ahorro=linea.concepto.es_ahorro,
                    monto=CERO,
                ),
            )
            fila.monto += linea.monto

    # Mismo orden que en el cierre semanal.
    orden = {c.id: (c.orden, c.nombre) for c in _conceptos(db, "semanal", None)}
    gastos_semanales = sorted(
        por_concepto.values(), key=lambda f: orden.get(f.concepto_id, (999, f.nombre))
    )
    return semanas, gastos_semanales


def _conceptos(
    db: Session, periodicidad: str, cierre: models.Cierre | None
) -> list[models.ConceptoGasto]:
    """Los conceptos activos, más los inactivos que este cierre ya usa."""
    usados = {g.concepto_id for g in cierre.gastos} if cierre is not None else set()
    return [
        c
        for c in _todos_los_conceptos(db, periodicidad)
        if c.activo or c.id in usados
    ]


def _todos_los_conceptos(db: Session, periodicidad: str) -> list[models.ConceptoGasto]:
    return (
        db.query(models.ConceptoGasto)
        .filter(models.ConceptoGasto.periodicidad == periodicidad)
        .order_by(models.ConceptoGasto.orden, models.ConceptoGasto.nombre)
        .all()
    )


def _anterior(db: Session, periodicidad: str, inicio: date) -> models.Cierre | None:
    """El último cierre guardado antes de este periodo (para sugerir valores)."""
    return (
        db.query(models.Cierre)
        .options(selectinload(models.Cierre.gastos))
        .filter(
            models.Cierre.periodicidad == periodicidad,
            models.Cierre.fecha_inicio < inicio,
        )
        .order_by(models.Cierre.fecha_inicio.desc())
        .first()
    )


def _grupos(
    db: Session, periodicidad: str, inicio: date, cierre: models.Cierre | None
) -> list[schemas.GrupoGasto]:
    """
    Cada concepto con sus líneas.

    Si el periodo aún no se ha guardado, los conceptos 'recurrentes' traen
    como sugerencia los valores del último cierre: el arriendo y el sueldo
    suelen parecerse de una semana a otra y así solo hay que corregirlos.
    """
    anterior = _anterior(db, periodicidad, inicio) if cierre is None else None
    fuente = cierre or anterior
    grupos = []
    for concepto in _conceptos(db, periodicidad, cierre):
        sugerido = cierre is None
        if sugerido and not concepto.recurrente:
            lineas_bd = []
        else:
            lineas_bd = [
                g for g in (fuente.gastos if fuente else []) if g.concepto_id == concepto.id
            ]
        lineas = [
            schemas.LineaGasto(
                id=None if sugerido else g.id, descripcion=g.descripcion, monto=g.monto
            )
            for g in sorted(lineas_bd, key=lambda g: g.id)
        ]
        grupos.append(
            schemas.GrupoGasto(
                concepto=schemas.ConceptoGasto.model_validate(concepto),
                lineas=lineas,
                subtotal=sum((l.monto for l in lineas), CERO),
                sugerido=sugerido and bool(lineas),
            )
        )
    return grupos


def _bloqueo_cierre(
    db: Session, periodicidad: str, inicio: date, cierre: models.Cierre | None
) -> str | None:
    """Por qué no se puede cerrar el periodo (None si se puede)."""
    if cierre is not None and cierre.estado == schemas.ESTADO_CERRADO:
        return "Este periodo ya está cerrado."
    if inicio > fechas.hoy():
        return "Este periodo todavía no empieza."
    if periodicidad == "mensual":
        pendientes = [
            _texto_semana(lunes, domingo)
            for lunes, domingo in semanas_del_mes(inicio)
            if _estado(_get_cierre(db, "semanal", lunes)) != schemas.ESTADO_CERRADO
        ]
        if pendientes:
            return "Primero cierra las semanas: " + ", ".join(pendientes) + "."
    return None


def _bloqueo_reapertura(
    db: Session, periodicidad: str, inicio: date, cierre: models.Cierre | None
) -> str | None:
    """Por qué no se puede reabrir el periodo (None si se puede)."""
    if cierre is None or cierre.estado != schemas.ESTADO_CERRADO:
        return "Este periodo no está cerrado."
    if periodicidad == "semanal":
        mes = mes_de_semana(inicio)
        if _estado(_get_cierre(db, "mensual", mes)) == schemas.ESTADO_CERRADO:
            return (
                f"El mes de {_texto_mes(mes)} ya está cerrado e incluye esta "
                "semana. Reabre primero el mes."
            )
    return None


def detalle(db: Session, periodicidad: str, dia: date) -> schemas.CierreDetalle:
    """Todo lo que necesita la pantalla para el periodo que contiene 'dia'."""
    inicio, fin = periodo(periodicidad, dia)
    cierre = _get_cierre(db, periodicidad, inicio)
    ventas, cambiaron = _ventas_de(db, cierre, periodicidad, inicio, fin)
    grupos = _grupos(db, periodicidad, inicio, cierre)

    gasto = sum((g.subtotal for g in grupos if not g.concepto.es_ahorro), CERO)
    ahorro = sum((g.subtotal for g in grupos if g.concepto.es_ahorro), CERO)

    semanas: list[schemas.SemanaDelMes] = []
    gastos_semanales: list[schemas.GastoSemanalDelMes] = []
    if periodicidad == "mensual":
        semanas, gastos_semanales = _semanas(db, inicio)
        gasto += sum((s.gastos for s in semanas), CERO)
        ahorro += sum((s.ahorro for s in semanas), CERO)

    utilidad = ventas.ganancia_bruta - gasto
    hoy = fechas.hoy()
    if semanas:
        ventas_desde, ventas_hasta = semanas[0].fecha_inicio, semanas[-1].fecha_fin
    else:
        ventas_desde, ventas_hasta = inicio, fin
    return schemas.CierreDetalle(
        id=cierre.id if cierre else None,
        periodicidad=periodicidad,
        fecha_inicio=inicio,
        fecha_fin=fin,
        estado=_estado(cierre),
        notas=cierre.notas if cierre else None,
        cerrado_en=cierre.cerrado_en if cierre else None,
        es_actual=inicio <= hoy <= fin,
        terminado=ventas_hasta < hoy,
        ventas_desde=ventas_desde,
        ventas_hasta=ventas_hasta,
        ventas=ventas,
        ventas_cambiaron=cambiaron,
        grupos=grupos,
        semanas=semanas,
        gastos_semanales=gastos_semanales,
        totales=schemas.TotalesCierre(
            gastos=gasto, utilidad=utilidad, ahorro=ahorro, disponible=utilidad - ahorro
        ),
        bloqueo_cierre=_bloqueo_cierre(db, periodicidad, inicio, cierre),
        bloqueo_reapertura=_bloqueo_reapertura(db, periodicidad, inicio, cierre),
    )


def _aplicar(
    db: Session, periodicidad: str, dia: date, data: schemas.CierreGuardar
) -> models.Cierre:
    """Crea o actualiza el cierre con las líneas recibidas, SIN hacer commit."""
    inicio, fin = periodo(periodicidad, dia)
    cierre = _get_cierre(db, periodicidad, inicio)
    if cierre is not None and cierre.estado == schemas.ESTADO_CERRADO:
        raise OperacionNoPermitida(
            "Este periodo está cerrado. Reábrelo para hacer cambios."
        )

    conceptos = {c.id: c for c in _todos_los_conceptos(db, periodicidad)}
    for linea in data.lineas:
        if linea.concepto_id not in conceptos:
            raise ValueError(
                f"El concepto {linea.concepto_id} no existe o no es {periodicidad}."
            )

    if cierre is None:
        cierre = models.Cierre(
            periodicidad=periodicidad,
            fecha_inicio=inicio,
            fecha_fin=fin,
            estado=schemas.ESTADO_ABIERTO,
        )
        db.add(cierre)

    # Se reemplazan todas las líneas: la pantalla manda siempre el cierre
    # completo, así que no hay que cruzar ids para saber qué cambió.
    # Las casillas en cero o vacías no se guardan.
    cierre.gastos = [
        models.GastoCierre(
            concepto_id=linea.concepto_id,
            descripcion=(linea.descripcion or "").strip() or None,
            monto=linea.monto,
        )
        for linea in data.lineas
        if linea.monto > 0
    ]
    cierre.notas = (data.notas or "").strip() or None
    return cierre


def guardar(
    db: Session, periodicidad: str, dia: date, data: schemas.CierreGuardar
) -> schemas.CierreDetalle:
    """Guarda el periodo como borrador (abierto)."""
    _aplicar(db, periodicidad, dia, data)
    db.commit()
    db.expire_all()
    return detalle(db, periodicidad, dia)


def cerrar(
    db: Session, periodicidad: str, dia: date, data: schemas.CierreGuardar
) -> schemas.CierreDetalle:
    """Guarda lo último que hay en pantalla y cierra el periodo, todo junto."""
    inicio, fin = periodo(periodicidad, dia)
    bloqueo = _bloqueo_cierre(db, periodicidad, inicio, _get_cierre(db, periodicidad, inicio))
    if bloqueo:
        raise OperacionNoPermitida(bloqueo)

    cierre = _aplicar(db, periodicidad, dia, data)
    foto = _ventas_actuales(db, periodicidad, inicio, fin)
    cierre.ventas_total = foto.ingresos
    cierre.costo_ventas = foto.costo
    cierre.n_ventas = foto.n_ventas
    cierre.estado = schemas.ESTADO_CERRADO
    cierre.cerrado_en = func.now()
    db.commit()
    db.expire_all()
    return detalle(db, periodicidad, dia)


def reabrir(db: Session, periodicidad: str, dia: date) -> schemas.CierreDetalle:
    """Vuelve a abrir un cierre: las ventas vuelven a calcularse en vivo."""
    inicio, _ = periodo(periodicidad, dia)
    cierre = _get_cierre(db, periodicidad, inicio)
    bloqueo = _bloqueo_reapertura(db, periodicidad, inicio, cierre)
    if bloqueo:
        raise OperacionNoPermitida(bloqueo)

    cierre.estado = schemas.ESTADO_ABIERTO
    cierre.ventas_total = cierre.costo_ventas = cierre.n_ventas = None
    cierre.cerrado_en = None
    db.commit()
    db.expire_all()
    return detalle(db, periodicidad, dia)


def historial(
    db: Session, periodicidad: str, limite: int = 12
) -> list[schemas.CierreResumen]:
    """Los últimos cierres guardados, del más reciente al más viejo."""
    cierres = (
        db.query(models.Cierre)
        .options(selectinload(models.Cierre.gastos).selectinload(models.GastoCierre.concepto))
        .filter(models.Cierre.periodicidad == periodicidad)
        .order_by(models.Cierre.fecha_inicio.desc())
        .limit(limite)
        .all()
    )
    filas = []
    for cierre in cierres:
        ventas, _ = _ventas_de(db, cierre, periodicidad, cierre.fecha_inicio, cierre.fecha_fin)
        gasto, ahorro = _sumar_gastos(cierre.gastos)
        if periodicidad == "mensual":
            semanas, _ = _semanas(db, cierre.fecha_inicio)
            gasto += sum((s.gastos for s in semanas), CERO)
            ahorro += sum((s.ahorro for s in semanas), CERO)
        utilidad = ventas.ganancia_bruta - gasto
        filas.append(
            schemas.CierreResumen(
                id=cierre.id,
                periodicidad=periodicidad,
                fecha_inicio=cierre.fecha_inicio,
                fecha_fin=cierre.fecha_fin,
                estado=cierre.estado,
                ingresos=ventas.ingresos,
                ganancia_bruta=ventas.ganancia_bruta,
                gastos=gasto,
                ahorro=ahorro,
                disponible=utilidad - ahorro,
            )
        )
    return filas
