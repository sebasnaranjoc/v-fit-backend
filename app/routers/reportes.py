"""
Endpoints de reportes: las sumas las hace PostgreSQL, no el navegador.

Antes el dashboard descargaba TODAS las ventas con todos sus detalles y las
agregaba en JavaScript. Eso funciona con cientos de registros, pero con miles
significa mandar megabytes por la red y recalcular todo en cada pantalla.
Aquí lo resolvemos con GROUP BY, que es exactamente para lo que se eligió una
base de datos relacional.

Regla transversal: las ventas CANCELADAS no cuentan como ingreso ni como
ganancia en ningún reporte.
"""

from datetime import date, datetime, time, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import Date, cast, desc, distinct, func
from sqlalchemy.orm import Session

from app import fechas, models, schemas, seguridad
from app.database import get_db

router = APIRouter(
    prefix="/reportes",
    tags=["Reportes"],
    dependencies=[Depends(seguridad.usuario_actual)],
)


def _sin_ganancia(filas: list[schemas.FilaAgrupada]) -> list[schemas.FilaAgrupada]:
    """Borra la ganancia de un desglose, para el rol EMPLEADO."""
    for fila in filas:
        fila.ganancia = None
    return filas

CERO = Decimal("0")

# Los importes se devuelven con 2 decimales, como los guarda NUMERIC(10,2).
DOS_DECIMALES = Decimal("0.01")

# Debajo de este stock, un producto se considera "por agotarse".
UMBRAL_STOCK_BAJO = 5


def _condiciones(
    desde: date | None = None,
    hasta: date | None = None,
    metodo_pago_id: list[int] | None = None,
    cliente_id: int | None = None,
) -> list:
    """
    Construye el WHERE que comparten todas las consultas del resumen.

    Las fechas se comparan contra el rango [desde 00:00, hasta+1día 00:00) en
    lugar de usar DATE(fecha): así PostgreSQL puede aprovechar el índice
    ix_venta_fecha en vez de recorrer la tabla entera.
    """
    condiciones = [models.Venta.estado != schemas.ESTADO_CANCELADO]
    if desde is not None:
        condiciones.append(models.Venta.fecha >= datetime.combine(desde, time.min))
    if hasta is not None:
        condiciones.append(
            models.Venta.fecha < datetime.combine(hasta + timedelta(days=1), time.min)
        )
    if metodo_pago_id:
        # Desde la migración 04 una venta puede tener varias formas de pago,
        # así que el filtro selecciona las ventas que INCLUYEN alguno de los
        # métodos elegidos (genera un EXISTS). Ojo con la interpretación: los
        # KPIs describen esas ventas COMPLETAS, no solo la parte pagada con
        # ese método. El reparto exacto por método está en 'por_metodo'.
        condiciones.append(
            models.Venta.pagos.any(
                models.PagoVenta.metodo_pago_id.in_(metodo_pago_id)
            )
        )
    if cliente_id is not None:
        condiciones.append(models.Venta.cliente_id == cliente_id)
    return condiciones


# Expresiones reutilizables sobre las líneas de venta.
_INGRESO_LINEA = models.DetalleVenta.precio_unitario * models.DetalleVenta.cantidad
_COSTO_LINEA = models.DetalleVenta.costo_unitario * models.DetalleVenta.cantidad
_GANANCIA_LINEA = (
    models.DetalleVenta.precio_unitario - models.DetalleVenta.costo_unitario
) * models.DetalleVenta.cantidad


def _dec(valor) -> Decimal:
    """SUM() sobre cero filas devuelve NULL; lo normalizamos a 0."""
    return Decimal(str(valor)) if valor is not None else CERO


def _top_productos(db: Session, cond: list, limite: int) -> list[schemas.FilaAgrupada]:
    """Productos ordenados por ingresos, agregados con GROUP BY + LIMIT."""
    filas = (
        db.query(
            models.Producto.id,
            models.Producto.nombre,
            func.sum(models.DetalleVenta.cantidad),
            func.sum(_INGRESO_LINEA),
            func.sum(_GANANCIA_LINEA),
        )
        .select_from(models.DetalleVenta)
        .join(models.Venta, models.DetalleVenta.venta_id == models.Venta.id)
        .join(models.Producto, models.DetalleVenta.producto_id == models.Producto.id)
        .filter(*cond)
        .group_by(models.Producto.id, models.Producto.nombre)
        .order_by(desc(func.sum(_INGRESO_LINEA)))
        .limit(limite)
        .all()
    )
    return [
        schemas.FilaAgrupada(
            id=pid,
            nombre=nombre,
            unidades=uds or 0,
            ingresos=_dec(ing),
            ganancia=_dec(gan),
        )
        for pid, nombre, uds, ing, gan in filas
    ]


@router.get("/resumen", response_model=schemas.ResumenReporte)
def resumen(
    db: Session = Depends(get_db),
    desde: date | None = None,
    hasta: date | None = None,
    metodo_pago_id: list[int] = Query(default=[]),
    cliente_id: int | None = None,
    usuario: models.Usuario = Depends(seguridad.usuario_actual),
):
    """
    KPIs y desgloses de la pantalla de Reportes, ya filtrados y agregados.

    Ejemplo:
      /reportes/resumen?desde=2026-01-01&hasta=2026-01-31&metodo_pago_id=1&metodo_pago_id=3

    Un EMPLEADO ve solo el día de hoy y sin costos ni ganancias: le sirve para
    cuadrar su caja, no para conocer el margen del negocio. El rango que pida
    en el query string se ignora a propósito.
    """
    ver_costos = seguridad.es_admin(usuario)
    if not ver_costos:
        desde = hasta = fechas.hoy()

    cond = _condiciones(desde, hasta, metodo_pago_id, cliente_id)

    # --- KPIs a nivel de venta (contar ventas sin multiplicar por sus líneas) ---
    n_ventas, total_ventas = (
        db.query(func.count(models.Venta.id), func.sum(models.Venta.total))
        .filter(*cond)
        .one()
    )
    ingresos = _dec(total_ventas)

    # --- KPIs a nivel de línea (unidades y costos) ---
    unidades, costos = (
        db.query(func.sum(models.DetalleVenta.cantidad), func.sum(_COSTO_LINEA))
        .join(models.Venta, models.DetalleVenta.venta_id == models.Venta.id)
        .filter(*cond)
        .one()
    )
    costos = _dec(costos)
    ganancia = ingresos - costos

    # --- Desglose por método de pago ---
    # Ya no basta con agrupar ventas: una venta puede estar pagada en dos
    # métodos, así que los ingresos salen de los MONTOS de pago_venta.
    #
    # La ganancia se reparte en proporción a lo pagado con cada método: si una
    # venta dejó $10.000 de ganancia y se pagó 60% en efectivo y 40% en Nequi,
    # se atribuyen $6.000 y $4.000. Es la única forma sensata de repartirla.
    #
    # Las líneas guardan el precio de lista, así que a su ganancia se le resta
    # el descuento de la venta: es plata que no entró (migración 08).
    ganancia_por_venta = (
        db.query(
            models.Venta.id.label("venta_id"),
            models.Venta.total.label("total"),
            (func.sum(_GANANCIA_LINEA) - models.Venta.descuento).label("ganancia"),
        )
        .join(models.DetalleVenta, models.DetalleVenta.venta_id == models.Venta.id)
        .filter(*cond)
        .group_by(models.Venta.id, models.Venta.total, models.Venta.descuento)
        .subquery()
    )

    filas_metodo = (
        db.query(
            models.MetodoPago.id,
            models.MetodoPago.nombre,
            # Una venta partida cuenta una vez en cada método que la pagó.
            func.count(distinct(models.PagoVenta.venta_id)),
            func.sum(models.PagoVenta.monto),
            func.sum(
                ganancia_por_venta.c.ganancia
                * models.PagoVenta.monto
                / func.nullif(ganancia_por_venta.c.total, 0)
            ),
        )
        .select_from(models.PagoVenta)
        .join(
            ganancia_por_venta,
            ganancia_por_venta.c.venta_id == models.PagoVenta.venta_id,
        )
        .join(
            models.MetodoPago,
            models.MetodoPago.id == models.PagoVenta.metodo_pago_id,
        )
        .group_by(models.MetodoPago.id, models.MetodoPago.nombre)
        .all()
    )
    por_metodo = sorted(
        (
            schemas.FilaAgrupada(
                id=mid,
                nombre=nombre,
                n_ventas=n,
                ingresos=_dec(monto),
                ganancia=_dec(gan).quantize(DOS_DECIMALES),
            )
            for mid, nombre, n, monto, gan in filas_metodo
        ),
        key=lambda fila: fila.ingresos,
        reverse=True,
    )

    # --- Desglose por categoría (todo a nivel de línea) ---
    filas_categoria = (
        db.query(
            models.Categoria.id,
            models.Categoria.nombre,
            func.sum(models.DetalleVenta.cantidad),
            func.sum(_INGRESO_LINEA),
            func.sum(_GANANCIA_LINEA),
        )
        .select_from(models.DetalleVenta)
        .join(models.Venta, models.DetalleVenta.venta_id == models.Venta.id)
        .join(models.Producto, models.DetalleVenta.producto_id == models.Producto.id)
        .join(models.Categoria, models.Producto.categoria_id == models.Categoria.id)
        .filter(*cond)
        .group_by(models.Categoria.id, models.Categoria.nombre)
        .order_by(desc(func.sum(_INGRESO_LINEA)))
        .all()
    )
    por_categoria = [
        schemas.FilaAgrupada(
            id=cid,
            nombre=nombre,
            unidades=uds or 0,
            ingresos=_dec(ing),
            ganancia=_dec(gan),
        )
        for cid, nombre, uds, ing, gan in filas_categoria
    ]

    top = _top_productos(db, cond, limite=10)

    return schemas.ResumenReporte(
        ingresos=ingresos,
        costos=costos if ver_costos else None,
        ganancia=ganancia if ver_costos else None,
        margen=(
            (float(ganancia / ingresos * 100) if ingresos else 0.0)
            if ver_costos
            else None
        ),
        n_ventas=n_ventas or 0,
        unidades=unidades or 0,
        ticket_promedio=(
            (ingresos / n_ventas).quantize(DOS_DECIMALES) if n_ventas else CERO
        ),
        por_metodo=por_metodo if ver_costos else _sin_ganancia(por_metodo),
        por_categoria=por_categoria if ver_costos else _sin_ganancia(por_categoria),
        top_productos=top if ver_costos else _sin_ganancia(top),
    )


@router.get("/dashboard", response_model=schemas.ResumenDashboard)
def dashboard(
    db: Session = Depends(get_db),
    dias: int = Query(default=7, ge=1, le=90),
    usuario: models.Usuario = Depends(seguridad.usuario_actual),
):
    """
    Todo lo que necesita la pantalla de inicio, en una sola llamada.

    Antes eran 3 peticiones (ventas + clientes + productos) y el navegador
    recorría las ventas cuatro veces para sacar KPIs, gráfico, top y recientes.

    Para un EMPLEADO todo se recorta al día de hoy. Son TRES recortes, no uno:
    los KPIs (que por defecto suman toda la historia), el gráfico de barras
    (que pasa a un solo día) y las ventas recientes, que hasta ahora no
    aplicaban ningún filtro y le habrían enseñado ventas de otros días.
    """
    ver_todo = seguridad.es_admin(usuario)
    if ver_todo:
        cond = _condiciones()
        # Con la lista vacía, las últimas ventas del admin salen exactamente
        # como antes: cero riesgo de cambiarle los números al dueño.
        limite_dia: list = []
    else:
        hoy = fechas.hoy()
        cond = _condiciones(desde=hoy, hasta=hoy)
        limite_dia = list(cond)
        dias = 1

    n_ventas, total_ventas = (
        db.query(func.count(models.Venta.id), func.sum(models.Venta.total))
        .filter(*cond)
        .one()
    )
    ingresos = _dec(total_ventas)

    (ganancia,) = (
        db.query(func.sum(_GANANCIA_LINEA))
        .join(models.Venta, models.DetalleVenta.venta_id == models.Venta.id)
        .filter(*cond)
        .one()
    )

    n_clientes = db.query(func.count(models.Cliente.id)).scalar() or 0

    # --- Ventas por día (últimos N días) ---
    hoy = date.today()
    primer_dia = hoy - timedelta(days=dias - 1)
    dia = cast(models.Venta.fecha, Date)
    por_dia = dict(
        db.query(dia, func.sum(models.Venta.total))
        .filter(*cond, models.Venta.fecha >= datetime.combine(primer_dia, time.min))
        .group_by(dia)
        .all()
    )
    # Rellenamos los días sin ventas para que el gráfico no tenga huecos.
    ventas_por_dia = [
        schemas.PuntoDia(
            fecha=primer_dia + timedelta(days=i),
            monto=_dec(por_dia.get(primer_dia + timedelta(days=i))),
        )
        for i in range(dias)
    ]

    # --- Productos por agotarse ---
    productos_bajos = (
        db.query(models.Producto)
        .filter(
            models.Producto.activo.is_(True),
            models.Producto.stock <= UMBRAL_STOCK_BAJO,
        )
        .order_by(models.Producto.stock)
        .limit(10)
        .all()
    )
    stock_bajo = [
        schemas.ProductoStockBajo(id=p.id, nombre=p.nombre, stock=p.stock)
        for p in productos_bajos
    ]

    # --- Últimas ventas (con el nombre del cliente ya resuelto por el JOIN) ---
    filas_ultimas = (
        db.query(
            models.Venta.id,
            models.Venta.fecha,
            models.Venta.total,
            models.Venta.estado,
            models.Cliente.nombre,
        )
        .join(models.Cliente, models.Venta.cliente_id == models.Cliente.id)
        .filter(*limite_dia)
        .order_by(desc(models.Venta.id))
        .limit(5)
        .all()
    )
    ultimas_ventas = [
        schemas.VentaReciente(
            id=vid,
            fecha=fecha,
            total=_dec(total),
            estado=estado,
            cliente_nombre=cliente_nombre,
        )
        for vid, fecha, total, estado, cliente_nombre in filas_ultimas
    ]

    top = _top_productos(db, cond, limite=4)

    return schemas.ResumenDashboard(
        ingresos=ingresos,
        ganancia=_dec(ganancia) if ver_todo else None,
        n_ventas=n_ventas or 0,
        n_clientes=n_clientes,
        ventas_por_dia=ventas_por_dia,
        top_productos=top if ver_todo else _sin_ganancia(top),
        stock_bajo=stock_bajo,
        ultimas_ventas=ultimas_ventas,
    )
