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
python manage.py migrate
python manage.py seed_data
python manage.py runserver
```

Luego abre `http://127.0.0.1:8000/`.

## Usuarios demo
- admin/admin (rol admin)
- minor/minor (rol admin)
- esteban/esteban (rol peon-admin)
- oneida/oneida (rol cosechador)
- juan/juan (rol peon)

## Secciones principales
- Administracion de fincas
- Administrar cosecha (tablero + semana)
- Mi cosecha (semana por usuario)
