"""
Carga datos de PRUEBA en la base: usuarios, catálogo, clientes, proveedores,
unas diez semanas de ventas y los cierres de cuentas de esas semanas.

    python -m app.datos_prueba

Ejecútalo DESDE la carpeta v-fit-backend (la configuración se lee del .env).

Para que los datos sean coherentes no se insertan filas "a mano": las ventas
pasan por crud.create_venta (que valida pagos, calcula totales y congela el
costo de cada línea) y los cierres por app.cuentas, igual que si alguien los
hubiera registrado desde el dashboard.

Tres seguros, porque esto NO es para una base real:
  - Solo corre con DEBUG=True en el .env.
  - Se niega a correr si ya hay productos, clientes o ventas.
  - Los usuarios que ya existan (por correo) no se tocan.

Todos los correos usan example.com, un dominio reservado para ejemplos: no
le llega nada a nadie. Los nombres, NIT y teléfonos son inventados.
"""

from __future__ import annotations

import random
import sys
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, select

from app import crud, cuentas, fechas, models, schemas, seguridad
from app.config import settings
from app.database import SessionLocal, engine

# ------------------------------ Usuarios ------------------------------
# Contraseña de TODOS los usuarios de prueba. Es solo para desarrollo:
# cámbiala (o borra estos usuarios) antes de usar el sistema de verdad.
CLAVE_PRUEBA = "vfit-prueba-2026"

USUARIOS = [
    # (nombre, correo, rol, activo)
    ("Admin de Prueba", "admin.prueba@example.com", "admin", True),
    ("Laura Gómez (mostrador)", "laura.empleada@example.com", "empleado", True),
    ("Carlos Ruiz (mostrador)", "carlos.empleado@example.com", "empleado", True),
    # Desactivado a propósito: sirve para probar que no puede iniciar sesión.
    ("Andrea Peña (retirada)", "andrea.retirada@example.com", "empleado", False),
]

# ------------------------------ Catálogo ------------------------------
# categoría -> [(nombre, descripción, costo, precio, stock final, peso, activo)]
# 'peso' es qué tanto se vende frente a los demás. 'stock final' es lo que
# queda en la estantería al terminar: hay varios en 0-4 para que el dashboard
# tenga algo que mostrar en "stock bajo".
CATALOGO: dict[str, list[tuple[str, str, int, int, int, int, bool]]] = {
    "Proteínas": [
        ("Proteína Whey 2 lb Vainilla", "Suero de leche concentrado. 30 porciones.", 95000, 135000, 14, 10, True),
        ("Proteína Whey 2 lb Chocolate", "Suero de leche concentrado. 30 porciones.", 95000, 135000, 3, 12, True),
        ("Proteína Whey 5 lb Chocolate", "Suero de leche concentrado. 73 porciones.", 210000, 289000, 6, 6, True),
        ("Proteína Isolate 2 lb Fresa", "Aislado de suero, baja en lactosa.", 140000, 195000, 8, 5, True),
        ("Proteína Vegana 2 lb", "Arveja y arroz. Sin lácteos.", 110000, 158000, 5, 2, True),
        ("Ganador de Peso 6 lb", "Hipercalórico para aumento de masa.", 120000, 169000, 2, 3, True),
    ],
    "Creatinas": [
        ("Creatina Monohidratada 300 g", "Micronizada, sin sabor. 60 porciones.", 55000, 85000, 20, 12, True),
        ("Creatina Monohidratada 500 g", "Micronizada, sin sabor. 100 porciones.", 80000, 119000, 9, 6, True),
        ("Creatina HCL 120 cápsulas", "Clorhidrato de creatina.", 62000, 95000, 0, 3, True),
    ],
    "Pre-entrenos": [
        ("Pre-entreno Frutos Rojos 30 serv", "Cafeína, beta-alanina y citrulina.", 78000, 115000, 11, 7, True),
        ("Pre-entreno Sandía 30 serv", "Cafeína, beta-alanina y citrulina.", 78000, 115000, 4, 5, True),
        ("Pre-entreno sin Estimulantes", "Bombeo sin cafeína, para entrenar de noche.", 70000, 105000, 7, 2, True),
    ],
    "Aminoácidos": [
        ("BCAA 2:1:1 300 g Limón", "Aminoácidos ramificados.", 58000, 89000, 10, 4, True),
        ("Glutamina 300 g", "L-glutamina pura, sin sabor.", 48000, 75000, 12, 4, True),
        ("EAA 30 serv Mango", "Aminoácidos esenciales.", 72000, 109000, 6, 2, True),
    ],
    "Vitaminas y salud": [
        ("Multivitamínico 90 tabletas", "Vitaminas y minerales, una al día.", 38000, 62000, 18, 6, True),
        ("Omega 3 100 softgels", "Aceite de pescado, EPA y DHA.", 35000, 58000, 15, 6, True),
        ("Vitamina D3 + K2 60 cápsulas", None, 28000, 45000, 9, 3, True),
        ("ZMA Magnesio + Zinc 90 cápsulas", "Para tomar antes de dormir.", 32000, 52000, 2, 3, True),
        ("Colágeno Hidrolizado 300 g", "Con vitamina C.", 45000, 72000, 13, 4, True),
    ],
    "Quemadores": [
        ("Termogénico 60 cápsulas", "Con cafeína y té verde.", 60000, 98000, 8, 4, True),
        ("L-Carnitina Líquida 473 ml", None, 42000, 68000, 10, 4, True),
        ("CLA 90 softgels", "Ácido linoleico conjugado.", 40000, 65000, 7, 2, True),
    ],
    "Accesorios": [
        ("Shaker 600 ml", "Con resorte mezclador.", 9000, 18000, 35, 9, True),
        ("Guantes de Gimnasio", "Talla única ajustable.", 18000, 35000, 12, 3, True),
        ("Straps de Agarre", "Par, en algodón reforzado.", 12000, 25000, 16, 3, True),
        ("Cinturón de Levantamiento", "Cuero, tallas M y L.", 65000, 110000, 4, 1, True),
        ("Toalla de Microfibra", None, 10000, 22000, 22, 3, True),
        ("Barra de Proteína (unidad)", "20 g de proteína. Sabor maní.", 5500, 9000, 48, 10, True),
        # Descontinuado: aparece en el catálogo pero no se puede vender.
        ("Shaker 500 ml (modelo anterior)", "Descontinuado.", 8000, 15000, 0, 0, False),
    ],
}

# ------------------------------ Clientes ------------------------------
CLIENTES = [
    # (nombre, correo, teléfono). Los primeros compran más seguido.
    ("Juan Pablo Restrepo", "juanpablo.restrepo@example.com", "300 555 0101"),
    ("María Fernanda López", "mafe.lopez@example.com", "301 555 0102"),
    ("Santiago Hernández", "santiago.hernandez@example.com", "310 555 0103"),
    ("Valentina Ospina", "valentina.ospina@example.com", "311 555 0104"),
    ("Andrés Felipe Cárdenas", "andres.cardenas@example.com", "312 555 0105"),
    ("Daniela Marín", "daniela.marin@example.com", "313 555 0106"),
    ("Sebastián Zapata", "sebastian.zapata@example.com", "314 555 0107"),
    ("Camila Giraldo", "camila.giraldo@example.com", "315 555 0108"),
    ("Mateo Arango", "mateo.arango@example.com", None),
    ("Luisa Fernanda Muñoz", "luisa.munoz@example.com", "316 555 0110"),
    ("Julián Castaño", "julian.castano@example.com", "317 555 0111"),
    ("Paula Andrea Vélez", "paula.velez@example.com", None),
    ("Esteban Quintero", "esteban.quintero@example.com", "318 555 0113"),
    ("Natalia Bedoya", "natalia.bedoya@example.com", "320 555 0114"),
    ("Felipe Montoya", "felipe.montoya@example.com", "321 555 0115"),
    ("Isabella Ramírez", "isabella.ramirez@example.com", "322 555 0116"),
    ("Gimnasio Fuerza Total", "compras.fuerzatotal@example.com", "604 555 0117"),
    ("Cliente de Mostrador", "mostrador@example.com", None),
]

# ----------------------------- Proveedores ----------------------------
PROVEEDORES = [
    dict(nombre="Distribuciones NutriAndes S.A.S.", nit="900.555.011-1", contacto="Jorge Mejía",
         telefono="604 555 0121", email="pedidos@nutriandes.example.com",
         direccion="Cra 50 # 10-20, bodega 4", ciudad="Medellín",
         notas="Proteínas y creatinas. Entrega los martes. Descuento desde 10 unidades."),
    dict(nombre="Importadora FitCol", nit="901.555.022-2", contacto="Diana Salazar",
         telefono="315 555 0122", email="ventas@fitcol.example.com", ciudad="Bogotá",
         notas="Pre-entrenos y quemadores. Despacha por transportadora, 2 a 3 días."),
    dict(nombre="Suplementos del Valle", contacto="Óscar", telefono="318 555 0123",
         ciudad="Cali", notas="Solo WhatsApp. Buen precio en aminoácidos."),
    dict(nombre="Accesorios Gym Pro", nit="900.555.044-4", telefono="604 555 0124",
         email="comercial@gympro.example.com", direccion="Cl 30 # 65-12", ciudad="Medellín",
         notas="Shakers, guantes, straps y cinturones. Pago contra entrega."),
    dict(nombre="Laboratorios VitaSalud", nit="800.555.055-5", contacto="Marcela Ríos",
         email="mrios@vitasalud.example.com", ciudad="Barranquilla",
         notas="Ya no trabajamos con ellos: demoraban los pedidos.", activo=False),
]

# Además de Nequi, Daviplata y Efectivo, que trae el script inicial.
METODOS_EXTRA = ["Transferencia"]
# Qué tanto se usa cada método (los que no estén aquí pesan 1).
PESO_METODO = {"Nequi": 40, "Efectivo": 35, "Transferencia": 15, "Daviplata": 10}

MOTIVOS_DESCUENTO = [
    "Cliente frecuente", "Promoción del mes", "Caja golpeada",
    "Compra por volumen", "Referido", None,
]

GASTOS_EXTRA_SEMANA = [
    ("Bolsas y empaques", 18000), ("Domicilios", 24000), ("Aseo del local", 15000),
    ("Pauta en Instagram", 50000), ("Papelería", 12000), ("Mantenimiento nevera", 40000),
    ("Muestras gratis", 20000),
]
# Lo que se anota en el cierre de un día cualquiera (concepto, detalle, monto).
GASTOS_DEL_DIA = [
    ("Domicilios", "1 envío", 8000), ("Domicilios", "2 envíos", 15000),
    ("Domicilios", "3 envíos", 22000), ("Gastos extra", "Hielo", 6000),
    ("Gastos extra", "Parqueadero", 5000), ("Gastos extra", "Cinta y marcadores", 9500),
]
GASTOS_EXTRA_MES = [("Servicios públicos", 185000), ("Internet", 89900), ("Contador", 150000)]

SEMANAS_ATRAS = 10       # semanas completas de historia, además de la actual
SEMILLA = 2026           # misma semilla => mismos datos cada vez


def _ahora() -> datetime:
    """El instante actual en la zona del negocio, sin zona (como lo guarda la base)."""
    try:
        return datetime.now(ZoneInfo(settings.ZONA_HORARIA)).replace(tzinfo=None)
    except ZoneInfoNotFoundError:
        return datetime.now()


def _contar(db, modelo) -> int:
    return db.scalar(select(func.count()).select_from(modelo))


# ------------------------------ Usuarios ------------------------------
def crear_usuarios(db) -> tuple[int, int]:
    creados = omitidos = 0
    for nombre, email, rol, activo in USUARIOS:
        if crud.get_usuario_por_email(db, email) is not None:
            omitidos += 1
            continue
        db.add(models.Usuario(
            nombre=nombre, email=email, rol=rol, activo=activo,
            password_hash=seguridad.hashear(CLAVE_PRUEBA),
        ))
        creados += 1
    db.commit()
    return creados, omitidos


# ------------------------------ Catálogo ------------------------------
def crear_catalogo(db) -> tuple[list[models.Producto], dict[int, int], dict[int, int]]:
    """
    Crea categorías y productos. Devuelve (productos, peso por id, stock final por id).

    Mientras se generan las ventas los productos tienen stock de sobra; el
    stock "de verdad" se pone al final con ajustar_stock().
    """
    productos, pesos, stock_final = [], {}, {}
    for nombre_categoria, filas in CATALOGO.items():
        categoria = models.Categoria(nombre=nombre_categoria)
        db.add(categoria)
        db.flush()
        for nombre, descripcion, costo, precio, stock, peso, activo in filas:
            producto = models.Producto(
                nombre=nombre, descripcion=descripcion,
                precio_compra=Decimal(costo), precio_venta=Decimal(precio),
                stock=100_000, activo=activo, categoria_id=categoria.id,
            )
            db.add(producto)
            db.flush()
            productos.append(producto)
            pesos[producto.id] = peso
            stock_final[producto.id] = stock
    db.commit()
    return productos, pesos, stock_final


def crear_clientes(db) -> list[models.Cliente]:
    clientes = [models.Cliente(nombre=n, email=e, telefono=t) for n, e, t in CLIENTES]
    db.add_all(clientes)
    db.commit()
    return clientes


def crear_proveedores(db) -> int:
    db.add_all(models.Proveedor(**datos) for datos in PROVEEDORES)
    db.commit()
    return len(PROVEEDORES)


def asegurar_metodos_pago(db) -> list[models.MetodoPago]:
    existentes = {m.nombre for m in crud.get_metodos_pago(db)}
    for nombre in METODOS_EXTRA:
        if nombre not in existentes:
            db.add(models.MetodoPago(nombre=nombre, activo=True))
    db.commit()
    return [m for m in crud.get_metodos_pago(db) if m.activo]


# ------------------------------- Ventas -------------------------------
def _momento(rng: random.Random, dia: date, ahora: datetime) -> datetime:
    """Una hora de atención (9:00 a 19:30) de ese día, nunca en el futuro."""
    abre = datetime.combine(dia, time(9, 0))
    cierra = datetime.combine(dia, time(19, 30))
    if dia == ahora.date():
        cierra = min(cierra, ahora - timedelta(minutes=1))
        if cierra <= abre:                       # todavía no son las 9
            abre = datetime.combine(dia, time.min)
            cierra = max(cierra, abre + timedelta(seconds=1))
    segundos = int((cierra - abre).total_seconds())
    return abre + timedelta(seconds=rng.randint(0, max(segundos, 1)))


def _estado(rng: random.Random, dias_atras: int) -> str:
    if dias_atras == 0:
        return rng.choices(["pendiente", "pagado"], [1, 2])[0]
    if dias_atras <= 3:
        return rng.choices(["pagado", "enviado", "entregado"], [3, 2, 5])[0]
    return rng.choices(
        ["entregado", "pagado", "enviado", "cancelado"], [88, 4, 3, 5]
    )[0]


def crear_ventas(db, productos, pesos, clientes, metodos, inicio: date) -> dict[str, int]:
    rng = random.Random(SEMILLA)
    ahora = _ahora()
    hoy = ahora.date()

    vendibles = [p for p in productos if p.activo]
    pesos_productos = [pesos[p.id] for p in vendibles]
    # Los primeros clientes de la lista compran bastante más que los últimos.
    pesos_clientes = [max(len(clientes) - i, 2) for i in range(len(clientes))]
    pesos_metodos = [PESO_METODO.get(m.nombre, 1) for m in metodos]

    cuenta = {"ventas": 0, "canceladas": 0, "con_descuento": 0, "pago_mixto": 0}
    dia = inicio
    while dia <= hoy:
        # Más movimiento viernes y sábado; el domingo es flojo.
        base = {4: (4, 7), 5: (4, 8), 6: (1, 3)}.get(dia.weekday(), (2, 5))
        n_ventas = rng.randint(*base)
        if dia == hoy:
            n_ventas = max(n_ventas, 4)          # que el empleado vea algo hoy
        momentos = sorted(_momento(rng, dia, ahora) for _ in range(n_ventas))

        for momento in momentos:
            # --- Productos ---
            n_lineas = rng.choices([1, 2, 3], [55, 32, 13])[0]
            elegidos: dict[int, models.Producto] = {}
            while len(elegidos) < n_lineas:
                producto = rng.choices(vendibles, pesos_productos)[0]
                elegidos[producto.id] = producto
            lineas = [(p, rng.choices([1, 2, 3], [80, 16, 4])[0]) for p in elegidos.values()]
            subtotal = sum((p.precio_venta * cantidad for p, cantidad in lineas), Decimal("0"))

            # --- Descuento (más o menos 1 de cada 8 ventas) ---
            descuento = None
            monto_descuento = Decimal("0")
            if rng.random() < 0.13 and subtotal >= 30000:
                motivo = rng.choice(MOTIVOS_DESCUENTO)
                if rng.random() < 0.6:
                    valor = Decimal(rng.choice([5, 10, 15]))
                    descuento = schemas.DescuentoCreate(tipo="porcentaje", valor=valor, motivo=motivo)
                    # El mismo redondeo que crud._calcular_descuento.
                    monto_descuento = (subtotal * valor / 100).quantize(
                        Decimal("0.01"), rounding=ROUND_HALF_UP
                    )
                else:
                    valor = Decimal(rng.choice([5000, 10000]))
                    descuento = schemas.DescuentoCreate(tipo="valor", valor=valor, motivo=motivo)
                    monto_descuento = valor
            total = subtotal - monto_descuento

            # --- Pagos: casi siempre uno; a veces mitad y mitad ---
            metodo = rng.choices(metodos, pesos_metodos)[0]
            pagos = [schemas.PagoVentaCreate(metodo_pago_id=metodo.id, monto=total)]
            if rng.random() < 0.17 and total >= 40000 and len(metodos) > 1:
                otro = rng.choice([m for m in metodos if m.id != metodo.id])
                primero = (total * Decimal(str(rng.uniform(0.3, 0.7))) / 1000).quantize(
                    Decimal("1")
                ) * 1000
                if Decimal("0") < primero < total:
                    pagos = [
                        schemas.PagoVentaCreate(metodo_pago_id=metodo.id, monto=primero),
                        schemas.PagoVentaCreate(metodo_pago_id=otro.id, monto=total - primero),
                    ]
                    cuenta["pago_mixto"] += 1

            venta = crud.create_venta(db, schemas.VentaCreate(
                cliente_id=rng.choices(clientes, pesos_clientes)[0].id,
                detalles=[
                    schemas.DetalleVentaCreate(producto_id=p.id, cantidad=cantidad)
                    for p, cantidad in lineas
                ],
                pagos=pagos,
                descuento=descuento,
            ))

            # create_venta la deja "pendiente" y con fecha de ahora: se mueve
            # al día que le toca y se le pone un estado acorde con su edad.
            venta.fecha = momento
            db.commit()
            estado = _estado(rng, (hoy - dia).days)
            if estado != venta.estado:
                # Por crud, para que cancelar devuelva el stock como en la app.
                crud.update_estado_venta(db, venta, estado)

            cuenta["ventas"] += 1
            cuenta["canceladas"] += estado == schemas.ESTADO_CANCELADO
            cuenta["con_descuento"] += descuento is not None
        dia += timedelta(days=1)
    return cuenta


def ajustar_stock(db, productos, stock_final) -> None:
    for producto in productos:
        producto.stock = stock_final[producto.id]
    db.commit()


# ------------------------------- Cuentas -------------------------------
def crear_cierres(db, inicio: date) -> dict[str, int]:
    """
    Cierra las semanas ya terminadas y los meses que queden completos.

    Antes de cada semana se cargan algunos de sus días, para que se vea cómo
    el cierre diario suma en el semanal: unos se cierran a mano y los demás
    los cierra la semana. En la semana en curso quedan cerrados los días que
    ya pasaron y el de hoy en borrador.
    """
    rng = random.Random(SEMILLA + 1)
    hoy = fechas.hoy()

    def conceptos(periodicidad: str) -> dict[str, int]:
        return {c.nombre: c.id for c in crud.get_conceptos_gasto(db, periodicidad)}

    def lineas(ids: dict[str, int], valores: list[tuple[str, str | None, int]]):
        # Si alguien renombró un concepto, esa línea simplemente no se carga.
        return [
            schemas.LineaGastoIn(concepto_id=ids[concepto], descripcion=detalle, monto=Decimal(monto))
            for concepto, detalle, monto in valores
            if concepto in ids
        ]

    diario = conceptos("diario")
    semanal, mensual = conceptos("semanal"), conceptos("mensual")
    cuenta = {"semanas_cerradas": 0, "meses_cerrados": 0, "borradores": 0, "dias_cargados": 0}
    meses: list[date] = []

    def cargar_dias(lunes: date) -> None:
        """Cierra con gastos algunos días de la semana (los que ya pasaron)."""
        for dia in cuentas.dias_de_semana(lunes):
            if dia > hoy or rng.random() < 0.45:      # ese día no se anotó nada
                continue
            datos = schemas.CierreGuardar(
                lineas=lineas(diario, rng.sample(GASTOS_DEL_DIA, rng.randint(1, 2)))
            )
            if dia == hoy:                            # la jornada no ha terminado
                cuentas.guardar(db, "diario", dia, datos)
            else:
                cuentas.cerrar(db, "diario", dia, datos)
            cuenta["dias_cargados"] += 1

    lunes = inicio
    while lunes <= hoy:
        valores = [("Arriendo", None, 250000), ("Sueldo", None, 350000)]
        domingo = lunes + timedelta(days=6)
        if diario:                                # sin la migración 10 no hay cierre diario
            cargar_dias(lunes)
        if domingo < hoy:                         # semana terminada: se cierra
            valores.append(("Ahorros", None, rng.choice([100000, 150000, 200000])))
            valores += [
                ("Gastos extra", detalle, monto)
                for detalle, monto in rng.sample(GASTOS_EXTRA_SEMANA, rng.randint(1, 3))
            ]
            cuentas.cerrar(db, "semanal", lunes, schemas.CierreGuardar(lineas=lineas(semanal, valores)))
            cuenta["semanas_cerradas"] += 1
            mes = cuentas.mes_de_semana(lunes)
            if mes not in meses:
                meses.append(mes)
        else:                                     # la semana en curso: borrador
            cuentas.guardar(db, "semanal", lunes, schemas.CierreGuardar(
                lineas=lineas(semanal, valores), notas="Semana en curso (datos de prueba).",
            ))
            cuenta["borradores"] += 1
        lunes += timedelta(days=7)

    for mes in meses:
        valores = [("Ahorros", None, 300000)] + [
            ("Gastos extra", detalle, monto) for detalle, monto in GASTOS_EXTRA_MES
        ]
        datos = schemas.CierreGuardar(lineas=lineas(mensual, valores))
        try:
            cuentas.cerrar(db, "mensual", mes, datos)
            cuenta["meses_cerrados"] += 1
        except cuentas.OperacionNoPermitida:
            # Al mes le faltan semanas por cerrar (es el mes en curso).
            db.rollback()
    return cuenta


def main() -> int:
    engine.echo = False                           # sin el SQL en consola

    if not settings.DEBUG:
        print("DEBUG está en False: esto parece una base real. No se carga nada.",
              file=sys.stderr)
        return 1

    db = SessionLocal()
    try:
        ocupadas = [
            modelo.__tablename__
            for modelo in (models.Categoria, models.Producto, models.Cliente,
                           models.Proveedor, models.Venta, models.Cierre)
            if _contar(db, modelo) > 0
        ]
        if ocupadas:
            print("La base ya tiene datos en: " + ", ".join(ocupadas) + ".\n"
                  "Este script solo carga sobre una base recién creada, para no "
                  "mezclar datos de prueba con los tuyos.", file=sys.stderr)
            return 1

        hoy = fechas.hoy()
        lunes_actual = hoy - timedelta(days=hoy.weekday())
        inicio = lunes_actual - timedelta(weeks=SEMANAS_ATRAS)

        creados, omitidos = crear_usuarios(db)
        productos, pesos, stock_final = crear_catalogo(db)
        clientes = crear_clientes(db)
        n_proveedores = crear_proveedores(db)
        metodos = asegurar_metodos_pago(db)
        ventas = crear_ventas(db, productos, pesos, clientes, metodos, inicio)
        ajustar_stock(db, productos, stock_final)
        cierres = crear_cierres(db, inicio)

        print(f"Usuarios de prueba: {creados} creados, {omitidos} ya existían")
        print(f"Categorías: {len(CATALOGO)} | Productos: {len(productos)} | "
              f"Clientes: {len(clientes)} | Proveedores: {n_proveedores} | "
              f"Métodos de pago: {len(metodos)}")
        print(f"Ventas: {ventas['ventas']} entre {inicio:%d/%m/%Y} y {hoy:%d/%m/%Y} "
              f"({ventas['canceladas']} canceladas, {ventas['con_descuento']} con "
              f"descuento, {ventas['pago_mixto']} con pago mixto)")
        print(f"Cuentas: {cierres['semanas_cerradas']} semanas cerradas, "
              f"{cierres['meses_cerrados']} meses cerrados, "
              f"{cierres['borradores']} semana en borrador, "
              f"{cierres['dias_cargados']} días con gastos cargados")
        print("\nLa contraseña de los usuarios de prueba es CLAVE_PRUEBA, "
              "al inicio de app/datos_prueba.py.")
        return 0
    except Exception as error:  # noqa: BLE001 - es un script de consola
        db.rollback()
        print(f"\nNo se pudo completar: {error}", file=sys.stderr)
        raise
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
