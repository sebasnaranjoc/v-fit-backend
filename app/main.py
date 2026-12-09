"""
Punto de entrada de la aplicación.

Aquí creamos la app de FastAPI y "enchufamos" todos los routers.
Cuando ejecutes el servidor, FastAPI genera automáticamente:
- Documentación interactiva en  http://localhost:8000/docs   (Swagger UI)
- Documentación alternativa en  http://localhost:8000/redoc

Para arrancar el servidor:
    uvicorn app.main:app --reload
('app.main' es el archivo, ':app' es la variable de abajo, '--reload' recarga al guardar)
"""

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.routers import (
    auth,
    categorias,
    clientes,
    cuentas,
    metodos_pago,
    productos,
    proveedores,
    reportes,
    usuarios,
    ventas,
)

app = FastAPI(
    title=settings.APP_NAME,
    description="API para administrar la tienda de suplementos V-Fit.",
    version="0.1.0",
)

# --- CORS ---
# El navegador bloquea por seguridad las peticiones entre orígenes distintos
# (tu frontend en localhost:4200 llamando al backend en localhost:8000).
# Aquí le decimos a FastAPI qué orígenes SÍ tienen permiso.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,  # URLs permitidas (definidas en el .env)
    allow_credentials=True,                    # permite enviar cookies / cabeceras de auth
    allow_methods=["*"],                       # permite GET, POST, PUT, DELETE, PATCH...
    allow_headers=["*"],                       # permite cualquier cabecera (ej. Content-Type)
)

# Conectamos cada grupo de endpoints a la aplicación principal.
# Autenticación primero: es la puerta de entrada a todo lo demás.
app.include_router(auth.router)
app.include_router(usuarios.router)

app.include_router(categorias.router)
app.include_router(productos.router)
app.include_router(clientes.router)
app.include_router(metodos_pago.router)
app.include_router(proveedores.router)
app.include_router(ventas.router)
app.include_router(reportes.router)
app.include_router(cuentas.router)


# --- Red de seguridad para los errores de integridad de PostgreSQL ---
# Los endpoints ya comprueban las dependencias antes de borrar y dan mensajes
# específicos. Pero si algo se escapa (una carrera entre dos peticiones, un
# UNIQUE que no anticipamos), esto evita que el usuario vea un 500 pelado.
@app.exception_handler(IntegrityError)
def error_de_integridad(request: Request, exc: IntegrityError) -> JSONResponse:
    texto = str(getattr(exc, "orig", exc))
    if "unique" in texto.lower():
        mensaje = "Ya existe un registro con esos datos (hay un campo que debe ser único)."
    else:
        mensaje = (
            "No se puede completar la operación: el registro está relacionado "
            "con otros datos (ventas, productos…)."
        )
    return JSONResponse(status_code=409, content={"detail": mensaje})


@app.get("/", tags=["Salud"])
def raiz():
    """Endpoint simple para comprobar que el servidor está vivo."""
    return {"mensaje": "V-Fit Backend funcionando 🏋️", "docs": "/docs"}
