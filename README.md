# MiFinca
MiFinca es un sistema para administrar fincas, cosechas y tareas operativas. Incluye:

- Administracion de fincas (nombre, ubicacion, tamano, altura, cant matas, descripcion, pendientes, tags clave=valor)
- Geolocalizacion real con latitud/longitud y selector en mapa para altura y clima actual (Open-Meteo)
- Tablero de tareas estilo Jira con columnas movibles
- Vista semanal de tareas y vista de mi cosecha por usuario
- Roles con permisos por vista: admin, peon-admin, cosechador, peon

## Requisitos
- Python 3.11+ recomendado
- Django 4.2

## Instalacion rapida
```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
set -a
source .env
set +a
python manage.py migrate
python manage.py seed_data
python manage.py runserver
```

Para correr la app fuera del contenedor, deja `SQLITE_PATH=./db.sqlite3` en `.env`.

Luego abre `http://127.0.0.1:8000/`.

## Docker local (DB persistente)
La app usa SQLite y ahora toma la ruta desde `SQLITE_PATH`. En `podman-compose.yml`
se sobreescribe a `/data/db.sqlite3` para el contenedor, mientras que el ejemplo de
`.env` queda listo para ejecutar comandos locales sobre `./db.sqlite3`.

Con Docker Compose:
```bash
docker compose up --build
```

Esto levanta la app en `http://127.0.0.1:8000/`, corre migraciones al iniciar y guarda la base en un volumen persistente (`mifinca_db`).

Para desplegar la version local publicada en `https://mifinca.milocalhost.work/`:
```bash
./deploy.sh
```

En esa URL publica, la subida web de videos grandes puede quedar limitada por la capa CDN/proxy. La app expone ese tope con `AERIAL_UPLOAD_MAX_BYTES` y por defecto usa `100 MB`, aunque el procesamiento interno del mosaico siga aceptando hasta `250 MB`.

Si el archivo excede el tope web, el frontend intenta comprimirlo localmente en el navegador antes de subirlo. Luego el backend vuelve a normalizar el video con ffmpeg antes de extraer frames para el mosaico. Puedes ajustar ese comportamiento con:

- `AERIAL_CLIENT_COMPRESS_ENABLED`
- `AERIAL_CLIENT_COMPRESS_TARGET_BYTES`
- `AERIAL_CLIENT_COMPRESS_MAX_WIDTH`
- `AERIAL_CLIENT_COMPRESS_CRF`
- `AERIAL_SERVER_COMPRESS_MAX_WIDTH`
- `AERIAL_SERVER_COMPRESS_CRF`
- `AERIAL_STITCH_TIMEOUT_SECONDS`

Si quieres cargar datos demo:
```bash
docker compose exec web python manage.py seed_data
```

## Usuarios demo
- demo_user/demo_password (rol admin)
- minor/minor (rol admin)
- esteban/esteban (rol peon-admin)
- oneida/oneida (rol cosechador)
- juan/juan (rol peon)

## SSO con Authentik
- `/accounts/login/` muestra el acceso local de emergencia y el boton de SSO en la misma pantalla.
- Si necesitas saltar directo a OIDC, usa `/accounts/login/?sso=1`.
- Para sincronizar permisos completos, expone claims `groups` y `organizations`.

## Secciones principales
- Administracion de fincas
- Administrar cosecha (tablero + semana)
- Mi cosecha (semana por usuario)
