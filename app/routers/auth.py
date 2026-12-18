"""
Entrar, saber quién soy y cambiar mi propia contraseña.

Este es el ÚNICO router con un endpoint público: /auth/login tiene que serlo
por definición, porque es donde se consigue el token. Los otros dos exigen
sesión, cada uno por su cuenta.
"""

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app import crud, limite_login, models, schemas, seguridad
from app.database import get_db

router = APIRouter(prefix="/auth", tags=["Autenticación"])


@router.post("/login", response_model=schemas.Token)
def login(
    request: Request,
    formulario: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    """
    Inicia sesión y devuelve el token.

    Los datos se mandan como FORMULARIO (no como JSON) y los campos se llaman
    'username' y 'password': así lo fija el estándar OAuth2, y es lo que hace
    que el botón "Authorize" de /docs funcione sin configurar nada. Aquí
    'username' es en realidad el correo.

    Tras varios intentos fallidos seguidos responde 429 durante un rato (ver
    app/limite_login.py), acierte o no la contraseña: si no, el freno no
    serviría de nada contra quien está probando claves.
    """
    ip = request.client.host if request.client else "desconocida"
    espera = limite_login.segundos_de_espera(ip, formulario.username)
    if espera:
        minutos = -(-espera // 60)   # redondeo hacia arriba
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=(
                "Demasiados intentos fallidos. Espera "
                f"{minutos} minuto{'s' if minutos != 1 else ''} y vuelve a intentarlo."
            ),
            headers={"Retry-After": str(espera)},
        )

    usuario = crud.autenticar(db, formulario.username, formulario.password)
    if usuario is None:
        limite_login.registrar_fallo(ip, formulario.username)
        # El mismo mensaje si el correo no existe o si la clave es incorrecta:
        # decir cuál de los dos falló revelaría qué correos están registrados.
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Correo o contraseña incorrectos.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    # La contraseña era la correcta: se borra la cuenta de fallos.
    limite_login.registrar_acierto(ip, formulario.username)
    if not usuario.activo:
        # Aquí sí se es explícito: ya demostró que la contraseña es suya, y
        # necesita saber por qué no entra para poder pedir que lo reactiven.
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tu usuario está desactivado. Habla con el administrador.",
        )

    return schemas.Token(
        access_token=seguridad.crear_token(usuario),
        usuario=usuario,
    )


@router.get("/yo", response_model=schemas.Usuario)
def quien_soy(usuario: models.Usuario = Depends(seguridad.usuario_actual)):
    """
    Los datos del usuario de esta sesión.

    El dashboard lo llama al arrancar para dos cosas: comprobar que el token
    guardado sigue sirviendo, y saber qué rol tiene para pintar el menú.
    """
    return usuario


@router.post("/cambiar-password", response_model=schemas.Usuario)
def cambiar_mi_password(
    data: schemas.CambioPassword,
    usuario: models.Usuario = Depends(seguridad.usuario_actual),
    db: Session = Depends(get_db),
):
    """
    Cambia la contraseña propia.

    Hay que escribir la actual aunque ya se tenga la sesión abierta: si
    alguien se deja el mostrador desbloqueado, que no pueda quedarse con la
    cuenta cambiando la clave.
    """
    if not seguridad.verificar(data.password_actual, usuario.password_hash):
        raise HTTPException(
            status_code=400, detail="La contraseña actual no es correcta."
        )
    if data.password_nueva == data.password_actual:
        raise HTTPException(
            status_code=400, detail="La contraseña nueva debe ser distinta."
        )
    return crud.cambiar_password(db, usuario, data.password_nueva)
