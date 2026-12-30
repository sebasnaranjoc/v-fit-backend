"""
Modelos de SQLAlchemy: cada CLASE aquí representa una TABLA en PostgreSQL.

Estas clases son un "espejo" en Python de las tablas que ya creaste con SQL.
Los tipos y las relaciones (Foreign Keys) coinciden con tu esquema.

'relationship' NO crea columnas: solo le enseña a Python cómo navegar entre
tablas relacionadas. Por ejemplo, dado un producto puedes hacer
'producto.categoria' y obtener el objeto Categoria completo, sin escribir un JOIN.
"""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Categoria(Base):
    __tablename__ = "categoria"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    nombre: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)

    # Una categoría tiene muchos productos (relación 1 -> muchos).
    productos: Mapped[list["Producto"]] = relationship(back_populates="categoria")


class Producto(Base):
    __tablename__ = "producto"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    nombre: Mapped[str] = mapped_column(String(150), nullable=False)
    descripcion: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Precio al que se ADQUIERE el producto (costo) y precio al que se VENDE.
    # La diferencia (precio_venta - precio_compra) es la ganancia unitaria.
    precio_compra: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, default=0
    )
    precio_venta: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    stock: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    categoria_id: Mapped[int] = mapped_column(
        ForeignKey("categoria.id"), nullable=False
    )
    # server_default=func.now() => es PostgreSQL quien pone la fecha (NOW()), igual que tu SQL.
    creado_en: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )

    categoria: Mapped["Categoria"] = relationship(back_populates="productos")


class Cliente(Base):
    __tablename__ = "cliente"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    nombre: Mapped[str] = mapped_column(String(150), nullable=False)
    email: Mapped[str] = mapped_column(String(150), nullable=False, unique=True)
    telefono: Mapped[str | None] = mapped_column(String(30), nullable=True)
    creado_en: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )

    ventas: Mapped[list["Venta"]] = relationship(back_populates="cliente")


class MetodoPago(Base):
    """Formas de pago (Nequi, Daviplata, Efectivo, ...). Administrable desde la app."""

    __tablename__ = "metodo_pago"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    nombre: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    pagos: Mapped[list["PagoVenta"]] = relationship(back_populates="metodo_pago")


class Usuario(Base):
    """
    Quien entra a la aplicación. Dos roles: 'admin' y 'empleado'.

    El email hace de nombre de usuario (por eso es único). La contraseña NUNCA
    se guarda: se guarda su hash bcrypt, del que no se puede volver atrás.

    'activo' es la vía para dar de baja a alguien sin borrar su registro. Y es
    importante: como un JWT no se puede revocar, la dependencia usuario_actual
    comprueba este campo en CADA petición, así que desactivar a un empleado le
    cierra la sesión al instante en vez de esperar a que expire el token.

    Igual que Proveedor, no tiene relaciones: 'venta' no guarda quién la
    registró (ver el comentario de la migración 06).
    """

    __tablename__ = "usuario"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    nombre: Mapped[str] = mapped_column(String(150), nullable=False)
    email: Mapped[str] = mapped_column(String(150), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    # Uno de ROLES (ver schemas.py). La base lo hace cumplir con un CHECK.
    rol: Mapped[str] = mapped_column(String(20), nullable=False, default="empleado")
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    creado_en: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )


class Proveedor(Base):
    """
    Directorio de proveedores: una agenda, nada más.

    A propósito NO tiene relaciones con otras tablas (ni relationship ni
    ForeignKey): es información de contacto para tenerla a la mano. Si algún
    día hay que saber a qué proveedor se le compró cada producto, ese será el
    momento de agregar la relación, no antes.
    """

    __tablename__ = "proveedor"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    nombre: Mapped[str] = mapped_column(String(150), nullable=False, unique=True)
    nit: Mapped[str | None] = mapped_column(String(30), nullable=True)
    contacto: Mapped[str | None] = mapped_column(String(150), nullable=True)
    telefono: Mapped[str | None] = mapped_column(String(30), nullable=True)
    email: Mapped[str | None] = mapped_column(String(150), nullable=True)
    direccion: Mapped[str | None] = mapped_column(String(200), nullable=True)
    ciudad: Mapped[str | None] = mapped_column(String(100), nullable=True)
    notas: Mapped[str | None] = mapped_column(Text, nullable=True)
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    creado_en: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )


class Venta(Base):
    """
    Una VENTA a un cliente: descuenta stock y genera ingresos.

    Ojo con el historial: esta tabla se llamaba 'compra', lo que confundía
    (una compra sería a un proveedor, y sumaría stock en vez de restarlo).
    La migración 03 la renombró a 'venta'.
    """

    __tablename__ = "venta"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fecha: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    total: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    # Uno de ESTADOS_VENTA (ver schemas.py). La base lo hace cumplir con un CHECK.
    estado: Mapped[str] = mapped_column(String(20), nullable=False, default="pendiente")
    # NULL = venta de mostrador, sin cliente (migración 11).
    cliente_id: Mapped[int | None] = mapped_column(ForeignKey("cliente.id"))
    # Descuento aplicado (migración 08). 'total' ya viene con él restado: es
    # lo que pagó el cliente. El subtotal de lista es total + descuento.
    descuento: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, default=Decimal("0"), server_default="0"
    )
    # Solo si se pidió como porcentaje; es para mostrarlo ("10%").
    descuento_porcentaje: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    descuento_motivo: Mapped[str | None] = mapped_column(String(150))

    cliente: Mapped["Cliente | None"] = relationship(back_populates="ventas")
    # Las formas de pago viven en su propia tabla: una venta puede pagarse
    # con varias (parte en efectivo, parte por Nequi). Ver migración 04.
    pagos: Mapped[list["PagoVenta"]] = relationship(
        back_populates="venta", cascade="all, delete-orphan"
    )
    # Una venta tiene muchas líneas de detalle. cascade="all, delete-orphan" hace
    # que al borrar una venta se borren también sus detalles automáticamente.
    detalles: Mapped[list["DetalleVenta"]] = relationship(
        back_populates="venta", cascade="all, delete-orphan"
    )


class PagoVenta(Base):
    """
    Una forma de pago usada en una venta, con su monto.

    Igual que DetalleVenta reparte la venta entre productos, PagoVenta la
    reparte entre métodos de pago. La suma de los montos debe dar el total
    de la venta; eso lo valida crud.create_venta, porque es una regla entre
    dos tablas y un CHECK de PostgreSQL solo puede mirar la suya.
    """

    __tablename__ = "pago_venta"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    venta_id: Mapped[int] = mapped_column(ForeignKey("venta.id"), nullable=False)
    metodo_pago_id: Mapped[int] = mapped_column(
        ForeignKey("metodo_pago.id"), nullable=False
    )
    monto: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)

    venta: Mapped["Venta"] = relationship(back_populates="pagos")
    metodo_pago: Mapped["MetodoPago"] = relationship(back_populates="pagos")


class DetalleVenta(Base):
    __tablename__ = "detalle_venta"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cantidad: Mapped[int] = mapped_column(Integer, nullable=False)
    # Precio de VENTA con el que se vendió esta línea (foto del momento).
    precio_unitario: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    # Costo (precio de compra) con el que se vendió esta línea, para calcular
    # la ganancia histórica aunque el costo del producto cambie después.
    costo_unitario: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, default=0
    )
    venta_id: Mapped[int] = mapped_column(ForeignKey("venta.id"), nullable=False)
    producto_id: Mapped[int] = mapped_column(ForeignKey("producto.id"), nullable=False)

    venta: Mapped["Venta"] = relationship(back_populates="detalles")
    producto: Mapped["Producto"] = relationship()


# ============================== CUENTAS ==============================
# Ver la migración 07. Son tres tablas:
#   ConceptoGasto  -> el catálogo (Arriendo, Sueldo, Ahorros, Gastos extra...)
#   Cierre         -> una semana o un mes, abierto (editable) o cerrado
#   GastoCierre    -> cada valor pagado dentro de un cierre
# Y, desde la migración 09:
#   CierreEvento   -> quién guardó, cerró o reabrió cada cierre


class ConceptoGasto(Base):
    """
    Algo que se paga cada día, cada semana o cada mes. Lo administra el dueño.

    'es_ahorro' separa el ahorro de los gastos: la plata ahorrada sigue
    siendo del negocio, así que no se resta como si se hubiera gastado sino
    que se muestra como "apartado". 'recurrente' indica que al abrir un
    periodo nuevo conviene sugerir el valor del anterior (el arriendo sí, un
    gasto extra no).
    """

    __tablename__ = "concepto_gasto"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    nombre: Mapped[str] = mapped_column(String(80), nullable=False)
    # 'diario', 'semanal' o 'mensual' (ver PERIODICIDADES en schemas.py).
    periodicidad: Mapped[str] = mapped_column(String(10), nullable=False)
    es_ahorro: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    recurrente: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    orden: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class Cierre(Base):
    """
    El cierre de un día, de una semana (lunes a domingo) o de un mes.

    Mientras está 'abierto' las ventas del periodo se calculan en vivo. Al
    cerrarlo se copian a ventas_total / costo_ventas / n_ventas, para que el
    resultado ya entregado no cambie si después se cancela una venta.
    """

    __tablename__ = "cierre"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    periodicidad: Mapped[str] = mapped_column(String(10), nullable=False)
    fecha_inicio: Mapped[date] = mapped_column(Date, nullable=False)
    fecha_fin: Mapped[date] = mapped_column(Date, nullable=False)
    estado: Mapped[str] = mapped_column(String(10), nullable=False, default="abierto")
    ventas_total: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    costo_ventas: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    n_ventas: Mapped[int | None] = mapped_column(Integer, nullable=True)
    notas: Mapped[str | None] = mapped_column(Text, nullable=True)
    creado_en: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    cerrado_en: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    gastos: Mapped[list["GastoCierre"]] = relationship(
        back_populates="cierre", cascade="all, delete-orphan"
    )
    # El rastro de quién guardó, cerró o reabrió (migración 09). Solo crece.
    eventos: Mapped[list["CierreEvento"]] = relationship(
        back_populates="cierre",
        cascade="all, delete-orphan",
        order_by="CierreEvento.id",
    )


class GastoCierre(Base):
    """Un valor pagado en un cierre: concepto + monto (+ detalle opcional)."""

    __tablename__ = "gasto_cierre"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cierre_id: Mapped[int] = mapped_column(ForeignKey("cierre.id"), nullable=False)
    concepto_id: Mapped[int] = mapped_column(
        ForeignKey("concepto_gasto.id"), nullable=False
    )
    descripcion: Mapped[str | None] = mapped_column(String(200), nullable=True)
    monto: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    # Cómo estaba clasificado el concepto AL CERRAR (migración 09). Mientras el
    # periodo está abierto vale None y manda concepto.es_ahorro; al cerrar se
    # copia aquí, para que reclasificar un concepto después no reescriba la
    # utilidad de los cierres ya entregados.
    es_ahorro: Mapped[bool | None] = mapped_column(Boolean, nullable=True)

    cierre: Mapped["Cierre"] = relationship(back_populates="gastos")
    concepto: Mapped["ConceptoGasto"] = relationship()


class CierreEvento(Base):
    """
    Un movimiento de un cierre: quién lo guardó, cerró o reabrió, y cuándo.

    Es un registro de auditoría: la aplicación solo le agrega filas. Guarda el
    nombre del usuario tal como era ese día y no depende de que el usuario
    siga existiendo (si se borra, usuario_id pasa a NULL y el nombre queda).

    Los importes son el resultado del periodo con ese movimiento. En
    'reabierto' son los de justo ANTES de reabrir: lo que dejó de estar fijo.
    """

    __tablename__ = "cierre_evento"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cierre_id: Mapped[int] = mapped_column(
        ForeignKey("cierre.id", ondelete="CASCADE"), nullable=False
    )
    # Uno de ACCIONES_CIERRE (ver schemas.py). La base lo hace cumplir con un CHECK.
    accion: Mapped[str] = mapped_column(String(12), nullable=False)
    fecha: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    usuario_id: Mapped[int | None] = mapped_column(
        ForeignKey("usuario.id", ondelete="SET NULL"), nullable=True
    )
    usuario_nombre: Mapped[str | None] = mapped_column(String(150), nullable=True)
    ventas_total: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    gastos: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    ahorro: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    disponible: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)

    cierre: Mapped["Cierre"] = relationship(back_populates="eventos")
