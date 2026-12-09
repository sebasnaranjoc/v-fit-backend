"""
Envío de la factura por correo.

Está COMPLETO pero APAGADO: mientras `EMAIL_HABILITADO` sea False en el .env,
`enviar_factura` lanza EmailNoConfigurado y el endpoint responde 503 diciendo
exactamente qué falta. Nada de esto se activa por accidente.

Para encenderlo, en el .env:

    EMAIL_HABILITADO=True
    SMTP_HOST=smtp.gmail.com
    SMTP_PORT=587
    SMTP_USUARIO=tucorreo@gmail.com
    SMTP_PASSWORD=xxxx xxxx xxxx xxxx     <- contraseña de APLICACIÓN
    SMTP_TLS=True
    SMTP_REMITENTE=V-Fit <tucorreo@gmail.com>

Con Gmail hace falta tener la verificación en dos pasos activada y generar una
"contraseña de aplicación" en la cuenta de Google: la contraseña normal no
funciona para SMTP.

Usa smtplib y email.message, que vienen con Python. No hay que instalar nada.

Nota para cuando esto crezca: enviar el correo dentro de la petición HTTP la
deja esperando al servidor SMTP (a veces varios segundos). Si te molesta, el
siguiente paso es moverlo a BackgroundTasks de FastAPI, que ya está preparado
en el endpoint. Y si necesitas reintentos y registro de envíos, ahí ya toca
una cola de verdad (Celery, RQ, o una tabla de pendientes).
"""

from __future__ import annotations

import smtplib
from email.message import EmailMessage

from app.config import settings


class EmailNoConfigurado(RuntimeError):
    """El envío está apagado o le faltan datos en el .env."""


class EmailFallo(RuntimeError):
    """El servidor SMTP rechazó el mensaje o no se pudo contactar."""


def esta_configurado() -> tuple[bool, str]:
    """
    ¿Se puede enviar correo ahora mismo?

    Devuelve (listo, motivo). El motivo se le muestra al usuario, así que dice
    qué variable falta en vez de un "error de configuración" genérico.
    """
    if not settings.EMAIL_HABILITADO:
        return False, (
            "El envío de correo está desactivado. Pon EMAIL_HABILITADO=True "
            "en el archivo .env del backend y reinicia el servidor."
        )

    faltantes = [
        nombre
        for nombre, valor in (
            ("SMTP_HOST", settings.SMTP_HOST),
            ("SMTP_USUARIO", settings.SMTP_USUARIO),
            ("SMTP_PASSWORD", settings.SMTP_PASSWORD),
        )
        if not valor
    ]
    if faltantes:
        return False, (
            "Falta configurar el correo en el .env: "
            f"{', '.join(faltantes)}."
        )
    return True, ""


def _remitente() -> str:
    """El remitente configurado, o el usuario SMTP si no se especificó."""
    return settings.SMTP_REMITENTE or settings.SMTP_USUARIO


def construir_mensaje(
    destinatario: str,
    nombre_cliente: str,
    numero_factura: str,
    pdf: bytes,
    nombre_archivo: str,
) -> EmailMessage:
    """
    Arma el correo con el PDF adjunto.

    Se separa del envío para poder probarlo sin tocar la red: en un test basta
    con llamar a esta función y revisar el mensaje resultante.
    """
    mensaje = EmailMessage()
    mensaje["Subject"] = f"Factura {numero_factura} · {settings.EMPRESA_NOMBRE}"
    mensaje["From"] = _remitente()
    mensaje["To"] = destinatario

    mensaje.set_content(
        f"Hola {nombre_cliente},\n\n"
        f"Adjuntamos la factura {numero_factura} de tu compra.\n\n"
        "¡Gracias por preferirnos!\n\n"
        f"{settings.EMPRESA_NOMBRE}\n"
        f"{settings.EMPRESA_TELEFONO}".rstrip()
    )

    # Versión HTML: los clientes de correo modernos muestran ésta.
    mensaje.add_alternative(
        f"""\
<html>
  <body style="font-family: Arial, Helvetica, sans-serif; color: #101828;">
    <p>Hola <strong>{nombre_cliente}</strong>,</p>
    <p>Adjuntamos la factura <strong>{numero_factura}</strong> de tu compra.</p>
    <p>¡Gracias por preferirnos!</p>
    <p style="color: #667085; font-size: 13px;">
      {settings.EMPRESA_NOMBRE}<br/>
      {settings.EMPRESA_TELEFONO}
    </p>
  </body>
</html>""",
        subtype="html",
    )

    mensaje.add_attachment(
        pdf, maintype="application", subtype="pdf", filename=nombre_archivo
    )
    return mensaje


def enviar_factura(
    destinatario: str,
    nombre_cliente: str,
    numero_factura: str,
    pdf: bytes,
    nombre_archivo: str,
) -> None:
    """
    Envía la factura por correo.

    Lanza EmailNoConfigurado si falta configuración (culpa del servidor, no del
    usuario) y EmailFallo si el SMTP rechaza el mensaje.
    """
    listo, motivo = esta_configurado()
    if not listo:
        raise EmailNoConfigurado(motivo)

    mensaje = construir_mensaje(
        destinatario, nombre_cliente, numero_factura, pdf, nombre_archivo
    )

    try:
        if settings.SMTP_TLS:
            # Puerto 587: conexión normal que se cifra con STARTTLS.
            with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=20) as smtp:
                smtp.starttls()
                smtp.login(settings.SMTP_USUARIO, settings.SMTP_PASSWORD)
                smtp.send_message(mensaje)
        else:
            # Puerto 465: cifrado desde el primer byte.
            with smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT, timeout=20) as smtp:
                smtp.login(settings.SMTP_USUARIO, settings.SMTP_PASSWORD)
                smtp.send_message(mensaje)
    except smtplib.SMTPAuthenticationError:
        raise EmailFallo(
            "El servidor de correo rechazó el usuario o la contraseña. "
            "Con Gmail hay que usar una contraseña de aplicación."
        )
    except smtplib.SMTPException as exc:
        raise EmailFallo(f"El servidor de correo rechazó el mensaje: {exc}")
    except OSError as exc:
        # Host inalcanzable, DNS, timeout, puerto cerrado...
        raise EmailFallo(f"No se pudo conectar con {settings.SMTP_HOST}: {exc}")
