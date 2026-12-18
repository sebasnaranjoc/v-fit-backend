"""
Freno a los intentos de adivinar contraseñas en /auth/login.

Sin esto, el login aceptaba intentos sin límite: bcrypt hace lento cada uno,
pero con paciencia una contraseña floja termina cayendo, y detrás del login
de un administrador están las cuentas del negocio.

Dos contadores de intentos FALLIDOS, los dos por ventana de tiempo:

  * Por (IP, correo): 5 fallos en 15 minutos. Frena a quien prueba claves
    contra una cuenta concreta. Va por IP y no solo por correo a propósito:
    si fuera solo por correo, cualquiera podría dejar por fuera al dueño
    fallando su clave cinco veces desde otro sitio.
  * Por IP: 30 fallos en 15 minutos. Frena a quien prueba la misma clave
    contra muchos correos distintos.

Un login correcto borra el contador de ese (IP, correo).

Límites de este diseño, para que nadie se lleve una sorpresa:

  - Vive en la memoria del proceso. Se reinicia al reiniciar el servidor y no
    se comparte entre varios procesos (uvicorn --workers N). Para la tienda,
    con un solo proceso, alcanza; si algún día hay varios, esto pasa a Redis o
    a una tabla.
  - Detrás de un proxy (nginx, un túnel), la IP que se ve es la del proxy y
    todos los usuarios comparten contador. En ese caso hay que arrancar
    uvicorn con --proxy-headers para que tome la IP real.
"""

from __future__ import annotations

import threading
import time
from collections import deque

VENTANA_SEGUNDOS = 15 * 60
MAX_POR_CUENTA = 5        # fallos por (IP, correo) dentro de la ventana
MAX_POR_IP = 30           # fallos por IP dentro de la ventana
# Tope de claves en memoria: si alguien manda millones de correos inventados
# para llenarla, se descartan las más viejas en vez de crecer sin fin.
MAX_CLAVES = 10_000

_fallos: dict[tuple[str, str], deque[float]] = {}
# Los endpoints síncronos de FastAPI corren en varios hilos a la vez.
_cerrojo = threading.Lock()


def _claves(ip: str, email: str) -> tuple[tuple[str, str], tuple[str, str]]:
    return (ip, email.strip().lower()), (ip, "")


def _vigentes(clave: tuple[str, str], ahora: float) -> deque[float]:
    """Los fallos de esa clave que siguen dentro de la ventana."""
    marcas = _fallos.get(clave)
    if marcas is None:
        return deque()
    while marcas and ahora - marcas[0] >= VENTANA_SEGUNDOS:
        marcas.popleft()
    if not marcas:
        _fallos.pop(clave, None)
    return marcas


def segundos_de_espera(ip: str, email: str) -> int:
    """Cuánto falta para poder intentar otra vez (0 = se puede ya)."""
    ahora = time.monotonic()
    cuenta, por_ip = _claves(ip, email)
    with _cerrojo:
        espera = 0.0
        for clave, maximo in ((cuenta, MAX_POR_CUENTA), (por_ip, MAX_POR_IP)):
            marcas = _vigentes(clave, ahora)
            if len(marcas) >= maximo:
                # Se libera cuando el fallo más viejo que cuenta sale de la ventana.
                espera = max(espera, VENTANA_SEGUNDOS - (ahora - marcas[-maximo]))
        return int(espera) + 1 if espera > 0 else 0


def registrar_fallo(ip: str, email: str) -> None:
    ahora = time.monotonic()
    with _cerrojo:
        if len(_fallos) >= MAX_CLAVES:
            for clave in list(_fallos):
                _vigentes(clave, ahora)
            while len(_fallos) >= MAX_CLAVES:
                _fallos.pop(next(iter(_fallos)))
        for clave in _claves(ip, email):
            _fallos.setdefault(clave, deque()).append(ahora)


def registrar_acierto(ip: str, email: str) -> None:
    """Entró bien: esa cuenta desde esa IP empieza de cero."""
    cuenta, _ = _claves(ip, email)
    with _cerrojo:
        _fallos.pop(cuenta, None)
