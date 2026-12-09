"""
El núcleo de la autenticación: contraseñas, tokens y permisos.

Aquí vive todo lo que responde a "¿quién eres?" y "¿puedes hacer esto?".
Los routers no repiten esta lógica: piden una dependencia y listo.

--------------------------------------------------------------------------
Sobre el JWT y por qué se consulta la base en cada petición
--------------------------------------------------------------------------
Un JWT es un texto firmado que el servidor entrega al entrar y el navegador
devuelve en cada petición. Como está firmado, el servidor puede confiar en su
contenido sin guardar nada: eso es lo que significa "stateless".

El problema es que un JWT NO SE PUEDE REVOCAR. Si despides a un empleado, su
token sigue siendo válido hasta que expire (aquí, 8 horas).

Por eso `usuario_actual` no se conforma con la firma: busca al usuario en la
base y comprueba que siga existiendo y activo. Se pierde la pureza stateless,
pero es una consulta por clave primaria y a cambio desactivar a alguien le
cierra la sesión al instante. Para una tienda, eso vale más que la pureza.
"""

from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app import models
from app.config import settings
from app.database import get_db

# Roles disponibles. Es la ÚNICA lista: la usan los schemas, los routers y el
# CHECK de la base de datos (migración 06).
ROL_ADMIN = "admin"
ROL_EMPLEADO = "empleado"
ROLES = (ROL_ADMIN, ROL_EMPLEADO)

# Le dice a FastAPI de dónde sacar el token y, de paso, hace que /docs muestre
# el botón "Authorize" para poder probar los endpoints protegidos desde ahí.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="auth/login")

# El 401 se repite en varios sitios; se arma una vez.
# La cabecera WWW-Authenticate la exige el estándar para un 401 tipo Bearer.
CREDENCIALES_INVALIDAS = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Sesión no válida o expirada. Vuelve a iniciar sesión.",
    headers={"WWW-Authenticate": "Bearer"},
)


# ========================== CONTRASEÑAS ==========================
def hashear(password: str) -> str:
    """
    Convierte la contraseña en un hash bcrypt, que es lo único que se guarda.

    bcrypt incorpora una "sal" aleatoria en cada hash, así que dos usuarios con
    la misma contraseña producen hashes distintos, y es deliberadamente lento
    para que probar contraseñas por fuerza bruta no sea práctico.
    """
    # bcrypt trabaja con bytes y solo mira los primeros 72; si no se trunca
    # aquí, las contraseñas muy largas lanzan un error en bcrypt 5.
    datos = password.encode("utf-8")[:72]
    return bcrypt.hashpw(datos, bcrypt.gensalt()).decode("utf-8")


def verificar(password: str, hash_guardado: str) -> bool:
    """¿Esta contraseña corresponde a ese hash?"""
    try:
        return bcrypt.checkpw(
            password.encode("utf-8")[:72], hash_guardado.encode("utf-8")
        )
    except (ValueError, TypeError):
        # Hash corrupto o con un formato que bcrypt no reconoce: no es válido,
        # pero tampoco es motivo para que reviente la petición.
        return False


# Hash de una contraseña que no es de nadie. Se usa al intentar entrar con un
# correo inexistente: verificar contra él cuesta lo mismo que contra uno real,
# así que el tiempo de respuesta no delata qué correos están registrados.
HASH_SENUELO = hashear("contrasena-que-no-existe-para-nadie")


# ============================= TOKENS ============================
def crear_token(usuario: models.Usuario) -> str:
    """
    Genera el JWT de la sesión.

    Dentro va lo mínimo: el id del usuario ('sub', el estándar para "sujeto"),
    su rol y la fecha de expiración. NO va la contraseña ni nada sensible: el
    contenido de un JWT va firmado, pero cualquiera puede leerlo.

    El rol viaja en el token solo para que el frontend pinte el menú; las
    decisiones de permisos se toman con el rol que está en la BASE DE DATOS
    (ver usuario_actual), no con el que dice el token.
    """
    expira = datetime.now(timezone.utc) + timedelta(
        minutes=settings.MINUTOS_EXPIRACION_TOKEN
    )
    contenido = {
        "sub": str(usuario.id),   # el estándar JWT exige que 'sub' sea texto
        "rol": usuario.rol,
        "nombre": usuario.nombre,
        "exp": expira,
    }
    return jwt.encode(contenido, settings.SECRET_KEY, algorithm=settings.ALGORITMO_JWT)


def decodificar_token(token: str) -> dict:
    """
    Verifica la firma y la expiración, y devuelve el contenido del token.

    Lanza CREDENCIALES_INVALIDAS si el token está manipulado, caducado o
    simplemente no es un JWT.
    """
    try:
        return jwt.decode(
            token, settings.SECRET_KEY, algorithms=[settings.ALGORITMO_JWT]
        )
    except jwt.PyJWTError:
        # Cubre firma inválida, token expirado, formato corrupto...
        raise CREDENCIALES_INVALIDAS


# =========================== DEPENDENCIAS =========================
def usuario_actual(
    token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)
) -> models.Usuario:
    """
    Quién está haciendo esta petición. Es la dependencia base de toda la API.

    Tres comprobaciones, y las tres importan:
      1. El token es auténtico y no ha expirado.
      2. El usuario todavía existe (no lo borraron).
      3. El usuario sigue activo (no lo desactivaron).

    La 3 es la que hace que desactivar a alguien tenga efecto inmediato.
    """
    contenido = decodificar_token(token)

    sub = contenido.get("sub")
    if sub is None:
        raise CREDENCIALES_INVALIDAS
    try:
        usuario_id = int(sub)
    except (TypeError, ValueError):
        raise CREDENCIALES_INVALIDAS

    usuario = db.get(models.Usuario, usuario_id)
    if usuario is None:
        raise CREDENCIALES_INVALIDAS
    if not usuario.activo:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Tu usuario está desactivado. Habla con el administrador.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return usuario


def solo_admin(usuario: models.Usuario = Depends(usuario_actual)) -> models.Usuario:
    """
    Igual que usuario_actual, pero además exige rol de administrador.

    403 y no 401: el 401 significa "no sé quién eres"; aquí sí sabemos quién
    eres, simplemente no te corresponde. Volver a pedir la sesión no ayudaría.
    """
    if usuario.rol != ROL_ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Esta acción es solo para administradores.",
        )
    return usuario


def es_admin(usuario: models.Usuario) -> bool:
    """Helper para los endpoints que sirven a los dos roles con distinto alcance."""
    return usuario.rol == ROL_ADMIN
