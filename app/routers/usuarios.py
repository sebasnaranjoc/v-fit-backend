"""
Gestión de usuarios. Todo esto es solo para administradores.

No hay ni un endpoint que un empleado pueda tocar, así que en vez de repetir
la dependencia siete veces se protege el router entero de una vez.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app import crud, models, schemas, seguridad
from app.database import get_db

router = APIRouter(
    prefix="/usuarios",
    tags=["Usuarios"],
    dependencies=[Depends(seguridad.solo_admin)],
)


def _validar_cambio(
    db: Session,
    admin: models.Usuario,
    objetivo: models.Usuario,
    rol_nuevo: str | None,
    activo_nuevo: bool | None,
) -> None:
    """
    Dos reglas que evitan quedarse sin acceso a la aplicación.

    Hacen falta las dos, y no son la misma:

    1. Nadie se desactiva ni se degrada a sí mismo. Con dos administradores,
       la regla 2 dejaría que uno se autodesactivara y se quedara fuera con la
       sesión abierta en la mano.
    2. Siempre queda al menos un administrador activo. Si no, nadie podría
       volver a entrar a gestionar usuarios y habría que rescatar la cuenta
       desde la consola con 'python -m app.crear_admin --forzar'.
    """
    # --- Regla 1: no pegarse un tiro en el pie ---
    if objetivo.id == admin.id:
        if activo_nuevo is False:
            raise HTTPException(
                status_code=400, detail="No puedes desactivar tu propio usuario."
            )
        if rol_nuevo is not None and rol_nuevo != seguridad.ROL_ADMIN:
            raise HTTPException(
                status_code=400,
                detail="No puedes quitarte a ti mismo el rol de administrador.",
            )

    # --- Regla 2: que no se acabe el último administrador ---
    era_admin_activo = objetivo.rol == seguridad.ROL_ADMIN and objetivo.activo
    sigue_admin_activo = (rol_nuevo or objetivo.rol) == seguridad.ROL_ADMIN and (
        objetivo.activo if activo_nuevo is None else activo_nuevo
    )
    if era_admin_activo and not sigue_admin_activo:
        # Contamos los OTROS: si no queda ninguno, este es el último.
        if crud.contar_admins_activos(db, excluyendo_id=objetivo.id) == 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "Debe quedar al menos un administrador activo. "
                    "Nombra a otro antes de hacer este cambio."
                ),
            )


@router.get("", response_model=list[schemas.Usuario])
def listar_usuarios(db: Session = Depends(get_db)):
    return crud.get_usuarios(db)


@router.get("/{usuario_id}", response_model=schemas.Usuario)
def obtener_usuario(usuario_id: int, db: Session = Depends(get_db)):
    usuario = crud.get_usuario(db, usuario_id)
    if usuario is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    return usuario


@router.post("", response_model=schemas.Usuario, status_code=status.HTTP_201_CREATED)
def crear_usuario(data: schemas.UsuarioCreate, db: Session = Depends(get_db)):
    # El email es UNIQUE; comprobamos antes para dar un mensaje concreto en vez
    # del genérico del manejador de IntegrityError de main.py.
    if crud.get_usuario_por_email(db, str(data.email)) is not None:
        raise HTTPException(
            status_code=400, detail=f"Ya existe un usuario con el correo {data.email}"
        )
    return crud.create_usuario(db, data)


@router.put("/{usuario_id}", response_model=schemas.Usuario)
def actualizar_usuario(
    usuario_id: int,
    data: schemas.UsuarioUpdate,
    db: Session = Depends(get_db),
    admin: models.Usuario = Depends(seguridad.solo_admin),
):
    """
    Edita nombre, correo, rol o estado de otro usuario.

    La contraseña NO se cambia aquí: tiene su propio endpoint, para que no se
    cuele en un PUT genérico por descuido.
    """
    usuario = crud.get_usuario(db, usuario_id)
    if usuario is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")

    if data.email is not None:
        otro = crud.get_usuario_por_email(db, str(data.email))
        if otro is not None and otro.id != usuario.id:
            raise HTTPException(
                status_code=400, detail="Ya existe otro usuario con ese correo"
            )

    _validar_cambio(db, admin, usuario, data.rol, data.activo)
    return crud.update_usuario(db, usuario, data)


@router.patch("/{usuario_id}/password", response_model=schemas.Usuario)
def resetear_password(
    usuario_id: int,
    data: schemas.UsuarioPassword,
    db: Session = Depends(get_db),
):
    """
    El administrador le pone una contraseña nueva a alguien que la olvidó.

    A diferencia de /auth/cambiar-password, aquí no se pide la anterior: el
    sentido de esto es justo que nadie la recuerda.
    """
    usuario = crud.get_usuario(db, usuario_id)
    if usuario is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    return crud.cambiar_password(db, usuario, data.password)


@router.delete("/{usuario_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_usuario(
    usuario_id: int,
    db: Session = Depends(get_db),
    admin: models.Usuario = Depends(seguridad.solo_admin),
):
    """
    Borra un usuario.

    Normalmente es mejor DESACTIVARLO (PUT con activo=false): queda el registro
    de quién trabajó aquí y se puede reactivar si vuelve. Borrar está para
    quitar una cuenta creada por error.
    """
    usuario = crud.get_usuario(db, usuario_id)
    if usuario is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    if usuario.id == admin.id:
        raise HTTPException(
            status_code=400, detail="No puedes eliminar tu propio usuario."
        )
    # Borrar equivale a desactivar para la regla del último administrador.
    _validar_cambio(db, admin, usuario, rol_nuevo=None, activo_nuevo=False)
    crud.delete_usuario(db, usuario)
