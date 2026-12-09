"""
Crea el primer administrador.

    python -m app.crear_admin
    python -m app.crear_admin --email dueno@vfit.co --nombre "Diego A."
    python -m app.crear_admin --email dueno@vfit.co --forzar   # recuperar el acceso

Existe por un problema del huevo y la gallina: para crear usuarios hay que ser
administrador, y al principio no hay ninguno.

¿Por qué un script y no un endpoint de "primer arranque"? Porque un endpoint
público que reparte permisos de administrador es una puerta trasera esperando
a que alguien despliegue con la tabla vacía. Un script que hay que ejecutar a
mano en el servidor no tiene ese problema.

Su segundo uso es el rescate: si se pierde la contraseña del dueño, con
--forzar se le pone una nueva sin tener que tocar SQL.

Ejecútalo DESDE la carpeta v-fit-backend: la configuración se lee del .env
del directorio actual.
"""

from __future__ import annotations

import argparse
import getpass
import sys

from sqlalchemy.exc import ProgrammingError

from app import crud, models, seguridad
from app.database import SessionLocal

MIN_CARACTERES = 8


def _pedir(texto: str, valor: str | None) -> str:
    """Usa el valor del argumento si vino; si no, lo pregunta."""
    while True:
        if valor and valor.strip():
            return valor.strip()
        valor = input(f"{texto}: ")


def _pedir_password() -> str:
    """
    Pide la contraseña dos veces, sin mostrarla en pantalla.

    Nunca se acepta por argumento (--password): quedaría en el historial del
    shell y en la lista de procesos, visible para cualquiera en la máquina.
    """
    while True:
        clave = getpass.getpass("Contraseña (no se muestra): ")
        if len(clave) < MIN_CARACTERES:
            print(f"  Debe tener al menos {MIN_CARACTERES} caracteres.")
            continue
        if clave != getpass.getpass("Repite la contraseña: "):
            print("  No coinciden, inténtalo otra vez.")
            continue
        return clave


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Crea (o recupera) un usuario administrador de V-Fit."
    )
    parser.add_argument("--email", help="Correo con el que entrará")
    parser.add_argument("--nombre", help="Nombre de la persona")
    parser.add_argument(
        "--forzar",
        action="store_true",
        help="Si el usuario ya existe: lo convierte en admin, lo reactiva y "
        "le pone una contraseña nueva.",
    )
    args = parser.parse_args()

    db = SessionLocal()
    try:
        # ¿Está la tabla? Si no, el mensaje dice exactamente qué ejecutar.
        try:
            existentes = crud.contar_admins_activos(db)
        except ProgrammingError:
            db.rollback()
            print(
                "\nLa tabla 'usuario' no existe todavía. Ejecuta primero:\n"
                '  psql -U postgres -d "v-fit" -f '
                '"../Base de datos/migracion 06 - usuarios.sql"\n',
                file=sys.stderr,
            )
            return 1

        print(f"\nAdministradores activos ahora mismo: {existentes}\n")

        email = _pedir("Correo", args.email).lower()
        usuario = crud.get_usuario_por_email(db, email)

        # ---------- El usuario ya existe ----------
        if usuario is not None:
            if not args.forzar:
                if usuario.rol == seguridad.ROL_ADMIN and usuario.activo:
                    # Idempotente a propósito: repetir el script no es un error,
                    # así se puede dejar en un guion de despliegue.
                    print(
                        f"'{email}' ya existe y ya es administrador activo. "
                        "No hay nada que hacer."
                    )
                    return 0
                print(
                    f"'{email}' ya existe (rol {usuario.rol}, "
                    f"{'activo' if usuario.activo else 'desactivado'}).\n"
                    "Si quieres convertirlo en administrador y ponerle una "
                    "contraseña nueva, repite con --forzar.",
                    file=sys.stderr,
                )
                return 1

            print(f"Recuperando el acceso de '{email}'…")
            clave = _pedir_password()
            usuario.rol = seguridad.ROL_ADMIN
            usuario.activo = True
            usuario.password_hash = seguridad.hashear(clave)
            db.commit()
            print(f"\nListo. '{email}' es administrador activo con clave nueva.")
            return 0

        # ---------- Usuario nuevo ----------
        nombre = _pedir("Nombre", args.nombre)
        clave = _pedir_password()

        usuario = models.Usuario(
            nombre=nombre,
            email=email,
            password_hash=seguridad.hashear(clave),
            rol=seguridad.ROL_ADMIN,
            activo=True,
        )
        db.add(usuario)
        db.commit()
        db.refresh(usuario)

        print(f"\nAdministrador creado: {usuario.nombre} <{usuario.email}>")
        print(f"Administradores activos: {crud.contar_admins_activos(db)}")
        print("\nYa puedes entrar en el dashboard con ese correo y contraseña.")
        return 0

    except KeyboardInterrupt:
        print("\nCancelado.", file=sys.stderr)
        return 1
    except Exception as error:  # noqa: BLE001 - es un script de consola
        db.rollback()
        print(f"\nNo se pudo completar: {error}", file=sys.stderr)
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
