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
engine = create_engine(settings.DATABASE_URL, echo=settings.DEBUG)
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
