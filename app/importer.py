"""
Importación de ventas desde un Excel (el archivo 'Registro.xlsx').

El Excel tiene una fila por venta con estas columnas:

    FECHA | CLIENTE | METODO DE PAGO | ITEM | TOTAL | [COSTO]

Cada fila genera una venta con UNA forma de pago por el total. Si una venta
se pagó en dos métodos, regístrala desde el dashboard, no por el Excel.

Las cinco primeras son obligatorias. COSTO es opcional pero muy recomendable:
es lo que a ti te costó ese ítem. Sin ella la venta entra con costo 0 y en los
reportes aparece como ganancia del 100%, que no es cierto. Por eso el resumen
de la importación te dice cuántas filas quedaron 'sin_costo'.

Por cada fila creamos (o reutilizamos) el cliente, el método de pago y el
producto, y registramos la venta con una única línea de detalle (cantidad 1).

Decisiones de diseño:
- El cliente del Excel solo trae NOMBRE. Como la tabla exige un email único,
  sintetizamos uno del estilo  nombre.slug@import.vfit  (evitando duplicados).
- El producto puede no existir todavía: si es nuevo se crea bajo la categoría
  "Importados", con precio_venta = TOTAL de la fila, precio_compra = COSTO
  (o 0 si no viene) y stock 0.
- Si el producto YA existe con precio_compra en 0 y el Excel trae COSTO, se
  aprovecha para completarle el costo al catálogo.
- NO se descuenta stock: son ventas históricas, no movimientos de inventario
  del momento, así que dejamos el inventario actual intacto.
- La venta se marca como 'pagado' (son ventas ya realizadas) y conserva la
  FECHA del Excel.
"""

from __future__ import annotations

import io
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation

from openpyxl import load_workbook
from sqlalchemy.orm import Session

from app import models

CATEGORIA_IMPORTADOS = "Importados"

# Los precios se guardan como NUMERIC(10,2).
DOS_DECIMALES = Decimal("0.01")


@dataclass
class ResultadoImportacion:
    filas: int = 0
    ventas_creadas: int = 0
    clientes_creados: int = 0
    productos_creados: int = 0
    metodos_creados: int = 0
    costos_aplicados: int = 0
    sin_costo: int = 0
    errores: list[str] = field(default_factory=list)


def _normalizar(texto: str) -> str:
    """minúsculas, sin acentos y sin espacios sobrantes (para comparar)."""
    limpio = unicodedata.normalize("NFKD", str(texto)).encode("ascii", "ignore").decode()
    return limpio.strip().lower()


def _slug_email(nombre: str) -> str:
    base = _normalizar(nombre).replace(" ", ".")
    base = "".join(ch for ch in base if ch.isalnum() or ch in "._") or "cliente"
    return f"{base}@import.vfit"


# Sinónimos aceptados para cada columna del encabezado (normalizados).
_COLUMNAS = {
    "fecha": {"fecha", "fecha de compra", "fecha de venta", "date"},
    "cliente": {"cliente", "nombre", "customer"},
    "metodo": {"metodo de pago", "metodo", "metodo_pago", "pago", "payment"},
    "item": {"item", "producto", "articulo", "product"},
    "total": {"total", "monto", "valor", "importe", "precio", "precio venta"},
    "costo": {"costo", "costo unitario", "precio compra", "compra", "cost"},
}

# Sin estas cinco no se puede importar; 'costo' es opcional.
_OBLIGATORIAS = ("fecha", "cliente", "metodo", "item", "total")


def _mapear_columnas(encabezado: tuple) -> dict[str, int]:
    """Devuelve {campo: indice_de_columna} a partir de la fila de encabezado."""
    indices: dict[str, int] = {}
    for idx, celda in enumerate(encabezado):
        if celda is None:
            continue
        nombre = _normalizar(celda)
        for campo, alias in _COLUMNAS.items():
            if nombre in alias and campo not in indices:
                indices[campo] = idx
    faltan = [c for c in _OBLIGATORIAS if c not in indices]
    if faltan:
        raise ValueError(
            "El Excel no tiene las columnas esperadas. "
            f"Faltan: {', '.join(f.upper() for f in faltan)}. "
            "Se esperan: FECHA, CLIENTE, METODO DE PAGO, ITEM, TOTAL "
            "(y opcionalmente COSTO)."
        )
    return indices


def _a_fecha(valor) -> datetime:
    if isinstance(valor, datetime):
        return valor
    if valor is None or str(valor).strip() == "":
        return datetime.now()
    # Intentar formatos comunes (dd/mm/aaaa, aaaa-mm-dd).
    texto = str(valor).strip()
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(texto, fmt)
        except ValueError:
            continue
    raise ValueError(f"fecha inválida: '{texto}'")


def _a_decimal(valor, campo: str = "valor") -> Decimal:
    """
    Convierte una celda a Decimal respetando los separadores de miles y decimales.

    La versión anterior borraba TODO lo que no fuera dígito, así que "$1.234,50"
    se convertía en 123450: los centavos multiplicaban el importe por 100.
    Aquí distinguimos los dos separadores:

      "70.000"    -> 70000      (punto de miles, como se escriben los pesos)
      "70.000,50" -> 70000.50   (el separador más a la derecha manda)
      "$1,234.56" -> 1234.56    (formato en inglés)
      "12,5"      -> 12.5       (coma decimal)
    """
    if valor is None or str(valor).strip() == "":
        raise ValueError(f"{campo} vacío")
    if isinstance(valor, (int, float, Decimal)):
        numero = Decimal(str(valor))
        return numero.quantize(DOS_DECIMALES)

    texto = str(valor).strip()
    # Contabilidad: los negativos a veces vienen como "(1.000)".
    negativo = texto.startswith("-") or (texto.startswith("(") and texto.endswith(")"))

    limpio = "".join(ch for ch in texto if ch.isdigit() or ch in ".,")
    if not limpio:
        raise ValueError(f"{campo} inválido: '{valor}'")

    if "." in limpio and "," in limpio:
        # Vienen los dos: el que está más a la derecha es el decimal.
        decimal_sep = "." if limpio.rfind(".") > limpio.rfind(",") else ","
        miles_sep = "," if decimal_sep == "." else "."
        limpio = limpio.replace(miles_sep, "").replace(decimal_sep, ".")
    elif "." in limpio or "," in limpio:
        sep = "." if "." in limpio else ","
        partes = limpio.split(sep)
        # Varios separadores ("1.234.567") o exactamente 3 dígitos detrás
        # ("70.000") => es separador de miles. Si no, es el decimal.
        if len(partes) > 2 or len(partes[-1]) == 3:
            limpio = limpio.replace(sep, "")
        else:
            limpio = limpio.replace(sep, ".")

    try:
        numero = Decimal(limpio)
    except InvalidOperation:
        raise ValueError(f"{campo} inválido: '{valor}'")

    numero = numero.quantize(DOS_DECIMALES)
    return -numero if negativo else numero


def parsear_excel(contenido: bytes) -> list[dict]:
    """Lee los bytes del .xlsx y devuelve una lista de filas ya mapeadas."""
    try:
        wb = load_workbook(io.BytesIO(contenido), data_only=True, read_only=True)
    except Exception as exc:  # openpyxl lanza distintos errores según el archivo
        raise ValueError(f"No se pudo leer el archivo Excel: {exc}")

    ws = wb.active
    filas_iter = ws.iter_rows(values_only=True)
    try:
        encabezado = next(filas_iter)
    except StopIteration:
        raise ValueError("El Excel está vacío.")

    cols = _mapear_columnas(encabezado)

    filas: list[dict] = []
    for valores in filas_iter:
        # Saltar filas totalmente vacías.
        if valores is None or all(v is None or str(v).strip() == "" for v in valores):
            continue

        def celda(campo: str):
            i = cols.get(campo)
            if i is None:
                return None
            return valores[i] if i < len(valores) else None

        filas.append(
            {
                "fecha": celda("fecha"),
                "cliente": celda("cliente"),
                "metodo": celda("metodo"),
                "item": celda("item"),
                "total": celda("total"),
                "costo": celda("costo"),
            }
        )
    return filas


def importar_ventas(db: Session, contenido: bytes) -> ResultadoImportacion:
    """Procesa el Excel completo dentro de UNA transacción."""
    filas = parsear_excel(contenido)
    res = ResultadoImportacion(filas=len(filas))

    # Índices en memoria para no consultar la BD en cada fila.
    clientes = {_normalizar(c.nombre): c for c in db.query(models.Cliente).all()}
    emails = {c.email.lower() for c in db.query(models.Cliente.email).all() if c.email}
    metodos = {_normalizar(m.nombre): m for m in db.query(models.MetodoPago).all()}
    productos = {_normalizar(p.nombre): p for p in db.query(models.Producto).all()}

    categoria_import: models.Categoria | None = None

    def obtener_categoria_import() -> models.Categoria:
        nonlocal categoria_import
        if categoria_import is not None:
            return categoria_import
        cat = (
            db.query(models.Categoria)
            .filter(models.Categoria.nombre == CATEGORIA_IMPORTADOS)
            .first()
        )
        if cat is None:
            cat = models.Categoria(nombre=CATEGORIA_IMPORTADOS)
            db.add(cat)
            db.flush()
        categoria_import = cat
        return cat

    def obtener_cliente(nombre: str) -> models.Cliente:
        clave = _normalizar(nombre)
        if clave in clientes:
            return clientes[clave]
        email = _slug_email(nombre)
        if email.lower() in emails:
            base, dominio = email.split("@", 1)
            n = 2
            while f"{base}{n}@{dominio}".lower() in emails:
                n += 1
            email = f"{base}{n}@{dominio}"
        cliente = models.Cliente(nombre=str(nombre).strip(), email=email)
        db.add(cliente)
        db.flush()
        clientes[clave] = cliente
        emails.add(email.lower())
        res.clientes_creados += 1
        return cliente

    def obtener_metodo(nombre: str) -> models.MetodoPago:
        clave = _normalizar(nombre)
        if clave in metodos:
            return metodos[clave]
        metodo = models.MetodoPago(nombre=str(nombre).strip(), activo=True)
        db.add(metodo)
        db.flush()
        metodos[clave] = metodo
        res.metodos_creados += 1
        return metodo

    def obtener_producto(
        nombre: str, precio: Decimal, costo: Decimal | None
    ) -> models.Producto:
        clave = _normalizar(nombre)
        existente = productos.get(clave)
        if existente is not None:
            # Si el catálogo no tenía costo y el Excel sí lo trae, lo completamos:
            # a partir de ahí las ventas nuevas de ese producto sí calculan bien.
            if costo is not None and costo > 0 and Decimal(existente.precio_compra) == 0:
                existente.precio_compra = costo
            return existente
        producto = models.Producto(
            nombre=str(nombre).strip(),
            precio_compra=costo if costo is not None else Decimal("0"),
            precio_venta=precio,
            stock=0,
            activo=True,
            categoria_id=obtener_categoria_import().id,
        )
        db.add(producto)
        db.flush()
        productos[clave] = producto
        res.productos_creados += 1
        return producto

    for i, fila in enumerate(filas, start=2):  # fila 1 = encabezado
        try:
            nombre_cliente = fila["cliente"]
            nombre_metodo = fila["metodo"]
            nombre_item = fila["item"]
            if not (nombre_cliente and nombre_metodo and nombre_item):
                raise ValueError("faltan datos obligatorios (cliente, método o ítem)")

            fecha = _a_fecha(fila["fecha"])
            total = _a_decimal(fila["total"], "total")
            if total < 0:
                raise ValueError(f"el total no puede ser negativo: {total}")

            # El costo es opcional: si la columna no existe o la celda está
            # vacía, queda en None y heredamos el del catálogo.
            costo: Decimal | None = None
            if fila["costo"] is not None and str(fila["costo"]).strip() != "":
                costo = _a_decimal(fila["costo"], "costo")
                if costo < 0:
                    raise ValueError(f"el costo no puede ser negativo: {costo}")

            cliente = obtener_cliente(nombre_cliente)
            metodo = obtener_metodo(nombre_metodo)
            producto = obtener_producto(nombre_item, total, costo)

            # Prioridad del costo de la línea: el del Excel; si no vino, el que
            # tenga el producto en el catálogo.
            costo_linea = costo if costo is not None else Decimal(producto.precio_compra)
            if costo_linea > 0:
                if costo is not None:
                    # La fila traía su propio COSTO y lo aplicamos.
                    res.costos_aplicados += 1
            else:
                # Sin costo, esta venta aparecerá como 100% ganancia. Lo contamos
                # para poder avisártelo al terminar.
                res.sin_costo += 1

            venta = models.Venta(
                fecha=fecha,
                total=total,
                estado="pagado",
                cliente_id=cliente.id,
                # El Excel trae una sola forma de pago por fila, así que la
                # venta queda con un único pago por el total. Si algún día el
                # Excel trae pagos partidos, aquí se agregarían más filas.
                pagos=[
                    models.PagoVenta(metodo_pago_id=metodo.id, monto=total)
                ],
                detalles=[
                    models.DetalleVenta(
                        producto_id=producto.id,
                        cantidad=1,
                        precio_unitario=total,
                        costo_unitario=costo_linea,
                    )
                ],
            )
            db.add(venta)
            db.flush()
            res.ventas_creadas += 1
        except Exception as exc:
            res.errores.append(f"Fila {i}: {exc}")

    if res.ventas_creadas or res.clientes_creados or res.productos_creados or res.metodos_creados:
        db.commit()
    else:
        db.rollback()

    return res
