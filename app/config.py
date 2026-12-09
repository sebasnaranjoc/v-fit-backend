"""
Configuración central de la aplicación.

En vez de escribir la contraseña de la base de datos "a mano" dentro del código
(lo cual es inseguro), la leemos desde un archivo .env. Así los secretos viven
fuera del código y no terminan subidos a git.

pydantic-settings se encarga de leer el .env y validar los tipos automáticamente.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Cada atributo corresponde a una variable del archivo .env.
    # Si el tipo no coincide (ej. DEBUG no es booleano), Pydantic avisa con un error claro.
    DATABASE_URL: str
    APP_NAME: str = "V-Fit Backend"   # valor por defecto si no está en el .env
    DEBUG: bool = False

    # Orígenes (URLs del frontend) a los que el navegador tiene permitido llamar.
    # Se escribe en el .env como una lista separada por comas, por ejemplo:
    #   CORS_ORIGINS=http://localhost:5173,http://localhost:3000
    CORS_ORIGINS: str = "http://localhost:4200,http://127.0.0.1:4200"

    # --------------------------- Seguridad ------------------------------
    # Clave con la que se FIRMAN los tokens de sesión. No tiene valor por
    # defecto a propósito: si falta en el .env, la aplicación no arranca. Un
    # default sería peor que no tener nada, porque alguien desplegaría con él
    # y cualquiera que lo conociera podría firmarse un token de administrador.
    #
    # Para generar una nueva:  python -c "import secrets; print(secrets.token_hex(32))"
    SECRET_KEY: str
    ALGORITMO_JWT: str = "HS256"
    # 8 horas: un turno de trabajo. El token no se puede revocar por sí solo,
    # pero en cada petición se comprueba contra la base que el usuario siga
    # activo, así que desactivar a alguien surte efecto al instante.
    MINUTOS_EXPIRACION_TOKEN: int = 480

    # Zona horaria del negocio. Define qué significa "hoy" para la restricción
    # de los empleados (solo ven las ventas del día). Se fija aquí en vez de
    # confiar en el reloj del sistema: en un servidor en UTC, "hoy" cambiaría
    # a las 7 de la tarde hora colombiana.
    ZONA_HORARIA: str = "America/Bogota"

    # ------------------------- Datos del emisor -------------------------
    # Aparecen en el encabezado de la factura PDF. Cámbialos en el .env por
    # los reales de tu negocio.
    EMPRESA_NOMBRE: str = "V-Fit Suplementos"
    EMPRESA_NIT: str = ""
    EMPRESA_DIRECCION: str = ""
    EMPRESA_TELEFONO: str = ""
    EMPRESA_EMAIL: str = ""
    # Prefijo del consecutivo: con "V-FIT" la venta 29 es la factura V-FIT-000029.
    FACTURA_PREFIJO: str = "V-FIT"

    # ------------------------- Envío por correo -------------------------
    # Queda TODO listo pero apagado: mientras EMAIL_HABILITADO sea False, el
    # endpoint de envío responde 503 explicando qué falta configurar.
    # Para Gmail: SMTP_HOST=smtp.gmail.com, SMTP_PORT=587, y en SMTP_PASSWORD
    # una "contraseña de aplicación", no la de tu cuenta.
    EMAIL_HABILITADO: bool = False
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USUARIO: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_TLS: bool = True              # STARTTLS en el puerto 587
    SMTP_REMITENTE: str = ""           # "V-Fit <ventas@tudominio.com>"

    @property
    def cors_origins_list(self) -> list[str]:
        """Convierte el texto separado por comas del .env en una lista de URLs."""
        return [origen.strip() for origen in self.CORS_ORIGINS.split(",") if origen.strip()]

    # Le indicamos de qué archivo leer las variables.
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")


# Creamos UNA sola instancia que reutilizamos en todo el proyecto.
settings = Settings()
