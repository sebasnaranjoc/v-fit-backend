"""
Cuentas del negocio: cierre diario, semanal y mensual.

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

Periodos, de menor a mayor. Cada uno es la SUMA de los que tiene adentro, más
sus propias casillas:

    día  ──suma en──>  semana  ──suma en──>  mes

  * El DÍA: sus ventas y lo que se pagó ese día (domicilios, un gasto extra).
  * La SEMANA va de lunes a domingo y es la suma de sus 7 días. Encima tiene
    sus propias casillas para lo que se paga una vez a la semana.
  * El MES es la suma de las semanas que TERMINAN (su domingo) en ese mes.
    Octubre de 2026, por ejemplo, va del lunes 28 sep al domingo 25 oct.
    Encima tiene sus casillas para lo que se paga una vez al mes.

  Como cada nivel suma al de abajo tal cual, el mes siempre cuadra con sus
  semanas y la semana con sus días.

Estados:
  * sin_registrar: no se ha guardado nada (no hay fila en la tabla).
  * abierto: se puede editar; las ventas se calculan en vivo.
  * cerrado: no se edita; las ventas quedan congeladas en el momento del
    cierre. Si después cambia algo (se cancela una venta), la pantalla lo
    avisa con 'ventas_cambiaron' en vez de cambiar el resultado entregado.

Reglas para que los números cuadren:
  * Un día se puede cerrar desde ese mismo día (se cierra al final de la
    jornada); una semana, desde su domingo: antes le faltan ventas por entrar.
  * El cierre diario es opcional: al cerrar la semana, los días que no se
    hayan cerrado se cierran solos, con las ventas de ese momento.
  * Un mes solo se cierra cuando todas sus semanas están cerradas.
  * De arriba hacia abajo no se toca nada: una semana no se reabre si su mes
    está cerrado, y un día no se reabre NI SE EDITA si su semana está cerrada
    (sus gastos ya están sumados en ella).
  * A un periodo que todavía no empieza no se le cargan valores.

Lo que hace que un cierre cerrado sea de fiar (migración 09):
  * Queda FIJO de verdad. Además de la foto de las ventas, cada línea guarda
    si contaba como gasto o como ahorro al cerrar. Reclasificar un concepto
    después no reescribe la utilidad de los cierres ya entregados.
  * Deja RASTRO. Cada guardado, cierre y reapertura se anota en cierre_evento
    con quién lo hizo, cuándo y cómo quedó el resultado.
  * No se pisa. Las tres operaciones que escriben toman un candado, así que
    dos personas guardando a la vez no dejan un mes cerrado con una semana
    abierta ni dos filas del mismo periodo.
"""

from calendar import monthrange
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import Date, case, cast, func, text
from sqlalchemy.orm import Session, selectinload

from app import fechas, models, schemas

CERO = Decimal("0")

# Cuántos movimientos del registro se devuelven con el detalle de un cierre.
MAX_EVENTOS = 15

# Número cualquiera, pero fijo: identifica el candado de Cuentas en PostgreSQL
# (pg_advisory_xact_lock). Ver _candado().
_CANDADO_CUENTAS = 7_071_109

# De qué está hecho cada periodo: la semana de días, el mes de semanas.
_PARTE = {"semanal": "diario", "mensual": "semanal"}

_MESES = ("ene", "feb", "mar", "abr", "may", "jun",
          "jul", "ago", "sep", "oct", "nov", "dic")


class OperacionNoPermitida(ValueError):
    """El estado del cierre no permite la operación (el router responde 409)."""


# ------------------------------ Periodos ------------------------------
def periodo(periodicidad: str, dia: date) -> tuple[date, date]:
    """(primer día, último día) del día, la semana o el mes que contiene 'dia'."""
    if periodicidad == "diario":
        return dia, dia
    if periodicidad == "semanal":
        lunes = semana_de_dia(dia)
        return lunes, lunes + timedelta(days=6)
    primero = dia.replace(day=1)
    return primero, primero.replace(day=monthrange(dia.year, dia.month)[1])


def semana_de_dia(dia: date) -> date:
    """El lunes de la semana en la que cuenta un día."""
    return dia - timedelta(days=dia.weekday())


def dias_de_semana(lunes: date) -> list[date]:
    return [lunes + timedelta(days=i) for i in range(7)]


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


def _partes(periodicidad: str, inicio: date) -> list[date]:
    """Dónde empieza cada parte del periodo: sus días o sus semanas."""
    if periodicidad == "semanal":
        return dias_de_semana(inicio)
    if periodicidad == "mensual":
        return [lunes for lunes, _ in semanas_del_mes(inicio)]
    return []


def _rango_ventas(periodicidad: str, inicio: date) -> tuple[date, date]:
    """
    De qué día a qué día salen las ventas del periodo.

    En el día y en la semana son sus propias fechas. En el mes van del lunes
    de su primera semana al domingo de la última, y ese lunes puede caer en
    el mes anterior: enero de 2027 empieza el lunes 28 de dic.
    """
    if periodicidad == "mensual":
        semanas = semanas_del_mes(inicio)
        return semanas[0][0], semanas[-1][1]
    return periodo(periodicidad, inicio)


def _texto_semana(inicio: date, fin: date) -> str:
    """'6–12 oct' o '29 sep–5 oct'."""
    if inicio.month == fin.month:
        return f"{inicio.day}–{fin.day} {_MESES[fin.month - 1]}"
    return f"{inicio.day} {_MESES[inicio.month - 1]}–{fin.day} {_MESES[fin.month - 1]}"


def _texto_mes(primero: date) -> str:
    return f"{_MESES[primero.month - 1]} {primero.year}"


# ------------------------------- Ventas -------------------------------
def _ventas_por_dia(db: Session, inicio: date, fin: date) -> dict[date, schemas.VentasPeriodo]:
    """
    Las ventas de cada día del rango, calculadas en vivo. Los días sin ventas
    no aparecen.

    Mismo criterio que los reportes: las canceladas no cuentan, y el rango es
    [inicio 00:00, fin+1 00:00) para que PostgreSQL use ix_venta_fecha.
    """
    condiciones = [
        models.Venta.estado != schemas.ESTADO_CANCELADO,
        models.Venta.fecha >= datetime.combine(inicio, time.min),
        models.Venta.fecha < datetime.combine(fin + timedelta(days=1), time.min),
    ]
    dia = cast(models.Venta.fecha, Date)
    totales = (
        db.query(dia, func.count(models.Venta.id), func.sum(models.Venta.total))
        .filter(*condiciones)
        .group_by(dia)
        .all()
    )
    costos = {
        fecha: (costo, sin_costo)
        for fecha, costo, sin_costo in (
            db.query(
                dia,
                func.sum(models.DetalleVenta.costo_unitario * models.DetalleVenta.cantidad),
                func.sum(case((models.DetalleVenta.costo_unitario == 0, 1), else_=0)),
            )
            .join(models.Venta, models.DetalleVenta.venta_id == models.Venta.id)
            .filter(*condiciones)
            .group_by(dia)
            .all()
        )
    }
    por_dia = {}
    for fecha, n_ventas, total in totales:
        costo, sin_costo = costos.get(fecha, (None, None))
        ingresos = Decimal(total or 0)
        costo = Decimal(costo or 0)
        por_dia[fecha] = schemas.VentasPeriodo(
            n_ventas=n_ventas or 0,
            ingresos=ingresos,
            costo=costo,
            ganancia_bruta=ingresos - costo,
            lineas_sin_costo=int(sin_costo or 0),
        )
    return por_dia


def ventas_periodo(db: Session, inicio: date, fin: date) -> schemas.VentasPeriodo:
    """Ventas de un rango de días, calculadas en vivo."""
    return _sumar_ventas(list(_ventas_por_dia(db, inicio, fin).values()))


def _sumar_ventas(partes: list[schemas.VentasPeriodo]) -> schemas.VentasPeriodo:
    return schemas.VentasPeriodo(
        n_ventas=sum(p.n_ventas for p in partes),
        ingresos=sum((p.ingresos for p in partes), CERO),
        costo=sum((p.costo for p in partes), CERO),
        ganancia_bruta=sum((p.ganancia_bruta for p in partes), CERO),
        lineas_sin_costo=sum(p.lineas_sin_costo for p in partes),
    )


# ------------------------------- Cierres ------------------------------
_CON_LINEAS = selectinload(models.Cierre.gastos).selectinload(models.GastoCierre.concepto)


def _get_cierre(db: Session, periodicidad: str, inicio: date) -> models.Cierre | None:
    return (
        db.query(models.Cierre)
        .options(_CON_LINEAS)
        .filter(
            models.Cierre.periodicidad == periodicidad,
            models.Cierre.fecha_inicio == inicio,
        )
        .first()
    )


def _estado(cierre: models.Cierre | None) -> str:
    return cierre.estado if cierre is not None else schemas.ESTADO_SIN_REGISTRAR


def _cerrado(cierre: models.Cierre | None) -> bool:
    return cierre is not None and cierre.estado == schemas.ESTADO_CERRADO


def _es_ahorro(linea: models.GastoCierre) -> bool:
    """
    ¿Esta línea cuenta como ahorro (y no como gasto)?

    Si el cierre está cerrado, manda lo que se congeló al cerrar; si está
    abierto (es_ahorro en None), manda cómo esté el concepto hoy.
    """
    if linea.es_ahorro is not None:
        return linea.es_ahorro
    return linea.concepto.es_ahorro


def _sumar_gastos(gastos: list[models.GastoCierre]) -> tuple[Decimal, Decimal]:
    """(gastos, ahorro) de unas líneas."""
    gasto = sum((g.monto for g in gastos if not _es_ahorro(g)), CERO)
    ahorro = sum((g.monto for g in gastos if _es_ahorro(g)), CERO)
    return gasto, ahorro


class _Libro:
    """
    Todo lo que hay en la base entre dos días, leído UNA sola vez: las ventas
    en vivo de cada día y los cierres (diarios, semanales y mensuales) que
    empiezan en ese rango, con sus líneas.

    Con eso en memoria se arma cualquier periodo del rango sin volver a
    preguntarle a la base. Importa por el mes: son hasta 5 semanas y 35 días,
    y consultar cada uno por separado eran cientos de consultas por pantalla.

    Si se le pregunta por algo de fuera del rango (el mes de una semana, la
    semana de un día) lo busca directamente en la base.
    """

    def __init__(self, db: Session, desde: date, hasta: date):
        self._db = db
        self.desde, self.hasta = desde, hasta
        self._vivas = _ventas_por_dia(db, desde, hasta)
        cierres = (
            db.query(models.Cierre)
            .options(_CON_LINEAS)
            .filter(models.Cierre.fecha_inicio >= desde, models.Cierre.fecha_inicio <= hasta)
            .all()
        )
        self._cierres = {(c.periodicidad, c.fecha_inicio): c for c in cierres}

    def _adentro(self, dia: date) -> bool:
        return self.desde <= dia <= self.hasta

    # ---- Cierres ----
    def cierre(self, periodicidad: str, inicio: date) -> models.Cierre | None:
        if self._adentro(inicio):
            return self._cierres.get((periodicidad, inicio))
        return _get_cierre(self._db, periodicidad, inicio)

    def estado(self, periodicidad: str, inicio: date) -> str:
        return _estado(self.cierre(periodicidad, inicio))

    # ---- Ventas ----
    def reales(self, periodicidad: str, inicio: date) -> schemas.VentasPeriodo:
        """
        Las ventas tal como están AHORA en el sistema, sin mirar ninguna foto.

        Es contra lo que se compara un cierre cerrado para saber si quedó
        viejo. No sirve compararlo contra la suma de sus partes: un mes
        cerrado tiene todas sus semanas cerradas, así que sería comparar una
        foto con otra (nunca avisaría de una venta cancelada después).
        """
        desde, hasta = _rango_ventas(periodicidad, inicio)
        if not (self._adentro(desde) and self._adentro(hasta)):
            return ventas_periodo(self._db, desde, hasta)
        dias = (desde + timedelta(days=i) for i in range((hasta - desde).days + 1))
        return _sumar_ventas([self._vivas[d] for d in dias if d in self._vivas])

    def ventas(self, periodicidad: str, inicio: date) -> tuple[schemas.VentasPeriodo, bool]:
        """
        Las ventas que valen para el periodo, y si cambiaron desde que se cerró.

        Cerrado: la foto guardada al cerrar. Abierto: la suma de lo que vale
        cada una de sus partes (la foto de las cerradas, en vivo las
        abiertas), para que siempre cuadre con ellas. El día no tiene partes:
        abierto, son sus ventas en vivo.
        """
        cierre = self.cierre(periodicidad, inicio)
        if _cerrado(cierre):
            reales = self.reales(periodicidad, inicio)
            ingresos = cierre.ventas_total or CERO
            costo = cierre.costo_ventas or CERO
            foto = schemas.VentasPeriodo(
                n_ventas=cierre.n_ventas or 0,
                ingresos=ingresos,
                costo=costo,
                ganancia_bruta=ingresos - costo,
                lineas_sin_costo=reales.lineas_sin_costo,
            )
            cambiaron = (
                foto.n_ventas != reales.n_ventas
                or foto.ingresos != reales.ingresos
                or foto.costo != reales.costo
            )
            return foto, cambiaron

        parte = _PARTE.get(periodicidad)
        if parte is None:
            return self.reales(periodicidad, inicio), False
        return (
            _sumar_ventas([self.ventas(parte, i)[0] for i in _partes(periodicidad, inicio)]),
            False,
        )

    # ---- Gastos ----
    def lineas_de(self, periodicidad: str, inicio: date, de: str) -> list[models.GastoCierre]:
        """
        Las líneas de los cierres de tipo 'de' que hay dentro del periodo:
        las propias si es su mismo tipo, o las de sus partes (y las partes
        de sus partes) si es uno menor.
        """
        if periodicidad == de:
            cierre = self.cierre(periodicidad, inicio)
            return list(cierre.gastos) if cierre is not None else []
        parte = _PARTE.get(periodicidad)
        if parte is None:
            return []
        return [
            linea
            for i in _partes(periodicidad, inicio)
            for linea in self.lineas_de(parte, i, de)
        ]

    def gastos(self, periodicidad: str, inicio: date) -> tuple[Decimal, Decimal]:
        """(gastos, ahorro) del periodo: lo propio más lo de todas sus partes."""
        gasto = ahorro = CERO
        for de in schemas.PERIODICIDADES:
            g, a = _sumar_gastos(self.lineas_de(periodicidad, inicio, de))
            gasto += g
            ahorro += a
        return gasto, ahorro

    def parte(self, periodicidad: str, inicio: date) -> schemas.ParteDelCierre:
        """El periodo resumido en una fila: ventas, gastos y lo que dejó libre."""
        ventas, cambiaron = self.ventas(periodicidad, inicio)
        gasto, ahorro = self.gastos(periodicidad, inicio)
        return schemas.ParteDelCierre(
            fecha_inicio=inicio,
            fecha_fin=periodo(periodicidad, inicio)[1],
            estado=self.estado(periodicidad, inicio),
            n_ventas=ventas.n_ventas,
            ingresos=ventas.ingresos,
            ganancia_bruta=ventas.ganancia_bruta,
            gastos=gasto,
            ahorro=ahorro,
            disponible=ventas.ganancia_bruta - gasto - ahorro,
            ventas_cambiaron=cambiaron,
        )


def _libro(db: Session, periodicidad: str, inicio: date) -> _Libro:
    """El libro con justo lo que necesita un periodo."""
    return _Libro(db, *_rango_ventas(periodicidad, inicio))


def _por_concepto(
    db: Session, lineas: list[models.GastoCierre], periodicidad: str
) -> list[schemas.GastoDePartes]:
    """Unas líneas (todas de conceptos de la misma periodicidad) sumadas por concepto."""
    # Por concepto Y por clasificación: si un concepto se reclasificó entre
    # un cierre cerrado y otro, cada parte se suma donde le corresponde.
    por_concepto: dict[tuple[int, bool], schemas.GastoDePartes] = {}
    for linea in lineas:
        es_ahorro = _es_ahorro(linea)
        fila = por_concepto.setdefault(
            (linea.concepto_id, es_ahorro),
            schemas.GastoDePartes(
                concepto_id=linea.concepto_id,
                nombre=linea.concepto.nombre,
                es_ahorro=es_ahorro,
                monto=CERO,
            ),
        )
        fila.monto += linea.monto
    if not por_concepto:
        return []
    # Mismo orden que en su propio cierre (también los conceptos inactivos:
    # un cierre viejo puede tener uno que ya se retiró).
    orden = {c.id: (c.orden, c.nombre) for c in _todos_los_conceptos(db, periodicidad)}
    return sorted(
        por_concepto.values(), key=lambda f: orden.get(f.concepto_id, (999, f.nombre))
    )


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
    db: Session,
    periodicidad: str,
    inicio: date,
    cierre: models.Cierre | None,
    sugerir: bool = True,
) -> list[schemas.GrupoGasto]:
    """
    Cada concepto con sus líneas.

    Si el periodo aún no se ha guardado, los conceptos 'recurrentes' traen
    como sugerencia los valores del último cierre: el arriendo y el sueldo
    suelen parecerse de una semana a otra y así solo hay que corregirlos.
    Con sugerir=False no se sugiere nada (el periodo no se puede editar).
    """
    anterior = (
        _anterior(db, periodicidad, inicio) if cierre is None and sugerir else None
    )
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
        concepto_out = schemas.ConceptoGasto.model_validate(concepto)
        # En un cierre cerrado el concepto se muestra con la clasificación que
        # se congeló, no con la de hoy: es con la que se hicieron sus cuentas
        # (y con la que el dashboard arma el resumen).
        congelados = {g.es_ahorro for g in lineas_bd if g.es_ahorro is not None}
        if not sugerido and len(congelados) == 1:
            concepto_out.es_ahorro = congelados.pop()
        grupos.append(
            schemas.GrupoGasto(
                concepto=concepto_out,
                lineas=lineas,
                subtotal=sum((l.monto for l in lineas), CERO),
                sugerido=sugerido and bool(lineas),
            )
        )
    return grupos


# ------------------------------ Bloqueos ------------------------------
def _semana_cerrada(libro: _Libro, dia: date) -> str | None:
    """El aviso de que la semana de este día ya se cerró (None si sigue abierta)."""
    lunes = semana_de_dia(dia)
    if libro.estado("semanal", lunes) != schemas.ESTADO_CERRADO:
        return None
    return (
        f"La semana del {_texto_semana(lunes, lunes + timedelta(days=6))} ya está "
        "cerrada e incluye este día. Reabre primero la semana."
    )


def _bloqueo_edicion(libro: _Libro, periodicidad: str, inicio: date) -> str | None:
    """
    Por qué no se le pueden cargar valores a un periodo abierto (None si se puede).

    * Todavía no empieza. Sin esta regla se podían guardar borradores de
      cualquier fecha (del año 2090, por ejemplo), que luego se colaban de
      primeros en el historial tapando los cierres de verdad.
    * Es un día de una semana ya cerrada. Los gastos del día están sumados en
      la semana: cambiarlos cambiaría un resultado que ya quedó fijo.
    """
    if _rango_ventas(periodicidad, inicio)[0] > fechas.hoy():
        return "Este periodo todavía no empieza: aún no se le pueden cargar valores."
    if periodicidad == "diario":
        return _semana_cerrada(libro, inicio)
    return None


def _bloqueo_cierre(libro: _Libro, periodicidad: str, inicio: date) -> str | None:
    """Por qué no se puede cerrar el periodo (None si se puede)."""
    if _cerrado(libro.cierre(periodicidad, inicio)):
        return "Este periodo ya está cerrado."
    hoy = fechas.hoy()
    if _rango_ventas(periodicidad, inicio)[0] > hoy:
        return "Este periodo todavía no empieza."
    if periodicidad == "diario":
        # Se puede cerrar el mismo día (es lo normal: al terminar la jornada).
        return _semana_cerrada(libro, inicio)
    if periodicidad == "semanal":
        # Desde su domingo: cerrarla antes dejaba por fuera (de la semana y,
        # de paso, del mes) las ventas de los días que faltaban.
        domingo = inicio + timedelta(days=6)
        if domingo > hoy:
            return (
                f"Esta semana termina el domingo {domingo.day} de "
                f"{_MESES[domingo.month - 1]}: se puede cerrar desde ese día."
            )
        # No pide cerrar día por día: los que falten se cierran con ella.
    if periodicidad == "mensual":
        pendientes = [
            _texto_semana(lunes, domingo)
            for lunes, domingo in semanas_del_mes(inicio)
            if libro.estado("semanal", lunes) != schemas.ESTADO_CERRADO
        ]
        if pendientes:
            return "Primero cierra las semanas: " + ", ".join(pendientes) + "."
    return None


def _bloqueo_reapertura(libro: _Libro, periodicidad: str, inicio: date) -> str | None:
    """Por qué no se puede reabrir el periodo (None si se puede)."""
    if not _cerrado(libro.cierre(periodicidad, inicio)):
        return "Este periodo no está cerrado."
    if periodicidad == "diario":
        return _semana_cerrada(libro, inicio)
    if periodicidad == "semanal":
        mes = mes_de_semana(inicio)
        if libro.estado("mensual", mes) == schemas.ESTADO_CERRADO:
            return (
                f"El mes de {_texto_mes(mes)} ya está cerrado e incluye esta "
                "semana. Reabre primero el mes."
            )
    return None


# ------------------------------- Detalle ------------------------------
def detalle(db: Session, periodicidad: str, dia: date) -> schemas.CierreDetalle:
    """Todo lo que necesita la pantalla para el periodo que contiene 'dia'."""
    inicio, fin = periodo(periodicidad, dia)
    libro = _libro(db, periodicidad, inicio)
    cierre = libro.cierre(periodicidad, inicio)
    ventas, cambiaron = libro.ventas(periodicidad, inicio)
    bloqueo_edicion = (
        None if _cerrado(cierre) else _bloqueo_edicion(libro, periodicidad, inicio)
    )
    grupos = _grupos(db, periodicidad, inicio, cierre, sugerir=bloqueo_edicion is None)

    # Los totales son de lo GUARDADO. Las sugerencias copiadas del periodo
    # anterior todavía no son de nadie: el dashboard las muestra en las
    # casillas y las suma en su resumen mientras se revisan, pero aquí no
    # cuentan. Así este número es el mismo que da la tabla de semanas del mes
    # y el historial, que también miran solo lo guardado.
    guardados = [g for g in grupos if not g.sugerido]
    gasto = sum((g.subtotal for g in guardados if not g.concepto.es_ahorro), CERO)
    ahorro = sum((g.subtotal for g in guardados if g.concepto.es_ahorro), CERO)

    # Encima de lo propio, lo que dejó cada parte: los días de la semana o
    # las semanas del mes (que ya traen sumados sus propios días).
    tipo_parte = _PARTE.get(periodicidad)
    partes = [libro.parte(tipo_parte, i) for i in _partes(periodicidad, inicio)]
    gasto += sum((p.gastos for p in partes), CERO)
    ahorro += sum((p.ahorro for p in partes), CERO)

    gastos_semanales: list[schemas.GastoDePartes] = []
    gastos_diarios: list[schemas.GastoDePartes] = []
    if periodicidad == "mensual":
        gastos_semanales = _por_concepto(
            db, libro.lineas_de(periodicidad, inicio, "semanal"), "semanal"
        )
    if periodicidad != "diario":
        gastos_diarios = _por_concepto(
            db, libro.lineas_de(periodicidad, inicio, "diario"), "diario"
        )

    utilidad = ventas.ganancia_bruta - gasto
    hoy = fechas.hoy()
    ventas_desde, ventas_hasta = _rango_ventas(periodicidad, inicio)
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
        semanas=partes if periodicidad == "mensual" else [],
        gastos_semanales=gastos_semanales,
        dias=partes if periodicidad == "semanal" else [],
        gastos_diarios=gastos_diarios,
        totales=schemas.TotalesCierre(
            gastos=gasto, utilidad=utilidad, ahorro=ahorro, disponible=utilidad - ahorro
        ),
        bloqueo_cierre=_bloqueo_cierre(libro, periodicidad, inicio),
        bloqueo_reapertura=_bloqueo_reapertura(libro, periodicidad, inicio),
        bloqueo_edicion=bloqueo_edicion,
        eventos=_eventos(db, cierre),
    )


# ------------------------- Registro y candado -------------------------
def _eventos(db: Session, cierre: models.Cierre | None) -> list[schemas.CierreEvento]:
    """Los últimos movimientos del cierre, del más reciente al más viejo."""
    if cierre is None or cierre.id is None:
        return []
    filas = (
        db.query(models.CierreEvento)
        .filter(models.CierreEvento.cierre_id == cierre.id)
        .order_by(models.CierreEvento.id.desc())
        .limit(MAX_EVENTOS)
        .all()
    )
    return [schemas.CierreEvento.model_validate(f) for f in filas]


def _anotar(
    db: Session,
    cierre: models.Cierre,
    accion: str,
    usuario: models.Usuario | None,
    *,
    ventas: Decimal,
    gastos: Decimal,
    ahorro: Decimal,
    disponible: Decimal,
) -> None:
    """Agrega un movimiento al registro del cierre, SIN hacer commit."""
    db.add(
        models.CierreEvento(
            cierre=cierre,
            accion=accion,
            usuario_id=usuario.id if usuario is not None else None,
            usuario_nombre=usuario.nombre if usuario is not None else None,
            ventas_total=ventas,
            gastos=gastos,
            ahorro=ahorro,
            disponible=disponible,
        )
    )


def _anotar_resultado(
    db: Session,
    cierre: models.Cierre,
    accion: str,
    usuario: models.Usuario | None,
    resultado: schemas.CierreDetalle,
) -> None:
    """Anota el movimiento con los números que muestra el detalle del cierre."""
    _anotar(
        db,
        cierre,
        accion,
        usuario,
        ventas=resultado.ventas.ingresos,
        gastos=resultado.totales.gastos,
        ahorro=resultado.totales.ahorro,
        disponible=resultado.totales.disponible,
    )


def _candado(db: Session) -> None:
    """
    Hace que guardar, cerrar y reabrir pasen de a uno.

    Las tres leen el estado de varios cierres y luego escriben. Sin esto, dos
    peticiones a la vez podían ver cada una el estado viejo de la otra: cerrar
    un mes mientras alguien reabría una de sus semanas dejaba un mes cerrado
    con una semana abierta, y dos primeros guardados del mismo periodo
    terminaban en un error 500 por la restricción de unicidad.

    El candado es de PostgreSQL y dura lo que dure la transacción: se suelta
    solo con el commit o el rollback. Solo frena a otra operación de Cuentas;
    las ventas y las consultas siguen como si nada.
    """
    db.execute(text("SELECT pg_advisory_xact_lock(:clave)"), {"clave": _CANDADO_CUENTAS})


# ------------------------------ Escritura -----------------------------
def _aplicar(
    db: Session,
    periodicidad: str,
    dia: date,
    data: schemas.CierreGuardar,
    congelar: bool = False,
) -> models.Cierre:
    """
    Crea o actualiza el cierre con las líneas recibidas, SIN hacer commit.

    Con congelar=True (al cerrar) cada línea guarda si su concepto era gasto
    o ahorro en ese momento.
    """
    inicio, fin = periodo(periodicidad, dia)
    libro = _libro(db, periodicidad, inicio)
    cierre = libro.cierre(periodicidad, inicio)
    if _cerrado(cierre):
        raise OperacionNoPermitida(
            "Este periodo está cerrado. Reábrelo para hacer cambios."
        )
    bloqueo = _bloqueo_edicion(libro, periodicidad, inicio)
    if bloqueo:
        raise OperacionNoPermitida(bloqueo)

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
            es_ahorro=conceptos[linea.concepto_id].es_ahorro if congelar else None,
        )
        for linea in data.lineas
        if linea.monto > 0
    ]
    cierre.notas = (data.notas or "").strip() or None
    return cierre


def _fijar(cierre: models.Cierre, foto: schemas.VentasPeriodo) -> None:
    """Deja el cierre cerrado, con la foto de sus ventas."""
    cierre.ventas_total = foto.ingresos
    cierre.costo_ventas = foto.costo
    cierre.n_ventas = foto.n_ventas
    cierre.estado = schemas.ESTADO_CERRADO
    cierre.cerrado_en = func.now()


def _cerrar_dias(db: Session, lunes: date, usuario: models.Usuario | None) -> None:
    """
    Cierra los días de la semana que todavía no lo estén, SIN hacer commit.

    El cierre diario es opcional, pero una semana cerrada tiene que estar
    hecha de días cerrados: así cada día queda con su propia foto, la semana
    es exactamente la suma de ellas, y si después se cancela una venta se
    sabe de qué día era. Los días que nadie tocó quedan cerrados sin gastos.
    """
    libro = _Libro(db, lunes, lunes + timedelta(days=6))
    cerrados_ahora = []
    for dia in dias_de_semana(lunes):
        cierre = libro.cierre("diario", dia)
        if _cerrado(cierre):
            continue
        if cierre is None:
            cierre = models.Cierre(
                periodicidad="diario",
                fecha_inicio=dia,
                fecha_fin=dia,
                estado=schemas.ESTADO_ABIERTO,
            )
            db.add(cierre)
        for linea in cierre.gastos:
            linea.es_ahorro = linea.concepto.es_ahorro
        _fijar(cierre, libro.reales("diario", dia))
        cerrados_ahora.append((cierre, dia))
    if not cerrados_ahora:
        return

    db.flush()
    db.expire_all()
    libro = _Libro(db, lunes, lunes + timedelta(days=6))
    for cierre, dia in cerrados_ahora:
        fila = libro.parte("diario", dia)
        _anotar(
            db,
            cierre,
            schemas.ACCION_CERRADO,
            usuario,
            ventas=fila.ingresos,
            gastos=fila.gastos,
            ahorro=fila.ahorro,
            disponible=fila.disponible,
        )


def _terminar(
    db: Session,
    cierre: models.Cierre,
    accion: str,
    usuario: models.Usuario | None,
    periodicidad: str,
    dia: date,
) -> schemas.CierreDetalle:
    """
    Anota el movimiento con el resultado que dejó, confirma y devuelve el detalle.

    El movimiento va en la MISMA transacción que el cambio: o quedan los dos,
    o no queda ninguno. Para saber "cómo quedó" se manda el cambio a la base
    (flush) y se arma el detalle antes del commit.
    """
    db.flush()
    db.expire_all()
    _anotar_resultado(db, cierre, accion, usuario, detalle(db, periodicidad, dia))
    db.commit()
    db.expire_all()
    return detalle(db, periodicidad, dia)


def guardar(
    db: Session,
    periodicidad: str,
    dia: date,
    data: schemas.CierreGuardar,
    usuario: models.Usuario | None = None,
) -> schemas.CierreDetalle:
    """Guarda el periodo como borrador (abierto)."""
    _candado(db)
    cierre = _aplicar(db, periodicidad, dia, data)
    return _terminar(db, cierre, schemas.ACCION_GUARDADO, usuario, periodicidad, dia)


def cerrar(
    db: Session,
    periodicidad: str,
    dia: date,
    data: schemas.CierreGuardar,
    usuario: models.Usuario | None = None,
) -> schemas.CierreDetalle:
    """Guarda lo último que hay en pantalla y cierra el periodo, todo junto."""
    _candado(db)
    inicio, _ = periodo(periodicidad, dia)
    bloqueo = _bloqueo_cierre(_libro(db, periodicidad, inicio), periodicidad, inicio)
    if bloqueo:
        raise OperacionNoPermitida(bloqueo)

    cierre = _aplicar(db, periodicidad, dia, data, congelar=True)
    if periodicidad == "semanal":
        _cerrar_dias(db, inicio, usuario)

    # La foto se toma con todo ya en la base y ANTES de marcarlo cerrado: es
    # la suma de lo que valen sus partes en este momento (en la semana, las
    # fotos de sus 7 días, que acaban de quedar cerrados).
    db.flush()
    db.expire_all()
    foto, _ = _libro(db, periodicidad, inicio).ventas(periodicidad, inicio)
    _fijar(cierre, foto)
    return _terminar(db, cierre, schemas.ACCION_CERRADO, usuario, periodicidad, dia)


def reabrir(
    db: Session,
    periodicidad: str,
    dia: date,
    usuario: models.Usuario | None = None,
) -> schemas.CierreDetalle:
    """
    Vuelve a abrir un cierre: las ventas vuelven a calcularse en vivo.

    Solo se reabre ese cierre. Sus partes siguen como estaban: reabrir una
    semana no reabre sus días (para corregir uno, se reabre después ese día).
    """
    _candado(db)
    inicio, _ = periodo(periodicidad, dia)
    libro = _libro(db, periodicidad, inicio)
    bloqueo = _bloqueo_reapertura(libro, periodicidad, inicio)
    if bloqueo:
        raise OperacionNoPermitida(bloqueo)
    cierre = libro.cierre(periodicidad, inicio)

    # Se anota ANTES de tocar nada, con el resultado que estaba fijo: reabrir
    # borra la foto de las ventas, y sin esto se perdía qué decía el cierre.
    _anotar_resultado(
        db, cierre, schemas.ACCION_REABIERTO, usuario, detalle(db, periodicidad, dia)
    )

    cierre.estado = schemas.ESTADO_ABIERTO
    cierre.ventas_total = cierre.costo_ventas = cierre.n_ventas = None
    cierre.cerrado_en = None
    # Abierto otra vez, la clasificación vuelve a ser la del concepto.
    for linea in cierre.gastos:
        linea.es_ahorro = None
    db.commit()
    db.expire_all()
    return detalle(db, periodicidad, dia)


# ------------------------------ Historial -----------------------------
def historial(
    db: Session, periodicidad: str, limite: int = 12
) -> list[schemas.CierreResumen]:
    """Los últimos cierres guardados, del más reciente al más viejo."""
    cierres = (
        db.query(models.Cierre.id, models.Cierre.fecha_inicio, models.Cierre.fecha_fin)
        .filter(models.Cierre.periodicidad == periodicidad)
        .order_by(models.Cierre.fecha_inicio.desc())
        .limit(limite)
        .all()
    )
    filas = []
    for cierre_id, inicio, fin in cierres:
        fila = _libro(db, periodicidad, inicio).parte(periodicidad, inicio)
        filas.append(
            schemas.CierreResumen(
                id=cierre_id,
                periodicidad=periodicidad,
                fecha_inicio=inicio,
                fecha_fin=fin,
                estado=fila.estado,
                ingresos=fila.ingresos,
                ganancia_bruta=fila.ganancia_bruta,
                gastos=fila.gastos,
                ahorro=fila.ahorro,
                disponible=fila.disponible,
            )
        )
    return filas
