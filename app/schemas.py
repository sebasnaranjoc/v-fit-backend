"""
Schemas de Pydantic: definen la "forma" de los datos que viajan por la API.

¿Por qué separarlos de los modelos (models.py)?
- Los MODELOS describen cómo se guardan los datos en PostgreSQL.
- Los SCHEMAS describen qué recibe y qué devuelve la API (JSON).

Esta separación te protege: por ejemplo, cuando alguien CREA un producto no debe
mandar el 'id' ni la fecha 'creado_en' (los pone la base de datos). Con schemas
distintos para crear vs. leer, controlas exactamente qué se acepta y qué se expone.

Convención habitual:
- XxxBase   -> campos comunes
- XxxCreate -> lo que el cliente ENVÍA para crear
- Xxx (Read)-> lo que la API DEVUELVE (incluye id, fechas, etc.)
"""

from datetime import date, datetime
from decimal import Decimal

from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, computed_field


# ------------------------------ Usuarios ------------------------------
# Fíjate en que NINGÚN schema de salida incluye 'password_hash': lo que no se
# expone no se puede filtrar por accidente.
class UsuarioBase(BaseModel):
    nombre: str = Field(..., max_length=150)
    email: EmailStr                      # hace de nombre de usuario
    rol: str = Field("empleado", pattern="^(admin|empleado)$")
    activo: bool = True


class UsuarioCreate(UsuarioBase):
    # Mínimo 8 caracteres. No se exige mezcla de símbolos: las reglas raras
    # llevan a la gente a escribir la clave en un papel pegado al monitor.
    password: str = Field(..., min_length=8, max_length=128)


class UsuarioUpdate(BaseModel):
    nombre: str | None = Field(None, max_length=150)
    email: EmailStr | None = None
    rol: str | None = Field(None, pattern="^(admin|empleado)$")
    activo: bool | None = None


class UsuarioPassword(BaseModel):
    """Un admin le pone una contraseña nueva a alguien (sin saber la anterior)."""

    password: str = Field(..., min_length=8, max_length=128)


class CambioPassword(BaseModel):
    """Un usuario cambia SU propia contraseña: tiene que probar que sabe la actual."""

    password_actual: str
    password_nueva: str = Field(..., min_length=8, max_length=128)


class Usuario(UsuarioBase):
    id: int
    creado_en: datetime
    model_config = ConfigDict(from_attributes=True)


class Token(BaseModel):
    """Lo que devuelve el login. 'bearer' es el tipo estándar de OAuth2."""

    access_token: str
    token_type: str = "bearer"
    usuario: Usuario


# ----------------------------- Categoría -----------------------------
class CategoriaBase(BaseModel):
    nombre: str = Field(..., max_length=100)


class CategoriaCreate(CategoriaBase):
    pass


class CategoriaUpdate(BaseModel):
    nombre: str | None = Field(None, max_length=100)


class Categoria(CategoriaBase):
    id: int
    # from_attributes=True permite construir el schema directamente desde un
    # objeto de SQLAlchemy (por eso podemos devolver el modelo tal cual).
    model_config = ConfigDict(from_attributes=True)


# ----------------------------- Producto ------------------------------
class ProductoBase(BaseModel):
    nombre: str = Field(..., max_length=150)
    descripcion: str | None = None
    # ge=0 => no se aceptan precios negativos.
    precio_compra: Decimal = Field(0, ge=0)     # costo de adquisición
    precio_venta: Decimal = Field(..., ge=0)    # precio al público
    stock: int = Field(0, ge=0)
    activo: bool = True
    categoria_id: int


class ProductoCreate(ProductoBase):
    pass


class ProductoUpdate(BaseModel):
    # Todos opcionales: en una actualización mandas solo lo que cambia.
    nombre: str | None = Field(None, max_length=150)
    descripcion: str | None = None
    precio_compra: Decimal | None = Field(None, ge=0)
    precio_venta: Decimal | None = Field(None, ge=0)
    stock: int | None = Field(None, ge=0)
    activo: bool | None = None
    categoria_id: int | None = None


class Producto(ProductoBase):
    id: int
    creado_en: datetime
    # Llega en null cuando quien pregunta es un EMPLEADO: lo que cuesta el
    # producto es información del dueño. Lo anula app/routers/productos.py.
    precio_compra: Decimal | None = None
    model_config = ConfigDict(from_attributes=True)


# ------------------------------ Cliente ------------------------------
class ClienteBase(BaseModel):
    nombre: str = Field(..., max_length=150)
    email: EmailStr                              # Pydantic valida que sea un email correcto
    telefono: str | None = Field(None, max_length=30)


class ClienteCreate(ClienteBase):
    pass


class ClienteUpdate(BaseModel):
    nombre: str | None = Field(None, max_length=150)
    email: EmailStr | None = None
    telefono: str | None = Field(None, max_length=30)


class Cliente(ClienteBase):
    id: int
    creado_en: datetime
    model_config = ConfigDict(from_attributes=True)


# ----------------------------- Proveedor -----------------------------
# Directorio informativo: solo el nombre es obligatorio. El resto se llena
# con lo que se tenga a mano, porque de un proveedor a veces solo sabes el
# WhatsApp y de otro tienes hasta el NIT.
class ProveedorBase(BaseModel):
    nombre: str = Field(..., max_length=150)
    nit: str | None = Field(None, max_length=30)
    contacto: str | None = Field(None, max_length=150)
    telefono: str | None = Field(None, max_length=30)
    # EmailStr no: aquí a veces se anota "ventas@ y pedidos@" o nada.
    # Se valida en el formulario, no se bloquea el guardado.
    email: str | None = Field(None, max_length=150)
    direccion: str | None = Field(None, max_length=200)
    ciudad: str | None = Field(None, max_length=100)
    notas: str | None = None
    activo: bool = True


class ProveedorCreate(ProveedorBase):
    pass


class ProveedorUpdate(BaseModel):
    nombre: str | None = Field(None, max_length=150)
    nit: str | None = Field(None, max_length=30)
    contacto: str | None = Field(None, max_length=150)
    telefono: str | None = Field(None, max_length=30)
    email: str | None = Field(None, max_length=150)
    direccion: str | None = Field(None, max_length=200)
    ciudad: str | None = Field(None, max_length=100)
    notas: str | None = None
    activo: bool | None = None


class Proveedor(ProveedorBase):
    id: int
    creado_en: datetime
    model_config = ConfigDict(from_attributes=True)


# --------------------------- Método de pago --------------------------
class MetodoPagoBase(BaseModel):
    nombre: str = Field(..., max_length=50)
    activo: bool = True


class MetodoPagoCreate(MetodoPagoBase):
    pass


class MetodoPagoUpdate(BaseModel):
    nombre: str | None = Field(None, max_length=50)
    activo: bool | None = None


class MetodoPago(MetodoPagoBase):
    id: int
    model_config = ConfigDict(from_attributes=True)


# ------------------------- Detalle de venta --------------------------
class DetalleVentaCreate(BaseModel):
    producto_id: int
    cantidad: int = Field(..., gt=0)             # gt=0 => al menos 1 unidad


class DetalleVenta(BaseModel):
    id: int
    producto_id: int
    cantidad: int
    precio_unitario: Decimal          # precio de venta de la línea
    # Llega en null para un EMPLEADO: cuánto le cuesta cada producto a la
    # tienda no es asunto del mostrador.
    costo_unitario: Decimal | None = None
    model_config = ConfigDict(from_attributes=True)


# ------------------------------- Venta -------------------------------
# Estados por los que puede pasar una venta. Es la ÚNICA lista: la usan el
# schema de abajo, el CRUD y el CHECK de la base de datos (migración 03).
ESTADOS_VENTA = ("pendiente", "pagado", "enviado", "entregado", "cancelado")

# Una venta cancelada no cuenta como ingreso y devuelve el stock al inventario.
ESTADO_CANCELADO = "cancelado"


class PagoVentaCreate(BaseModel):
    """Una forma de pago con su monto, al crear la venta."""

    metodo_pago_id: int
    monto: Decimal = Field(..., gt=0)   # gt=0 => un pago de cero no existe


class PagoVenta(BaseModel):
    id: int
    metodo_pago_id: int
    monto: Decimal
    model_config = ConfigDict(from_attributes=True)


class DescuentoCreate(BaseModel):
    """
    Descuento al crear la venta. Se puede pedir de dos formas:
      - tipo="porcentaje", valor=10      -> 10% del subtotal
      - tipo="valor",      valor=5000    -> $5.000 fijos
    El servidor calcula el monto en pesos; no se confía en uno ya calculado.
    """

    tipo: Literal["porcentaje", "valor"]
    valor: Decimal = Field(..., gt=0)
    motivo: str | None = Field(default=None, max_length=150)


class VentaCreate(BaseModel):
    cliente_id: int
    # Una venta se crea con su lista de productos (líneas de detalle)...
    detalles: list[DetalleVentaCreate] = Field(..., min_length=1)
    # ...y con las formas en que se pagó. Normalmente una, pero pueden ser
    # varias: parte en efectivo y parte por Nequi, por ejemplo.
    # El backend verifica que los montos sumen EXACTAMENTE el total calculado
    # a partir de los productos, y que no se repita un método.
    pagos: list[PagoVentaCreate] = Field(..., min_length=1)
    # Opcional. Si viene, los pagos deben sumar el total YA con el descuento.
    descuento: DescuentoCreate | None = None


class VentaUpdateEstado(BaseModel):
    # Estados válidos. Si mandas otro, la API lo rechaza con un 422.
    estado: str = Field(..., pattern="^(" + "|".join(ESTADOS_VENTA) + ")$")


class Venta(BaseModel):
    id: int
    fecha: datetime
    total: Decimal
    estado: str
    cliente_id: int
    detalles: list[DetalleVenta]
    pagos: list[PagoVenta]
    # 'total' es lo que pagó el cliente, ya con el descuento restado.
    descuento: Decimal = Decimal("0")
    descuento_porcentaje: Decimal | None = None
    descuento_motivo: str | None = None
    model_config = ConfigDict(from_attributes=True)

    @computed_field
    @property
    def subtotal(self) -> Decimal:
        """Lo que sumaban los productos a precio de lista, antes del descuento."""
        return self.total + self.descuento


# ------------------------ Importación de ventas ----------------------
class ImportacionResultado(BaseModel):
    """Resumen de lo que ocurrió al importar el Excel de registro."""

    filas: int                    # filas de datos leídas del Excel
    ventas_creadas: int           # ventas insertadas correctamente
    clientes_creados: int         # clientes nuevos generados desde el Excel
    productos_creados: int        # productos nuevos generados desde el Excel
    metodos_creados: int          # métodos de pago nuevos generados
    costos_aplicados: int         # filas que traían COSTO y se usó
    sin_costo: int                # filas importadas con costo 0 => ganancia inflada
    errores: list[str] = []       # filas que no se pudieron importar y por qué


# ------------------------------- Factura ------------------------------
class EnvioFacturaResultado(BaseModel):
    """Respuesta de POST /ventas/{id}/factura/enviar."""

    enviado: bool
    destinatario: str
    numero_factura: str
    mensaje: str


# ------------------------------ Reportes ------------------------------
# Estos schemas describen lo que devuelven los endpoints de /reportes, que
# agregan con GROUP BY en PostgreSQL en vez de mandar todas las ventas al
# navegador para que las sume en JavaScript.
class FilaAgrupada(BaseModel):
    """Una fila de un desglose (por método de pago, categoría o producto)."""

    id: int | None = None
    nombre: str
    n_ventas: int = 0
    unidades: int = 0
    ingresos: Decimal = Decimal("0")
    # None para un EMPLEADO (ver app/routers/reportes.py).
    ganancia: Decimal | None = Decimal("0")


class ResumenReporte(BaseModel):
    """Respuesta de GET /reportes/resumen (la pantalla de Reportes)."""

    ingresos: Decimal
    # Los tres llegan en null para un EMPLEADO: ve cuánto entró hoy, no cuánto
    # se gana. El recorte lo decide el backend, no la pantalla.
    costos: Decimal | None
    ganancia: Decimal | None
    margen: float | None          # porcentaje: ganancia / ingresos * 100
    n_ventas: int
    unidades: int
    ticket_promedio: Decimal
    por_metodo: list[FilaAgrupada]
    por_categoria: list[FilaAgrupada]
    top_productos: list[FilaAgrupada]


class PuntoDia(BaseModel):
    """Un día del gráfico de barras del dashboard."""

    fecha: date
    monto: Decimal


class ProductoStockBajo(BaseModel):
    id: int
    nombre: str
    stock: int


class VentaReciente(BaseModel):
    id: int
    fecha: datetime
    total: Decimal
    estado: str
    cliente_nombre: str


class ResumenDashboard(BaseModel):
    """Respuesta de GET /reportes/dashboard (la pantalla de inicio)."""

    ingresos: Decimal
    ganancia: Decimal | None      # None para un EMPLEADO
    n_ventas: int
    n_clientes: int
    ventas_por_dia: list[PuntoDia]
    top_productos: list[FilaAgrupada]
    stock_bajo: list[ProductoStockBajo]
    ultimas_ventas: list[VentaReciente]


# ------------------------------- Cuentas ------------------------------
# Cierre diario, semanal y mensual (ver app/cuentas.py y las migraciones 07,
# 09 y 10). El día suma en su semana y la semana en su mes.
#
# Cómo se lee un cierre, de arriba abajo:
#   Ventas
#   - Costo de la mercancía vendida
#   = Ganancia en ventas
#   - Gastos (arriendo, sueldo, gastos extra...)
#   = Utilidad
#   - Ahorros (no es un gasto: es plata del negocio que se aparta)
#   = Disponible (lo que queda libre)
PERIODICIDADES = ("diario", "semanal", "mensual")
Periodicidad = Literal["diario", "semanal", "mensual"]

ESTADO_ABIERTO = "abierto"
ESTADO_CERRADO = "cerrado"
# Un periodo del que todavía no se ha guardado nada no tiene fila en la
# base; la API lo devuelve igual, con este estado, para poder llenarlo.
ESTADO_SIN_REGISTRAR = "sin_registrar"

# Lo que queda anotado en el registro de movimientos de un cierre. Es la
# ÚNICA lista: la usan app/cuentas.py y el CHECK de la migración 09.
ACCION_GUARDADO = "guardado"
ACCION_CERRADO = "cerrado"
ACCION_REABIERTO = "reabierto"
ACCIONES_CIERRE = (ACCION_GUARDADO, ACCION_CERRADO, ACCION_REABIERTO)


class ConceptoGastoBase(BaseModel):
    nombre: str = Field(..., min_length=1, max_length=80)
    periodicidad: Periodicidad
    es_ahorro: bool = False
    recurrente: bool = True
    orden: int = 0
    activo: bool = True


class ConceptoGastoCreate(ConceptoGastoBase):
    pass


class ConceptoGastoUpdate(BaseModel):
    # La periodicidad no se cambia: un concepto semanal con historial no
    # puede pasar a ser mensual (ni diario) sin descuadrar los cierres viejos.
    nombre: str | None = Field(None, min_length=1, max_length=80)
    es_ahorro: bool | None = None
    recurrente: bool | None = None
    orden: int | None = None
    activo: bool | None = None


class ConceptoGasto(ConceptoGastoBase):
    id: int
    model_config = ConfigDict(from_attributes=True)


class LineaGastoIn(BaseModel):
    """Un valor que se escribe en el cierre."""

    concepto_id: int
    descripcion: str | None = Field(None, max_length=200)
    # Se aceptan ceros (casilla vacía) pero no se guardan.
    monto: Decimal = Field(..., ge=0, max_digits=12, decimal_places=2)


class CierreGuardar(BaseModel):
    """Lo que manda la pantalla al guardar (o al cerrar) un periodo."""

    # Con tope: un cierre real tiene una o dos decenas de líneas. Sin él, una
    # sola petición podía pedir que se guardaran millones de filas.
    lineas: list[LineaGastoIn] = Field(default_factory=list, max_length=200)
    notas: str | None = Field(None, max_length=2000)


class LineaGasto(BaseModel):
    id: int | None = None
    descripcion: str | None = None
    monto: Decimal


class GrupoGasto(BaseModel):
    """Un concepto con sus líneas dentro de un cierre."""

    concepto: ConceptoGasto
    lineas: list[LineaGasto]
    subtotal: Decimal
    # True si las líneas son una sugerencia copiada del periodo anterior
    # (todavía no se han guardado).
    sugerido: bool = False


class VentasPeriodo(BaseModel):
    n_ventas: int
    ingresos: Decimal
    costo: Decimal
    ganancia_bruta: Decimal
    # Líneas vendidas con costo 0: su ganancia aparece inflada.
    lineas_sin_costo: int


class TotalesCierre(BaseModel):
    gastos: Decimal          # todo lo que no es ahorro
    utilidad: Decimal        # ganancia_bruta - gastos
    ahorro: Decimal
    disponible: Decimal      # utilidad - ahorro


class ParteDelCierre(BaseModel):
    """
    Un periodo dentro del que lo contiene: una semana dentro del cierre
    mensual, o un día dentro del cierre semanal.
    """

    fecha_inicio: date
    fecha_fin: date
    estado: str
    n_ventas: int = 0
    ingresos: Decimal
    ganancia_bruta: Decimal
    # Lo propio y lo de adentro: los gastos de una semana incluyen los que se
    # cargaron en cada uno de sus días.
    gastos: Decimal
    ahorro: Decimal
    disponible: Decimal
    # Está cerrado y sus ventas ya no coinciden con su foto: es el que hay que
    # reabrir si el periodo que lo contiene avisa que sus ventas cambiaron.
    ventas_cambiaron: bool = False


class CierreEvento(BaseModel):
    """Un movimiento del cierre: quién hizo qué, cuándo y cómo quedó."""

    accion: str                         # uno de ACCIONES_CIERRE
    fecha: datetime
    # None en los cierres anteriores al registro, o cargados por un script.
    usuario_nombre: str | None = None
    ventas_total: Decimal | None = None
    gastos: Decimal | None = None
    ahorro: Decimal | None = None
    disponible: Decimal | None = None
    model_config = ConfigDict(from_attributes=True)


class GastoDePartes(BaseModel):
    """
    Lo que sumaron las partes de un cierre en uno de SUS conceptos: las
    semanas del mes en un concepto semanal, o los días en un concepto diario.
    """

    concepto_id: int
    nombre: str
    es_ahorro: bool
    monto: Decimal


class CierreDetalle(BaseModel):
    """Respuesta de GET /cuentas/{periodicidad}: todo lo de un periodo."""

    id: int | None
    periodicidad: Periodicidad
    fecha_inicio: date
    fecha_fin: date
    estado: str
    notas: str | None
    cerrado_en: datetime | None
    es_actual: bool                 # el periodo contiene el día de hoy
    terminado: bool                 # las ventas del periodo ya están completas
    # De qué días salen las ventas. En el día, ese día; en la semana, sus 7
    # días; en el mes, del lunes de su primera semana al domingo de la última.
    ventas_desde: date
    ventas_hasta: date
    ventas: VentasPeriodo
    # Solo en un cierre cerrado: las ventas en vivo ya no coinciden con la
    # foto guardada (se canceló o se registró una venta después de cerrar).
    # En el mes se compara contra las ventas reales de sus semanas, no contra
    # las fotos de esas semanas: si no, el mes nunca se enteraría.
    ventas_cambiaron: bool = False
    grupos: list[GrupoGasto]
    # Solo en el mensual: las semanas que cuentan en el mes, y lo que sumaron
    # por concepto semanal.
    semanas: list[ParteDelCierre] = []
    gastos_semanales: list[GastoDePartes] = []
    # Solo en el semanal: sus 7 días.
    dias: list[ParteDelCierre] = []
    # En el semanal y en el mensual: lo que se cargó día por día dentro del
    # periodo, sumado por concepto diario.
    gastos_diarios: list[GastoDePartes] = []
    totales: TotalesCierre
    # Motivo por el que no se puede cerrar todavía (None = se puede).
    bloqueo_cierre: str | None = None
    # Motivo por el que no se puede reabrir (None = se puede).
    bloqueo_reapertura: str | None = None
    # Motivo por el que no se le pueden cargar valores a un periodo ABIERTO:
    # todavía no empieza, o es un día de una semana que ya se cerró. Un
    # periodo cerrado no lo usa: que no se edita ya lo dice su estado.
    bloqueo_edicion: str | None = None
    # Los últimos movimientos, del más reciente al más viejo.
    eventos: list[CierreEvento] = []


class CierreResumen(BaseModel):
    """Una fila del historial de cierres."""

    id: int
    periodicidad: Periodicidad
    fecha_inicio: date
    fecha_fin: date
    estado: str
    ingresos: Decimal
    ganancia_bruta: Decimal
    gastos: Decimal
    ahorro: Decimal
    disponible: Decimal
