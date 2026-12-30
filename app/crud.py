"""
Capa CRUD (Create, Read, Update, Delete): aquí vive la lógica que HABLA con la
base de datos. Las rutas (routers) no tocan la BD directamente: llaman a estas
funciones. Así el código queda ordenado y fácil de probar.

'db: Session' es la sesión de base de datos que nos entrega la dependencia get_db.
"""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy.orm import Session

from app import fechas, models, schemas, seguridad


# ============================= USUARIOS ============================
# El hash de la contraseña se calcula aquí, nunca en los routers: así no hay
# forma de que una ruta nueva guarde una contraseña en claro por descuido.
def get_usuarios(db: Session) -> list[models.Usuario]:
    return db.query(models.Usuario).order_by(models.Usuario.nombre).all()


def get_usuario(db: Session, usuario_id: int) -> models.Usuario | None:
    return db.get(models.Usuario, usuario_id)


def get_usuario_por_email(db: Session, email: str) -> models.Usuario | None:
    # El email se guarda y se compara en minúsculas para que "Ana@x.co" y
    # "ana@x.co" sean el mismo usuario y no se puedan crear dos cuentas.
    return (
        db.query(models.Usuario)
        .filter(models.Usuario.email == email.lower().strip())
        .first()
    )


def contar_admins_activos(db: Session, excluyendo_id: int | None = None) -> int:
    """
    Cuántos administradores activos quedan.

    Sirve para no quedarse sin ninguno: si se desactiva, degrada o borra al
    último admin, nadie podría volver a entrar a gestionar usuarios.
    """
    consulta = db.query(models.Usuario).filter(
        models.Usuario.rol == seguridad.ROL_ADMIN,
        models.Usuario.activo.is_(True),
    )
    if excluyendo_id is not None:
        consulta = consulta.filter(models.Usuario.id != excluyendo_id)
    return consulta.count()


def create_usuario(db: Session, data: schemas.UsuarioCreate) -> models.Usuario:
    usuario = models.Usuario(
        nombre=data.nombre.strip(),
        email=str(data.email).lower().strip(),
        password_hash=seguridad.hashear(data.password),
        rol=data.rol,
        activo=data.activo,
    )
    db.add(usuario)
    db.commit()
    db.refresh(usuario)
    return usuario


def update_usuario(
    db: Session, usuario: models.Usuario, data: schemas.UsuarioUpdate
) -> models.Usuario:
    for campo, valor in data.model_dump(exclude_unset=True).items():
        if campo == "email" and valor is not None:
            valor = str(valor).lower().strip()
        setattr(usuario, campo, valor)
    db.commit()
    db.refresh(usuario)
    return usuario


def cambiar_password(db: Session, usuario: models.Usuario, nueva: str) -> models.Usuario:
    usuario.password_hash = seguridad.hashear(nueva)
    db.commit()
    db.refresh(usuario)
    return usuario


def delete_usuario(db: Session, usuario: models.Usuario) -> None:
    db.delete(usuario)
    db.commit()


def autenticar(db: Session, email: str, password: str) -> models.Usuario | None:
    """
    Comprueba las credenciales del login.

    Devuelve None tanto si el email no existe como si la contraseña es
    incorrecta, a propósito: el router responde lo mismo en ambos casos para
    no revelar qué correos están registrados.
    """
    usuario = get_usuario_por_email(db, email)
    if usuario is None:
        # Aun así verificamos contra un hash falso. Si respondiéramos de
        # inmediato, el tiempo de respuesta delataría qué correos existen.
        seguridad.verificar(password, seguridad.HASH_SENUELO)
        return None
    if not seguridad.verificar(password, usuario.password_hash):
        return None
    return usuario


# ============================ CATEGORÍAS =============================
def get_categorias(db: Session) -> list[models.Categoria]:
    return db.query(models.Categoria).order_by(models.Categoria.id).all()


def get_categoria(db: Session, categoria_id: int) -> models.Categoria | None:
    return db.get(models.Categoria, categoria_id)


def create_categoria(db: Session, data: schemas.CategoriaCreate) -> models.Categoria:
    categoria = models.Categoria(nombre=data.nombre)
    db.add(categoria)      # 1) marca el objeto para guardar
    db.commit()            # 2) confirma la transacción (ejecuta el INSERT)
    db.refresh(categoria)  # 3) recarga desde la BD para traer el id generado
    return categoria


def update_categoria(
    db: Session, categoria: models.Categoria, data: schemas.CategoriaUpdate
) -> models.Categoria:
    # exclude_unset=True => solo tomamos los campos que el cliente realmente envió.
    for campo, valor in data.model_dump(exclude_unset=True).items():
        setattr(categoria, campo, valor)
    db.commit()
    db.refresh(categoria)
    return categoria


def delete_categoria(db: Session, categoria: models.Categoria) -> None:
    db.delete(categoria)
    db.commit()


# ============================= PRODUCTOS ============================
def get_productos(db: Session, skip: int = 0, limit: int = 100) -> list[models.Producto]:
    # skip/limit => paginación: no traer 10.000 productos de una sola vez.
    # El orden fijo es obligatorio al paginar: sin él, Postgres puede repetir
    # un producto en dos páginas y saltarse otro.
    return (
        db.query(models.Producto)
        .order_by(models.Producto.id)
        .offset(skip)
        .limit(limit)
        .all()
    )


def get_producto(db: Session, producto_id: int) -> models.Producto | None:
    return db.get(models.Producto, producto_id)


def create_producto(db: Session, data: schemas.ProductoCreate) -> models.Producto:
    producto = models.Producto(**data.model_dump())
    db.add(producto)
    db.commit()
    db.refresh(producto)
    return producto


def update_producto(
    db: Session, producto: models.Producto, data: schemas.ProductoUpdate
) -> models.Producto:
    for campo, valor in data.model_dump(exclude_unset=True).items():
        setattr(producto, campo, valor)
    db.commit()
    db.refresh(producto)
    return producto


def delete_producto(db: Session, producto: models.Producto) -> None:
    db.delete(producto)
    db.commit()


# ============================= CLIENTES ============================
def get_clientes(db: Session) -> list[models.Cliente]:
    return db.query(models.Cliente).order_by(models.Cliente.id).all()


def get_cliente(db: Session, cliente_id: int) -> models.Cliente | None:
    return db.get(models.Cliente, cliente_id)


def get_cliente_por_email(db: Session, email: str) -> models.Cliente | None:
    return db.query(models.Cliente).filter(models.Cliente.email == email).first()


def create_cliente(db: Session, data: schemas.ClienteCreate) -> models.Cliente:
    cliente = models.Cliente(**data.model_dump())
    db.add(cliente)
    db.commit()
    db.refresh(cliente)
    return cliente


def update_cliente(
    db: Session, cliente: models.Cliente, data: schemas.ClienteUpdate
) -> models.Cliente:
    for campo, valor in data.model_dump(exclude_unset=True).items():
        setattr(cliente, campo, valor)
    db.commit()
    db.refresh(cliente)
    return cliente


def delete_cliente(db: Session, cliente: models.Cliente) -> None:
    db.delete(cliente)
    db.commit()


# ============================ PROVEEDORES ==========================
# Directorio suelto: no lo referencia nadie, así que borrar un proveedor no
# puede romper ninguna llave foránea.
def get_proveedores(db: Session) -> list[models.Proveedor]:
    # Ordenados por nombre: es una agenda, se lee alfabéticamente.
    return db.query(models.Proveedor).order_by(models.Proveedor.nombre).all()


def get_proveedor(db: Session, proveedor_id: int) -> models.Proveedor | None:
    return db.get(models.Proveedor, proveedor_id)


def get_proveedor_por_nombre(db: Session, nombre: str) -> models.Proveedor | None:
    return (
        db.query(models.Proveedor)
        .filter(models.Proveedor.nombre == nombre)
        .first()
    )


def create_proveedor(db: Session, data: schemas.ProveedorCreate) -> models.Proveedor:
    proveedor = models.Proveedor(**data.model_dump())
    db.add(proveedor)
    db.commit()
    db.refresh(proveedor)
    return proveedor


def update_proveedor(
    db: Session, proveedor: models.Proveedor, data: schemas.ProveedorUpdate
) -> models.Proveedor:
    for campo, valor in data.model_dump(exclude_unset=True).items():
        setattr(proveedor, campo, valor)
    db.commit()
    db.refresh(proveedor)
    return proveedor


def delete_proveedor(db: Session, proveedor: models.Proveedor) -> None:
    db.delete(proveedor)
    db.commit()


# ========================= MÉTODOS DE PAGO =========================
def get_metodos_pago(db: Session) -> list[models.MetodoPago]:
    return db.query(models.MetodoPago).order_by(models.MetodoPago.id).all()


def get_metodo_pago(db: Session, metodo_id: int) -> models.MetodoPago | None:
    return db.get(models.MetodoPago, metodo_id)


def create_metodo_pago(
    db: Session, data: schemas.MetodoPagoCreate
) -> models.MetodoPago:
    metodo = models.MetodoPago(**data.model_dump())
    db.add(metodo)
    db.commit()
    db.refresh(metodo)
    return metodo


def update_metodo_pago(
    db: Session, metodo: models.MetodoPago, data: schemas.MetodoPagoUpdate
) -> models.MetodoPago:
    for campo, valor in data.model_dump(exclude_unset=True).items():
        setattr(metodo, campo, valor)
    db.commit()
    db.refresh(metodo)
    return metodo


def delete_metodo_pago(db: Session, metodo: models.MetodoPago) -> None:
    db.delete(metodo)
    db.commit()


# ======================= CONCEPTOS DE GASTO ========================
# El catálogo de las cuentas (Arriendo, Sueldo, Ahorros...). Los cierres en
# sí viven en app/cuentas.py, porque además de leer y escribir calculan.
def get_conceptos_gasto(
    db: Session, periodicidad: str | None = None
) -> list[models.ConceptoGasto]:
    consulta = db.query(models.ConceptoGasto)
    if periodicidad is not None:
        consulta = consulta.filter(models.ConceptoGasto.periodicidad == periodicidad)
    return consulta.order_by(
        models.ConceptoGasto.periodicidad.desc(),  # 'semanal' antes que 'mensual'
        models.ConceptoGasto.orden,
        models.ConceptoGasto.nombre,
    ).all()


def get_concepto_gasto(db: Session, concepto_id: int) -> models.ConceptoGasto | None:
    return db.get(models.ConceptoGasto, concepto_id)


def get_concepto_gasto_por_nombre(
    db: Session, periodicidad: str, nombre: str
) -> models.ConceptoGasto | None:
    return (
        db.query(models.ConceptoGasto)
        .filter(
            models.ConceptoGasto.periodicidad == periodicidad,
            models.ConceptoGasto.nombre == nombre,
        )
        .first()
    )


def create_concepto_gasto(
    db: Session, data: schemas.ConceptoGastoCreate
) -> models.ConceptoGasto:
    concepto = models.ConceptoGasto(**data.model_dump())
    db.add(concepto)
    db.commit()
    db.refresh(concepto)
    return concepto


def update_concepto_gasto(
    db: Session, concepto: models.ConceptoGasto, data: schemas.ConceptoGastoUpdate
) -> models.ConceptoGasto:
    for campo, valor in data.model_dump(exclude_unset=True).items():
        setattr(concepto, campo, valor)
    db.commit()
    db.refresh(concepto)
    return concepto


def delete_concepto_gasto(db: Session, concepto: models.ConceptoGasto) -> None:
    db.delete(concepto)
    db.commit()


# =============================== VENTAS ============================
def get_ventas(db: Session, dia: date | None = None) -> list[models.Venta]:
    """
    Las ventas. Con 'dia', solo las de ese día.

    El filtro compara contra el rango [00:00, 00:00 del siguiente) en vez de
    usar DATE(fecha), para que PostgreSQL pueda aprovechar ix_venta_fecha.
    """
    consulta = db.query(models.Venta)
    if dia is not None:
        inicio, fin = fechas.rango_dia(dia)
        consulta = consulta.filter(
            models.Venta.fecha >= inicio, models.Venta.fecha < fin
        )
    return consulta.all()


def get_venta(db: Session, venta_id: int) -> models.Venta | None:
    return db.get(models.Venta, venta_id)


def _calcular_descuento(
    subtotal: Decimal, pedido: schemas.DescuentoCreate | None
) -> tuple[Decimal, Decimal | None, str | None]:
    """
    Convierte el descuento pedido en pesos: (monto, porcentaje, motivo).

    Un porcentaje se redondea a centavos con ROUND_HALF_UP, igual que lo hace
    el dashboard, para que el total que ve el usuario coincida con el que se
    guarda. El descuento tiene que dejar algo por cobrar: una venta de $0 no
    tendría pagos.
    """
    if pedido is None:
        return Decimal("0"), None, None

    motivo = (pedido.motivo or "").strip() or None
    if pedido.tipo == "porcentaje":
        if pedido.valor >= 100:
            raise ValueError("El descuento en porcentaje debe ser menor al 100%")
        porcentaje = pedido.valor.quantize(Decimal("0.01"))
        monto = (subtotal * porcentaje / 100).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
    else:
        porcentaje = None
        monto = pedido.valor.quantize(Decimal("0.01"))

    if monto >= subtotal:
        raise ValueError(
            f"El descuento ({monto}) no puede ser igual o mayor al subtotal ({subtotal})"
        )
    return monto, porcentaje, motivo


def create_venta(db: Session, data: schemas.VentaCreate) -> models.Venta:
    """
    Crear una venta es la operación más interesante porque toca varias tablas:
    1) Recorremos cada línea de detalle.
    2) Buscamos el producto para tomar su PRECIO ACTUAL (no confiamos en el
       precio que mande el cliente) y verificamos que haya stock.
    3) Descontamos el stock.
    4) Calculamos el total sumando cantidad * precio_unitario.
    5) Restamos el descuento, si lo hay.
    6) Validamos que las formas de pago sumen ese total exacto.
    7) Guardamos todo dentro de UNA transacción: si algo falla, no se guarda nada.
    """
    total = Decimal("0")
    detalles: list[models.DetalleVenta] = []

    for linea in data.detalles:
        producto = db.get(models.Producto, linea.producto_id)
        if producto is None:
            raise ValueError(f"El producto con id {linea.producto_id} no existe")
        if not producto.activo:
            raise ValueError(f"El producto '{producto.nombre}' no está activo")
        if producto.stock < linea.cantidad:
            raise ValueError(
                f"Stock insuficiente de '{producto.nombre}' "
                f"(disponible: {producto.stock}, solicitado: {linea.cantidad})"
            )

        producto.stock -= linea.cantidad
        subtotal = producto.precio_venta * linea.cantidad
        total += subtotal

        detalles.append(
            models.DetalleVenta(
                producto_id=producto.id,
                cantidad=linea.cantidad,
                precio_unitario=producto.precio_venta,
                costo_unitario=producto.precio_compra,
            )
        )

    # --- Descuento ---
    # 'total' hasta aquí es el subtotal de lista; el descuento se le resta y
    # lo que queda es lo que paga el cliente (y lo que deben sumar los pagos).
    descuento, porcentaje, motivo = _calcular_descuento(total, data.descuento)
    total -= descuento

    # --- Formas de pago ---
    # Una venta puede pagarse con varias (parte en efectivo, parte por Nequi).
    # Tres reglas, todas verificadas ANTES de guardar nada:
    pagos: list[models.PagoVenta] = []
    metodos_vistos: set[int] = set()
    total_pagado = Decimal("0")

    for pago in data.pagos:
        metodo = db.get(models.MetodoPago, pago.metodo_pago_id)
        if metodo is None:
            raise ValueError(
                f"El método de pago con id {pago.metodo_pago_id} no existe"
            )
        if not metodo.activo:
            raise ValueError(f"El método de pago '{metodo.nombre}' no está activo")
        # 1) Un método no se repite: "$60.000 efectivo + $40.000 efectivo" es
        #    en realidad "$100.000 efectivo".
        if metodo.id in metodos_vistos:
            raise ValueError(
                f"El método de pago '{metodo.nombre}' está repetido; "
                "súmalo en una sola línea"
            )
        metodos_vistos.add(metodo.id)
        total_pagado += pago.monto
        pagos.append(
            models.PagoVenta(metodo_pago_id=metodo.id, monto=pago.monto)
        )

    # 2) Los pagos tienen que sumar EXACTAMENTE el total de la venta.
    #    Se compara con Decimal (no con float) para que no falle por centavos.
    if total_pagado != total:
        diferencia = total - total_pagado
        falta = diferencia > 0
        raise ValueError(
            f"Los pagos suman {total_pagado} y el total de la venta es {total}: "
            f"{'faltan' if falta else 'sobran'} {abs(diferencia)}"
        )

    venta = models.Venta(
        cliente_id=data.cliente_id,
        total=total,
        estado="pendiente",
        descuento=descuento,
        descuento_porcentaje=porcentaje,
        descuento_motivo=motivo,
        detalles=detalles,  # SQLAlchemy guarda la venta, detalles y pagos juntos
        pagos=pagos,
    )
    db.add(venta)
    db.commit()
    db.refresh(venta)
    return venta


def update_estado_venta(db: Session, venta: models.Venta, estado: str) -> models.Venta:
    """
    Cambia el estado de una venta y ajusta el inventario en consecuencia.

    El estado no es una simple etiqueta: CANCELAR una venta significa que esos
    productos vuelven a estar disponibles, así que le devolvemos el stock.
    Y si luego revives una venta cancelada, hay que volver a descontarlo
    (verificando antes que siga habiendo existencias).

    Nota: las ventas históricas que entraron por el importador de Excel nunca
    descontaron stock (son ventas ya ocurridas). Cancelar una de ellas sí
    sumaría inventario, así que revísalo si llegas a cancelar una importada.
    """
    anterior = venta.estado
    if anterior == estado:
        return venta

    if estado == schemas.ESTADO_CANCELADO:
        # Cancelar: el inventario vuelve a la estantería.
        for linea in venta.detalles:
            producto = db.get(models.Producto, linea.producto_id)
            if producto is not None:
                producto.stock += linea.cantidad

    elif anterior == schemas.ESTADO_CANCELADO:
        # Revivir una venta cancelada: validamos TODO antes de tocar nada,
        # para no quedarnos con medio inventario descontado.
        for linea in venta.detalles:
            producto = db.get(models.Producto, linea.producto_id)
            if producto is None:
                raise ValueError(
                    f"El producto con id {linea.producto_id} ya no existe; "
                    "no se puede reactivar la venta"
                )
            if producto.stock < linea.cantidad:
                raise ValueError(
                    f"No hay stock para reactivar la venta: '{producto.nombre}' "
                    f"(disponible: {producto.stock}, necesario: {linea.cantidad})"
                )
        for linea in venta.detalles:
            producto = db.get(models.Producto, linea.producto_id)
            producto.stock -= linea.cantidad

    venta.estado = estado
    db.commit()
    db.refresh(venta)
    return venta


def datos_para_factura(
    db: Session, venta: models.Venta
) -> tuple[models.Cliente | None, dict[int, str], dict[int, str]]:
    """
    Trae de una vez todo lo que la factura necesita además de la venta:
    el cliente (None si se vendió sin cliente) y los nombres de los productos
    y métodos que aparecen en ella.

    Se resuelve con dos consultas (una por tabla) en vez de una por línea, que
    es el clásico problema N+1: con 10 productos serían 10 viajes a la base.
    """
    cliente = (
        db.get(models.Cliente, venta.cliente_id)
        if venta.cliente_id is not None
        else None
    )

    ids_producto = {linea.producto_id for linea in venta.detalles}
    nombres_producto = (
        dict(
            db.query(models.Producto.id, models.Producto.nombre)
            .filter(models.Producto.id.in_(ids_producto))
            .all()
        )
        if ids_producto
        else {}
    )

    ids_metodo = {pago.metodo_pago_id for pago in venta.pagos}
    nombres_metodo = (
        dict(
            db.query(models.MetodoPago.id, models.MetodoPago.nombre)
            .filter(models.MetodoPago.id.in_(ids_metodo))
            .all()
        )
        if ids_metodo
        else {}
    )

    return cliente, nombres_producto, nombres_metodo


# ===================== DEPENDENCIAS PARA BORRAR =====================
# Antes de borrar algo, contamos quién lo está usando. Así la API puede
# responder "no puedo, tiene 3 ventas asociadas" (409) en lugar de dejar que
# PostgreSQL reviente la llave foránea y devolver un 500 sin explicación.
def contar_productos_de_categoria(db: Session, categoria_id: int) -> int:
    return (
        db.query(models.Producto)
        .filter(models.Producto.categoria_id == categoria_id)
        .count()
    )


def contar_ventas_de_cliente(db: Session, cliente_id: int) -> int:
    return db.query(models.Venta).filter(models.Venta.cliente_id == cliente_id).count()


def contar_ventas_de_metodo_pago(db: Session, metodo_id: int) -> int:
    """Cuántas ventas incluyen este método entre sus formas de pago."""
    return (
        db.query(models.PagoVenta.venta_id)
        .filter(models.PagoVenta.metodo_pago_id == metodo_id)
        .distinct()
        .count()
    )


def contar_ventas_de_producto(db: Session, producto_id: int) -> int:
    """Cuántas líneas de venta referencian este producto."""
    return (
        db.query(models.DetalleVenta)
        .filter(models.DetalleVenta.producto_id == producto_id)
        .count()
    )


def contar_gastos_de_concepto(db: Session, concepto_id: int) -> int:
    """Cuántos valores de cierres usan este concepto."""
    return (
        db.query(models.GastoCierre)
        .filter(models.GastoCierre.concepto_id == concepto_id)
        .count()
    )
