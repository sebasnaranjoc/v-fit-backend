"""
Conexión a la base de datos usando SQLAlchemy (un ORM).

¿Qué es un ORM? "Object-Relational Mapper". Es una herramienta que te deja
trabajar con la base de datos usando CLASES y OBJETOS de Python, en lugar de
escribir SQL a mano todo el tiempo. Por ejemplo:

    producto = Producto(nombre="Proteína", precio_compra=90000, precio_venta=120000)
    db.add(producto)   # SQLAlchemy genera el INSERT por ti

Aquí definimos 3 piezas clave: el "engine", la "SessionLocal" y la "Base".
"""

from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from app.config import settings

# 1) EL ENGINE: es la conexión física con PostgreSQL.
#    Usa la DATABASE_URL del .env para saber a dónde conectarse.
#
#    'options' fija la zona horaria de CADA conexión a la del negocio. Importa
#    porque las fechas (venta.fecha, cierre.cerrado_en...) son TIMESTAMP sin
#    zona y las escribe el NOW() de PostgreSQL: lo que queda guardado es la
#    hora de la zona de la sesión. Sin esto, en un servidor en UTC una venta
#    de las 8 de la noche en Colombia quedaba con fecha del día siguiente, y
#    la del domingo por la noche caía en la semana (y a veces el mes) que no era.
engine = create_engine(
    settings.DATABASE_URL,
    echo=settings.DEBUG,
    connect_args={"options": f"-c timezone={settings.ZONA_HORARIA}"},
)
#    echo=True hace que SQLAlchemy imprima en consola el SQL que ejecuta
#    (muy útil para aprender y ver qué está pasando por debajo).

# 2) LA SESSION: representa una "conversación" con la base de datos.
#    Por cada petición HTTP abrimos una sesión, hacemos las operaciones y la cerramos.
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# 3) LA BASE: clase madre de la que heredarán todos nuestros modelos (tablas).
Base = declarative_base()


def get_db():
    """
    Dependencia de FastAPI: entrega una sesión de base de datos a cada endpoint
    y se asegura de cerrarla al terminar (aunque ocurra un error).

    El 'yield' entrega la sesión; el código después del 'finally' se ejecuta
    cuando la petición termina.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
