"""
Rangos de fechas, en un solo sitio.

Todas las consultas por fecha usan el rango [día 00:00, día siguiente 00:00)
en lugar de DATE(fecha) = día. La diferencia importa: comparar la columna tal
cual deja que PostgreSQL use el índice ix_venta_fecha; envolverla en DATE() lo
obliga a recorrer la tabla entera.

--------------------------------------------------------------------------
Sobre la zona horaria — léelo antes de mover esto a un servidor
--------------------------------------------------------------------------
'venta.fecha' es TIMESTAMP SIN zona y lo escribe el NOW() de PostgreSQL: el
valor guardado es la hora local del servidor de base de datos. El "hoy" de
aquí sale del reloj del proceso Python. Si los dos no coinciden, el empleado
registra una venta y acto seguido deja de verla.

Por eso `hoy()` usa ZONA_HORARIA del .env y no `date.today()` a secas: así el
"hoy" del negocio es siempre el de Colombia, corra la aplicación donde corra.

El otro lado, el NOW() de PostgreSQL, se fija en app/database.py: cada
conexión de la aplicación abre con `timezone = ZONA_HORARIA`, así que lo que
se guarda es la hora de Colombia aunque el servidor de base de datos esté en
UTC. Los dos relojes salen de la misma variable del .env. Para comprobarlo
desde la aplicación (no desde psql, que abre con la zona del servidor):

    SELECT now(), current_setting('TimeZone');

Ojo con lo que eso NO cubre: una fila insertada a mano desde psql o pgAdmin
sí queda con la hora de la zona de esa sesión.

Lo correcto de verdad sería TIMESTAMPTZ en venta.fecha, pero esa migración
toca reportes, importador, factura y frontend. Queda anotado como deuda.
"""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.config import settings


def hoy() -> date:
    """
    El día de hoy según la zona horaria del negocio.

    Si la zona no está disponible se usa el reloj del sistema en vez de fallar.
    Pasa en Windows sin el paquete 'tzdata': a diferencia de Linux, no trae la
    base de datos horaria IANA. Está en requirements.txt, pero si alguien monta
    el proyecto sin instalarlo, es preferible que el "hoy" sea el de la máquina
    (que normalmente es el correcto) a que se caigan todas las peticiones de
    los empleados con un error 500.
    """
    try:
        return datetime.now(ZoneInfo(settings.ZONA_HORARIA)).date()
    except ZoneInfoNotFoundError:
        return date.today()


def rango_dia(dia: date) -> tuple[datetime, datetime]:
    """(inicio incluido, fin excluido) del día indicado, sin zona."""
    inicio = datetime.combine(dia, time.min)
    return inicio, inicio + timedelta(days=1)


def es_de_hoy(momento: datetime) -> bool:
    """¿Ese instante cae dentro del día de hoy?"""
    inicio, fin = rango_dia(hoy())
    return inicio <= momento < fin
