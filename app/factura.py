"""
Generación de la factura en PDF.

Este módulo NO toca la base de datos ni sabe de FastAPI: recibe una venta ya
cargada y devuelve los bytes del PDF. Así se puede usar desde el endpoint de
descarga, desde el envío por correo, o desde un script, sin duplicar nada.

¿Por qué no se guarda el PDF en disco ni en la base?
Porque se puede reconstruir exacto cuando haga falta: los datos que importan
(precios, montos, fecha) quedan congelados en detalle_venta y pago_venta desde
el momento de la venta. Guardar binarios solo añadiría peso y algo más que
mantener sincronizado.

El número de factura sale del id de la venta, que ya es consecutivo e
irrepetible: la venta 29 es la factura V-FIT-000029. Si algún día necesitas un
consecutivo aparte (resolución DIAN, varias sucursales, rangos autorizados),
ese es el momento de crear una tabla 'factura' con su propia numeración.
"""

from __future__ import annotations

import io
from datetime import datetime
from decimal import Decimal

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app import models
from app.config import settings

# Paleta: el mismo turquesa de marca que usa el dashboard.
MARCA = colors.HexColor("#0197b2")
MARCA_SUAVE = colors.HexColor("#e9f7fa")
TINTA = colors.HexColor("#101828")
GRIS = colors.HexColor("#667085")
LINEA = colors.HexColor("#e7eaee")

ESTADOS_LEGIBLES = {
    "pendiente": "Pendiente",
    "pagado": "Pagado",
    "enviado": "Enviado",
    "entregado": "Entregado",
    "cancelado": "ANULADA",
}


def numero_factura(venta_id: int) -> str:
    """V-FIT-000029 para la venta 29."""
    prefijo = settings.FACTURA_PREFIJO.strip()
    consecutivo = f"{venta_id:06d}"
    return f"{prefijo}-{consecutivo}" if prefijo else consecutivo


def nombre_archivo(venta_id: int) -> str:
    return f"factura-{numero_factura(venta_id)}.pdf"


def pesos(valor: Decimal | float | int) -> str:
    """
    Formatea en pesos colombianos: $ 1.234.567,89

    Se hace a mano porque locale.setlocale depende de que el sistema tenga el
    locale es_CO instalado, y en un servidor normalmente no está.
    """
    numero = Decimal(str(valor)).quantize(Decimal("0.01"))
    entero, _, decimales = f"{abs(numero):.2f}".partition(".")
    # Puntos de miles cada 3 dígitos, de derecha a izquierda.
    grupos = []
    while len(entero) > 3:
        grupos.insert(0, entero[-3:])
        entero = entero[:-3]
    grupos.insert(0, entero)
    formateado = ".".join(grupos)
    # Los centavos solo se muestran si los hay: casi nunca, en pesos.
    if decimales != "00":
        formateado = f"{formateado},{decimales}"
    signo = "-" if numero < 0 else ""
    return f"{signo}$ {formateado}"


def _estilos() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    return {
        "titulo": ParagraphStyle(
            "titulo", parent=base["Title"], fontSize=20, textColor=MARCA,
            alignment=0, spaceAfter=0,
        ),
        "empresa": ParagraphStyle(
            "empresa", parent=base["Normal"], fontSize=8.5, textColor=GRIS,
            leading=12,
        ),
        "etiqueta": ParagraphStyle(
            "etiqueta", parent=base["Normal"], fontSize=7.5, textColor=GRIS,
            leading=11, spaceAfter=1,
        ),
        "valor": ParagraphStyle(
            "valor", parent=base["Normal"], fontSize=10, textColor=TINTA,
            leading=13,
        ),
        "celda": ParagraphStyle(
            "celda", parent=base["Normal"], fontSize=9, textColor=TINTA,
            leading=12,
        ),
        "pie": ParagraphStyle(
            "pie", parent=base["Normal"], fontSize=7.5, textColor=GRIS,
            leading=11, alignment=1,
        ),
    }


def _datos_empresa(est: dict) -> list:
    """Bloque con los datos del negocio, omitiendo los que no estén puestos."""
    lineas = [f"<b>{settings.EMPRESA_NOMBRE}</b>"]
    if settings.EMPRESA_NIT:
        lineas.append(f"NIT {settings.EMPRESA_NIT}")
    if settings.EMPRESA_DIRECCION:
        lineas.append(settings.EMPRESA_DIRECCION)
    contacto = " · ".join(
        x for x in (settings.EMPRESA_TELEFONO, settings.EMPRESA_EMAIL) if x
    )
    if contacto:
        lineas.append(contacto)
    return [Paragraph("<br/>".join(lineas), est["empresa"])]


def generar_pdf(
    venta: models.Venta,
    cliente: models.Cliente | None,
    nombres_producto: dict[int, str],
    nombres_metodo: dict[int, str],
) -> bytes:
    """
    Arma el PDF de la factura y devuelve sus bytes.

    Sin cliente, la factura sale a nombre de "Consumidor final".

    Los nombres de producto y método llegan resueltos en diccionarios para no
    disparar una consulta por cada línea (el clásico problema N+1).
    """
    est = _estilos()
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=f"Factura {numero_factura(venta.id)}",
        author=settings.EMPRESA_NOMBRE,
    )

    historia = []

    # ----------------------------- Encabezado -----------------------------
    encabezado = Table(
        [[
            [Paragraph("FACTURA DE VENTA", est["titulo"]), Spacer(1, 4), *_datos_empresa(est)],
            [
                Paragraph("Número", est["etiqueta"]),
                Paragraph(f"<b>{numero_factura(venta.id)}</b>", est["valor"]),
                Spacer(1, 6),
                Paragraph("Fecha", est["etiqueta"]),
                Paragraph(venta.fecha.strftime("%d/%m/%Y %H:%M"), est["valor"]),
                Spacer(1, 6),
                Paragraph("Estado", est["etiqueta"]),
                Paragraph(
                    ESTADOS_LEGIBLES.get(venta.estado, venta.estado), est["valor"]
                ),
            ],
        ]],
        colWidths=[105 * mm, 60 * mm],
    )
    encabezado.setStyle(
        TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ])
    )
    historia.append(encabezado)
    historia.append(Spacer(1, 14))

    # Una venta cancelada no debe confundirse con una válida.
    if venta.estado == "cancelado":
        aviso = Table(
            [[Paragraph(
                "<b>VENTA ANULADA</b> — este documento no tiene validez como "
                "comprobante de pago.", est["celda"]
            )]],
            colWidths=[165 * mm],
        )
        aviso.setStyle(
            TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#fee4e2")),
                ("TEXTCOLOR", (0, 0), (-1, -1), colors.HexColor("#b42318")),
                ("BOX", (0, 0), (-1, -1), 0.7, colors.HexColor("#fecdca")),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
            ])
        )
        historia.append(aviso)
        historia.append(Spacer(1, 12))

    # ------------------------------- Cliente ------------------------------
    if cliente is None:
        datos_cliente = ["<b>Consumidor final</b>"]
    else:
        datos_cliente = [f"<b>{cliente.nombre}</b>", cliente.email]
        if cliente.telefono:
            datos_cliente.append(f"Tel. {cliente.telefono}")
    bloque_cliente = Table(
        [
            [Paragraph("CLIENTE", est["etiqueta"])],
            [Paragraph("<br/>".join(datos_cliente), est["celda"])],
        ],
        colWidths=[165 * mm],
    )
    bloque_cliente.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), MARCA_SUAVE),
            ("LEFTPADDING", (0, 0), (-1, -1), 10),
            ("RIGHTPADDING", (0, 0), (-1, -1), 10),
            ("TOPPADDING", (0, 0), (0, 0), 8),
            ("BOTTOMPADDING", (0, 1), (0, 1), 8),
        ])
    )
    historia.append(bloque_cliente)
    historia.append(Spacer(1, 14))

    # ------------------------------- Detalle ------------------------------
    filas = [["Producto", "Cant.", "Precio unit.", "Subtotal"]]
    for linea in venta.detalles:
        nombre = nombres_producto.get(linea.producto_id, f"Producto #{linea.producto_id}")
        subtotal = Decimal(linea.precio_unitario) * linea.cantidad
        filas.append([
            Paragraph(nombre, est["celda"]),
            str(linea.cantidad),
            pesos(linea.precio_unitario),
            pesos(subtotal),
        ])

    tabla = Table(filas, colWidths=[85 * mm, 18 * mm, 31 * mm, 31 * mm], repeatRows=1)
    tabla.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), MARCA),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, 0), 8.5),
            ("FONTSIZE", (0, 1), (-1, -1), 9),
            ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 7),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ("LINEBELOW", (0, 1), (-1, -2), 0.4, LINEA),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#fafbfc")]),
        ])
    )
    historia.append(tabla)

    # ------------------------- Subtotal y descuento -----------------------
    # Solo si hubo descuento: sin él, el subtotal sería igual al total y
    # repetirlo no aporta nada.
    descuento = Decimal(venta.descuento or 0)
    if descuento > 0:
        etiqueta = "Descuento"
        if venta.descuento_porcentaje is not None:
            etiqueta += f" ({Decimal(venta.descuento_porcentaje).normalize():f}%)"
        if venta.descuento_motivo:
            etiqueta += f" · {venta.descuento_motivo}"
        resumen = Table(
            [
                ["Subtotal", pesos(Decimal(venta.total) + descuento)],
                [etiqueta, "-" + pesos(descuento)],
            ],
            colWidths=[134 * mm, 31 * mm],
        )
        resumen.setStyle(
            TableStyle([
                ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                ("FONTSIZE", (0, 0), (-1, -1), 9.5),
                ("TEXTCOLOR", (0, 0), (-1, -1), TINTA),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ])
        )
        historia.append(Spacer(1, 4))
        historia.append(resumen)

    # -------------------------------- Total -------------------------------
    total = Table(
        [["TOTAL", pesos(venta.total)]],
        colWidths=[134 * mm, 31 * mm],
    )
    total.setStyle(
        TableStyle([
            ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
            ("FONTNAME", (0, 0), (-1, -1), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 11.5),
            ("TEXTCOLOR", (0, 0), (-1, -1), TINTA),
            ("TOPPADDING", (0, 0), (-1, -1), 9),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ("LINEABOVE", (0, 0), (-1, 0), 1.1, MARCA),
        ])
    )
    historia.append(total)
    historia.append(Spacer(1, 16))

    # ---------------------------- Formas de pago --------------------------
    # Una venta puede haberse pagado con varias (parte efectivo, parte Nequi),
    # así que siempre se detallan, aunque sea una sola.
    filas_pago = [["Forma de pago", "Monto"]]
    for pago in venta.pagos:
        filas_pago.append([
            nombres_metodo.get(pago.metodo_pago_id, f"Método #{pago.metodo_pago_id}"),
            pesos(pago.monto),
        ])

    tabla_pagos = Table(filas_pago, colWidths=[85 * mm, 40 * mm], hAlign="LEFT")
    tabla_pagos.setStyle(
        TableStyle([
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 8.5),
            ("TEXTCOLOR", (0, 0), (-1, 0), GRIS),
            ("ALIGN", (1, 0), (1, -1), "RIGHT"),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("LINEBELOW", (0, 0), (-1, 0), 0.6, LINEA),
        ])
    )
    historia.append(tabla_pagos)

    # --------------------------------- Pie --------------------------------
    historia.append(Spacer(1, 22))
    historia.append(
        Paragraph(
            f"Gracias por tu compra · {settings.EMPRESA_NOMBRE}<br/>"
            f"Documento generado el {datetime.now().strftime('%d/%m/%Y a las %H:%M')}",
            est["pie"],
        )
    )

    doc.build(historia)
    return buffer.getvalue()
