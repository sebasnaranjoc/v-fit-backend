# V-Fit Backend

API para administrar la tienda de suplementos **V-Fit**, construida con **FastAPI** y **PostgreSQL**.

---

## ¿Por qué la base de datos está en PostgreSQL?

Tú ya modelaste el negocio con tablas relacionadas: `categoria`, `producto`,
`cliente`, `venta` y `detalle_venta`, conectadas mediante llaves foráneas
(`FOREIGN KEY`). Ese diseño es exactamente para lo que sirve una **base de datos
relacional**, y PostgreSQL es de las mejores. Las razones concretas:

1. **Tus datos tienen relaciones claras.** Una venta puede tener un cliente; un
   detalle pertenece a una venta y a un producto. PostgreSQL entiende esas
   relaciones y las hace cumplir: no te dejará crear una venta de un cliente que
   no existe. Eso es la **integridad referencial**, y te ahorra bugs y datos basura.

2. **Transacciones (ACID).** Cuando registras una venta pasan varias cosas a la
   vez: se guarda la venta, se guardan sus detalles y se descuenta el stock. Con
   una transacción, **o se guarda todo, o no se guarda nada**. Nunca quedas con
   una venta a medio crear. Para una tienda que maneja dinero e inventario, esto
   no es opcional.

3. **Consultas potentes con SQL.** El dashboard y los reportes necesitan cosas
   como "ventas por día", "productos más vendidos" o "ingresos por método de
   pago". Eso lo resuelve PostgreSQL con `JOIN`, `GROUP BY` y funciones de
   agregación (ver `routers/reportes.py`), en vez de mandar todas las ventas al
   navegador para que las sume en JavaScript.

4. **Tipos y reglas estrictas.** `NUMERIC(10,2)` guarda el dinero sin errores de
   redondeo (a diferencia de los decimales flotantes), `UNIQUE` impide dos
   clientes con el mismo email, y `NOT NULL` obliga a que los campos importantes
   siempre tengan valor.

5. **Es gratis, open source, muy estable y estándar en la industria.** Lo que
   aprendas aquí te sirve en casi cualquier trabajo de backend.

> ¿Cuándo NO usarías una relacional? Si tus datos no tuvieran estructura fija o
> relaciones (por ejemplo, documentos sueltos muy variables), una base NoSQL como
> MongoDB encajaría mejor. Pero tu caso —tienda con inventario y ventas— es el
> ejemplo de manual de cuándo usar PostgreSQL.

---

## Cómo encaja FastAPI con PostgreSQL

```
Cliente (navegador / dashboard)
        │  HTTP + JSON
        ▼
FastAPI  ── valida los datos con Pydantic (schemas.py)
        │
        ▼
SQLAlchemy (ORM)  ── traduce clases de Python a SQL
        │
        ▼
PostgreSQL  ── guarda y consulta los datos
```

- **FastAPI**: recibe las peticiones HTTP y devuelve JSON. Genera documentación sola.
- **Pydantic** (`schemas.py`): valida que los datos que entran/salen sean correctos.
- **SQLAlchemy** (`models.py`): el ORM que te deja usar objetos de Python en vez de SQL a mano.
- **PostgreSQL**: donde viven realmente los datos.

---

## Estructura del proyecto

```
v-fit-backend/
├── app/
│   ├── main.py          # Crea la app y conecta los routers (punto de entrada)
│   ├── config.py        # Lee la configuración desde el archivo .env
│   ├── database.py      # Conexión a PostgreSQL (engine, sesión, get_db)
│   ├── models.py        # Tablas como clases de Python (SQLAlchemy)
│   ├── schemas.py       # Validación de entrada/salida (Pydantic)
│   ├── crud.py          # Funciones que hablan con la base de datos
│   ├── importer.py      # Carga masiva de ventas desde el Excel de registro
│   ├── seguridad.py     # Contraseñas, tokens JWT y dependencias de permisos
│   ├── fechas.py        # Rangos de fecha (el "hoy" de los empleados)
│   ├── cuentas.py       # Cierre diario, semanal y mensual (gastos, ahorro, lo que queda)
│   ├── limite_login.py  # Freno a los intentos de adivinar contraseñas
│   ├── datos_prueba.py  # Datos de PRUEBA para desarrollo (python -m app.datos_prueba)
│   ├── crear_admin.py   # Crea el primer administrador (python -m app.crear_admin)
│   ├── factura.py       # Genera el PDF de la factura (reportlab)
│   ├── mailer.py        # Envío por correo (listo, apagado hasta configurar SMTP)
│   └── routers/         # Los endpoints, agrupados por tema
│       ├── categorias.py
│       ├── productos.py
│       ├── clientes.py
│       ├── metodos_pago.py
│       ├── proveedores.py
│       ├── ventas.py
│       ├── reportes.py  # Agregados con GROUP BY (dashboard y reportes)
│       └── cuentas.py   # Cierres y su catálogo de conceptos (solo admin)
├── requirements.txt     # Dependencias del proyecto
├── .env.example         # Plantilla de configuración (cópiala como .env)
└── README.md
```

**La idea clave:** cada archivo tiene UNA responsabilidad. Los routers no tocan la
base de datos directamente, sino que llaman a `crud.py`. Eso mantiene el código
ordenado y fácil de cambiar.

---

## Puesta en marcha (paso a paso)

### 1. Crear y activar un entorno virtual
Un "entorno virtual" es una carpeta aislada con las librerías de ESTE proyecto,
para no ensuciar tu Python global.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1     # En Windows (PowerShell)
```

### 2. Instalar las dependencias
```powershell
pip install -r requirements.txt
```

### 3. Configurar la conexión a la base de datos
Copia la plantilla y edita tus datos reales (usuario, contraseña, nombre de la BD):
```powershell
Copy-Item .env.example .env
```
Dentro de `.env`, ajusta `DATABASE_URL`. Ejemplo:
```
DATABASE_URL=postgresql://postgres:TU_CLAVE@localhost:5432/vfit
```

### 4. Arrancar el servidor
```powershell
uvicorn app.main:app --reload
```

### 5. Abrir la documentación interactiva
Ve a **http://localhost:8000/docs** — ahí puedes probar todos los endpoints
directamente desde el navegador, sin instalar nada más.

---

## Endpoints disponibles

| Recurso          | Métodos                                                        |
|------------------|----------------------------------------------------------------|
| Categorías       | `GET` `POST` `PUT` `DELETE`                                     |
| Productos        | `GET` `POST` `PUT` `DELETE`  (con paginación)                   |
| Clientes         | `GET` `POST` `PUT` `DELETE`  (email único)                      |
| Métodos de pago  | `GET` `POST` `PUT` `DELETE`                                     |
| Proveedores      | `GET` `POST` `PUT` `DELETE`  (directorio, sin relaciones)       |
| Ventas           | `GET` `POST` + `PATCH /{id}/estado` + `POST /importar` (Excel)  |
| Facturas         | `GET /ventas/{id}/factura` (PDF) · `POST /ventas/{id}/factura/enviar` |
| Reportes         | `GET /reportes/dashboard` · `GET /reportes/resumen`             |
| Cuentas          | `GET` `PUT /cuentas/{diario\|semanal\|mensual}?fecha=` + `POST .../cerrar` · `.../reabrir` · `GET .../historial` · CRUD `/cuentas/conceptos` (solo admin) |
| Sesión           | `POST /auth/login` · `GET /auth/yo` · `POST /auth/cambiar-password` |
| Usuarios         | `GET` `POST` `PUT` `DELETE` + `PATCH /{id}/password`  (solo admin) |

Al registrar una venta, el backend **calcula el total automáticamente**, toma el
precio actual de cada producto y **descuenta el stock**, todo dentro de una
transacción.

### Proveedores

Un **directorio de contacto**, y solo eso: la tabla `proveedor` no tiene
llaves foráneas ni las recibe. No está enlazada con `producto` ni con nada
más. Sirve para tener a mano el teléfono, el correo y las condiciones de cada
proveedor ("entrega los martes", "descuento desde 10 unidades").

Solo el **nombre** es obligatorio (y es único, para no duplicar entradas); el
resto se llena con lo que se tenga, porque de un proveedor a veces solo sabes
el WhatsApp y de otro tienes hasta el NIT.

Como nada apunta a esta tabla, borrar un proveedor no puede romper ningún
histórico: el `DELETE` no lleva las comprobaciones de dependencias que sí
tienen productos o clientes. Aun así hay un campo `activo` para **archivar**
sin perder el contacto.

> Si algún día quieres saber a qué proveedor le compraste cada producto, ese
> será el momento de agregar la relación (un `proveedor_id` en `producto`, o
> mejor una tabla de compras a proveedor). Hoy no se asume nada.

### Formas de pago

Una venta puede pagarse con **varias formas de pago**: por ejemplo $60.000 en
efectivo y $40.000 por Nequi. Por eso los pagos viven en su propia tabla
(`pago_venta`), igual que los productos viven en `detalle_venta`:

```
venta (1) ──< pago_venta >── (1) metodo_pago
```

Reglas que se hacen cumplir al crear la venta:

- Los montos deben sumar **exactamente** el total calculado a partir de los
  productos. Si falta o sobra un peso, la API responde 400 diciendo cuánto.
- Un mismo método no se repite en una venta: en vez de "$60.000 efectivo +
  $40.000 efectivo" se registra "$100.000 efectivo".
- El método tiene que existir y estar activo.

En los reportes, `por método de pago` reparte el importe real entre los métodos
y **la ganancia en la misma proporción**: si una venta dejó $10.000 de ganancia
y se pagó 60/40, se atribuyen $6.000 y $4.000. Filtrar por un método selecciona
las ventas que lo **incluyen**, y los KPIs describen esas ventas completas.

### Login y roles

La API ya no está abierta: todo exige sesión salvo `POST /auth/login` y el
healthcheck. Hay dos roles:

| | ADMIN | EMPLEADO |
|---|---|---|
| Ventas | Todo el histórico | Crear + ver **solo las de hoy** |
| Cancelar venta / importar Excel | Sí | No |
| Productos | Todo | Crear y editar, **sin `precio_compra`** |
| Categorías / métodos de pago | Todo | Solo lectura |
| Clientes | Todo | Lectura + crear (para poder facturar a alguien nuevo) |
| Proveedores / Usuarios | Todo | Sin acceso |
| Dashboard (inicio) | Completo | Solo hoy, **sin ganancias** |
| Reportes | Completo | Sin acceso |

**Primer arranque:**

```powershell
psql -U postgres -d "v-fit" -f "../Base de datos/migracion 06 - usuarios.sql"
python -m app.crear_admin          # pide correo, nombre y contraseña
```

Si algún día pierdes la contraseña del dueño:
`python -m app.crear_admin --email tucorreo --forzar`.

**Sobre el JWT.** Un token firmado no se puede revocar: si despides a alguien,
su sesión seguiría viva hasta que expirara. Por eso `usuario_actual`
(`app/seguridad.py`) no se conforma con la firma: en **cada** petición busca al
usuario en la base y comprueba que siga existiendo y activo. Se pierde la
pureza *stateless* a cambio de que desactivar a alguien le cierre la sesión al
instante — para una tienda, eso vale más.

El rol viaja dentro del token solo para que el dashboard pinte el menú. Las
decisiones de permiso usan el rol que está en la **base de datos**; si no,
degradar a un administrador no tendría efecto hasta que caducara su token.

**Intentos de login.** Tras 5 contraseñas equivocadas seguidas para un mismo
correo desde una misma IP (o 30 desde una IP contra cualquier correo), el
login responde **429** durante 15 minutos. El contador vive en la memoria del
proceso (`app/limite_login.py`): se reinicia con el servidor y no se comparte
entre varios procesos. Detrás de un proxy hay que arrancar uvicorn con
`--proxy-headers` para que vea la IP real de cada persona.

**Zona horaria.** Cada conexión a PostgreSQL abre con `timezone =
ZONA_HORARIA` (`app/database.py`), así que las fechas que escribe `NOW()` son
las de Colombia aunque el servidor de base de datos esté en UTC.

`SECRET_KEY` no tiene valor por defecto a propósito: si falta en el `.env`, la
aplicación no arranca. Un default sería peor que nada, porque alguien
desplegaría con él y cualquiera podría firmarse un token de administrador.

### Cuentas (cierre diario, semanal y mensual)

Responde lo que las ventas solas no dicen: después de pagar arriendo, sueldos y
demás, **¿cuánto quedó?** Requiere las migraciones 07, 09 y 10:

```powershell
psql -U postgres -d "v-fit" -f "../Base de datos/migracion 07 - cuentas.sql"
psql -U postgres -d "v-fit" -f "../Base de datos/migracion 09 - cuentas auditoria.sql"
psql -U postgres -d "v-fit" -f "../Base de datos/migracion 10 - cierre diario.sql"
```

Cada cierre se lee de arriba abajo:

```
  Ventas                         (las del sistema, sin canceladas)
- Costo de la mercancía vendida
= Ganancia en ventas
- Gastos                         (arriendo, sueldo, gastos extra...)
= Utilidad
- Ahorros                        (se aparta, no es un gasto)
= Te queda libre
```

Los tres cierres son la misma hoja, y cada uno suma al de abajo:
**día → semana → mes**.

- **Día.** Sus ventas y lo que se pagó ese día (un domicilio, un gasto que no
  estaba previsto). Se puede cerrar desde ese mismo día, al terminar la
  jornada.
- **Semana = lunes a domingo = la suma de sus 7 días.** Lo que se cargó cada
  día ya cuenta en ella; encima tiene sus propias casillas para lo que se paga
  una vez a la semana.
- **El cierre diario es opcional.** Al cerrar la semana, los días que no se
  hayan cerrado se cierran solos, cada uno con la foto de sus ventas: una
  semana cerrada es exactamente la suma de sus días cerrados, y si después se
  cancela una venta se sabe de qué día era.
- **Un día no se edita ni se reabre si su semana está cerrada**: sus gastos ya
  están sumados en ella. Primero se reabre la semana (y reabrir una semana no
  reabre sus días).
- **Mes = la suma de sus semanas**: las que *terminan* (su domingo) en ese mes.
  Octubre de 2026 va del lunes 28 sep al domingo 25 oct. Así el mes siempre
  cuadra con sus semanas. Encima de eso tiene sus propias casillas para lo que
  se paga una vez al mes.
- **Los conceptos son configurables** (`concepto_gasto`): semana y mes traen
  Arriendo, Sueldo, Ahorros y Gastos extra; el día trae Domicilios, Gastos
  extra y Ahorros. Un concepto es de un solo tipo de cierre.
  Los marcados como `recurrente` se sugieren con el valor del periodo anterior.
- **Abierto → cerrado.** Abierto se edita y las ventas se calculan en vivo. Al
  cerrar se guarda una foto de las ventas: si después se cancela una venta, el
  cierre no cambia, pero la API lo avisa con `ventas_cambiaron`.
- **Para que cuadre:** un mes solo se cierra con todas sus semanas cerradas, y
  una semana no se reabre si su mes está cerrado.
- **Una consulta, pocas lecturas.** Para armar un periodo, `app/cuentas.py` lee
  de una vez las ventas por día y todos los cierres del rango (`_Libro`) y suma
  en memoria: el detalle de un mes son unas 10 consultas, no una por día.
- **Una semana se cierra desde su domingo**, no antes: a media semana le faltan
  ventas por entrar, y lo que entrara después quedaba fuera de la semana y del
  mes. A un periodo que todavía no empieza no se le cargan valores.
- **Cerrado es cerrado.** Además de la foto de las ventas, cada línea guarda si
  contaba como gasto o como ahorro al cerrar (`gasto_cierre.es_ahorro`).
  Reclasificar un concepto después no cambia la utilidad de lo ya cerrado.
- **El mes también avisa.** `ventas_cambiaron` del mes se compara contra las
  ventas reales de sus semanas, y cada semana de la tabla trae su propio aviso
  para saber cuál hay que reabrir.
- **Los totales son de lo guardado.** Los valores sugeridos del periodo
  anterior aparecen en las casillas, pero no cuentan en `totales` hasta que se
  guardan.
- **Queda rastro.** Cada guardado, cierre y reapertura se anota en
  `cierre_evento` con quién lo hizo, cuándo y cómo quedó el resultado; en una
  reapertura, lo que decía el cierre antes de reabrirlo. La aplicación solo
  agrega filas a ese registro, y borrar a un usuario no borra sus movimientos.
- **De a uno.** Guardar, cerrar y reabrir toman un candado de PostgreSQL
  (`pg_advisory_xact_lock`): dos administradores a la vez no pueden dejar un
  mes cerrado con una semana abierta.
- `?fecha=` se acepta desde el 01/01/2000 hasta un año después de hoy.

### Sobre las ventas

- **Se llaman ventas, no compras.** Hasta la migración 03 la tabla se llamaba
  `compra`, lo que confundía: una compra sería a un proveedor y *sumaría*
  inventario. Ésta lo resta.
- **El estado importa.** Una venta pasa por `pendiente`, `pagado`, `enviado`,
  `entregado` o `cancelado`. Cancelar **devuelve el stock** al inventario y
  saca la venta de todos los reportes; revivir una cancelada lo vuelve a
  descontar (y falla si ya no alcanza).
- **Nada que tenga ventas se puede borrar.** Intentar eliminar un producto,
  cliente, categoría o método de pago que ya esté referenciado devuelve un
  **409** con el motivo, en vez de un 500 de llave foránea. Para productos y
  métodos de pago, la alternativa es **desactivarlos** (`activo = false`).

### Factura en PDF

Cada venta tiene su factura, que se genera **cuando se pide**, no se guarda
como archivo: los precios y montos ya quedaron congelados en `detalle_venta` y
`pago_venta` al registrarla, así que el PDF sale idéntico siempre.

```
GET  /ventas/{id}/factura          -> el PDF (application/pdf)
POST /ventas/{id}/factura/enviar   -> lo manda al correo del cliente
```

El número sale del id de la venta con el prefijo del `.env`: la venta 29 es la
factura **V-FIT-000029**. Si algún día necesitas un consecutivo aparte
(resolución DIAN, rangos autorizados, varias sucursales), ese es el momento de
crear una tabla `factura` con su propia numeración.

La factura incluye los datos de tu negocio, el cliente (o "Consumidor final" si
la venta no tiene; ver migración 11), las líneas de producto,
el total y el desglose de **todas** las formas de pago. Una venta cancelada
sale marcada como ANULADA. Rellena los datos del emisor en el `.env`
(`EMPRESA_NOMBRE`, `EMPRESA_NIT`, `EMPRESA_DIRECCION`…); los que dejes vacíos
simplemente no se imprimen.

Desde el dashboard: al registrar una venta el aviso trae un botón **"Ver
factura"**, y en el listado y el detalle hay botones para verla o enviarla.

### Enviar la factura por correo

El código está **completo pero apagado** (`app/mailer.py`). Mientras
`EMAIL_HABILITADO` sea `False`, el endpoint responde **503** diciendo qué falta
configurar; el PDF se descarga igual.

Para encenderlo, en el `.env`:

```
EMAIL_HABILITADO=True
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USUARIO=tucorreo@gmail.com
SMTP_PASSWORD=xxxx xxxx xxxx xxxx     # contraseña de APLICACIÓN
SMTP_TLS=True
SMTP_REMITENTE=V-Fit <tucorreo@gmail.com>
```

> Con Gmail hace falta la verificación en dos pasos y una **contraseña de
> aplicación** generada en la cuenta de Google: la contraseña normal no
> funciona para SMTP.

Usa `smtplib` y `email.message`, de la librería estándar: no hay dependencias
nuevas. El correo va con cuerpo en texto y en HTML, y el PDF adjunto.

Con `?en_segundo_plano=true` la respuesta no espera al servidor de correo
(`BackgroundTasks` de FastAPI). Es más ágil, pero un fallo del SMTP solo queda
en los logs. Si más adelante necesitas reintentos y registro de envíos, ahí ya
toca una cola de verdad.

### Importar el Excel de registro

`POST /ventas/importar` acepta un `.xlsx` con las columnas **FECHA, CLIENTE,
METODO DE PAGO, ITEM, TOTAL** y, opcionalmente, **COSTO**.

Sin la columna COSTO, las ventas entran con costo 0 y los reportes las muestran
como ganancia del 100%, que no es real. Por eso la respuesta incluye
`sin_costo`: cuántas filas quedaron así. Los importes se leen respetando los
separadores (`70.000` → 70000, `$1.234,50` → 1234.50).

---

## Nota sobre las tablas

Las tablas ya existen porque las creaste con tu script SQL. Los modelos de
`app/models.py` son un espejo de esas tablas, así que **no hace falta que la app
las cree**. Más adelante, cuando quieras versionar cambios en el esquema (agregar
columnas, etc.), la herramienta recomendada es **Alembic** (migraciones).
