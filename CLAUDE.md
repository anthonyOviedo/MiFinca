# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

**miFinca** is a Django 4.2 farm management system (Spanish-language UI) for managing farms, crop records, tasks, harvest operations, drone aerial maps, and AI agronomy recommendations. Single app: `fincas`. No automated test suite — `fincas/tests.py` is empty.

## Development Commands

```bash
# Setup
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                 # Fill in DJANGO_SECRET_KEY/DEBUG/ALLOWED_HOSTS — required
set -a && source .env && set +a

# Database
python manage.py migrate
python manage.py seed_data           # Demo users, task statuses, sample data
python manage.py sync_coffee_docs    # Pulls agronomy documents into AgronomyDocument
python manage.py ensure_static_admin # Re-creates the break-glass STATIC_ADMIN user

# Run
python manage.py runserver

# Container (Podman)
./build.sh                           # localhost/mifinca:localatest
podman-compose up                    # Persistent SQLite at /data/db.sqlite3
./deploy.sh                          # Rebuild + recreate + health-check https://mifinca.milocalhost.work/
```

Demo credentials (only seeded when `SEED_DEMO_DATA=true`): `demo_user/demo_password` (admin), `minor/minor` (admin), `esteban/esteban` (peon-admin), `oneida/oneida` (cosechador), `juan/juan` (peon).

## Required Environment Variables

`mifinca/settings.py` **raises RuntimeError at import time** if any of these are missing or left at placeholder values — there is no insecure default. Don't try to run `manage.py` without them:

- `DJANGO_SECRET_KEY` — must not be empty or `"dev-secret-key-change-me"`
- `DJANGO_DEBUG` — must be explicitly `true` or `false`
- `DJANGO_ALLOWED_HOSTS` — comma-separated hostnames

Other notable env vars:
- `SQLITE_PATH` — overridden to `/data/db.sqlite3` inside the container
- `STATIC_ADMIN_USERNAME` / `STATIC_ADMIN_PASSWORD` — break-glass local admin for the login page
- `OIDC_RP_*` / `OIDC_OP_*` — Authentik SSO endpoints (see `.env.example`)
- `AERIAL_*` — upload caps, compression knobs, stitching timeout (see Aerial Map Pipeline below)
- `AGRONOMY_AGENT_URL` / `AGRONOMY_AGENT_API_KEY` — host-side Claude agent (see Agronomy AI below)

## Architecture

### Role & Permission System

Roles live in `fincas/roles.py` (`get_user_role()`, `has_role()`); access filtering is in `fincas/access.py` (`filter_farms_for_user()`, `filter_tasks_for_user()`, …); a context processor at `fincas/context_processors.py` injects role/permission flags into every template.

Hierarchy: **super admin > admin > peon-admin > cosechador > peon**

Per-view permission helpers in `fincas/views.py`:
- `_can_manage()` (line 75) — admin, peon-admin (manage farms/tasks/users)
- `_can_move_tasks()` (line 79) — cosechador and above

### Data Model (`fincas/models.py`)

- `Organization` ←M2M→ `Profile`, 1:N `Farm`
- `Farm` 1:N `FarmTag`, `CropRecord`, `Task`, `FarmAerialMap`, `FarmWeatherForecast`
- `Profile` extends `User` (auto-created via signal in `fincas/signals.py`), has `role`, `oidc_sub`
- `Task` → `Farm`, has `TaskStatus`, `TaskComment`s (with attachments)
- `CropRecord` → `Farm`, has `CropImage`s, optional geo point, optional `crop_name`/`category`; child `PlantScan` records hold AI bitácora entries
- `HarvestReport` → `Farm`, has `HarvestAllocation` per user (cajuelas as the canonical unit)
- `AgronomyDocument` — synced reference docs for the agronomy agent
- `AgronomyRecommendation` — recommendations awaiting user confirmation, can be applied back to a `CropRecord`
- `FarmAerialMap` — uploaded drone video → stitched orthomosaic with bounds/rotation/anchors

### Authentication

Two paths share `/accounts/login/`:
1. **Break-glass local admin** (`STATIC_ADMIN_USERNAME`/`STATIC_ADMIN_PASSWORD`) — only this account can use username/password. Custom view in `mifinca/auth_views.py`.
2. **OIDC SSO via Authentik** — `mozilla-django-oidc` plus `mifinca/oidc_backend.MiFincaOIDCBackend`, which reads `groups`/`organizations` claims and syncs them onto `Profile`. Hit `/accounts/login/?sso=1` to skip the local form.

Logout redirects to Authentik's end-session URL (`LOGOUT_REDIRECT_URL` in settings.py).

### Aerial Map Pipeline (`fincas/aerial.py` + chunked-upload views)

Large drone videos are uploaded in chunks because Cloudflare caps single-request bodies. The flow is:

1. `aerial_upload_init` — client requests an `upload_id`, server reserves a session dir under `MEDIA_ROOT`.
2. `aerial_upload_chunk` — N PUTs, each appending bytes (resumable via session metadata).
3. `aerial_upload_complete` — server stitches chunks, optionally re-compresses with ffmpeg (`AERIAL_SERVER_COMPRESS_*`), extracts frames, stitches an orthomosaic via OpenCV with `AERIAL_STITCH_TIMEOUT_SECONDS` (falls back to a single frame on timeout).
4. `aerial_save_position` — persists user-edited bounds/rotation/anchors so the overlay sits correctly on the Leaflet map.

`AERIAL_UPLOAD_MAX_BYTES` (default 100 MB) is the **browser** cap; `AERIAL_VIDEO_MAX_BYTES` (default 250 MB) is the **internal processing** cap. The frontend pre-compresses in-browser when the file exceeds the web cap (`AERIAL_CLIENT_COMPRESS_*`). When editing this pipeline, keep both caps consistent in `settings.py`.

### Agronomy AI Agent

Two cooperating pieces:

- **`fincas/agronomy.py`** — owns `AgronomyDocument` (coffee reference docs synced from external URLs), `FarmWeatherForecast` (Open-Meteo 7-day forecasts), document scoring/retrieval (`get_relevant_documents`), data-gap detection on `CropRecord` (`describe_crop_record_data_gaps`), and recommendation construction (`build_agronomy_recommendation`) / application (`apply_agronomy_recommendation`).
- **`fincas/agronomy_host_agent.py`** — proxies to a host-side Claude CLI exposed by the `api_agents` service. Used by `agronomy_chat` and `plant_scan_create` (the "botscora" feature, which sends a plant image + prompt to Claude and stores the response on `PlantScan`).

API surface: `/api/v1/agronomo/recomendar/`, `/api/v1/agronomo/recomendaciones/<id>/`, `/api/v1/agronomo/recomendaciones/<id>/confirmar/`, `/api/v1/plantas/<id>/bitacora/`, `/api/v1/plantas/<id>/imagen/`.

### External Services

`fincas/services.py` calls **Open-Meteo** for elevation (`fetch_elevation`) and current weather (`fetch_weather`); triggered by `update_farm_geodata()` whenever a farm's lat/lng changes. Multi-day forecasts go through `agronomy.refresh_farm_forecasts` instead.

### Frontend

No build step — plain JS in `fincas/static/fincas/`, each file paired with a feature (e.g., `harvest_chart.js`, `farm_detail_map.js`, `aerial.js`-related modules, `task_week_drag.js`). Leaflet.js for maps. Whitenoise serves `staticfiles/` in production with `CompressedManifestStaticFilesStorage`.

### Media Access

Media files (`/media/...`) are wrapped in `login_required` via `mifinca/urls.py` — they are **not** publicly served. Keep this when adding new media routes.

## CI

`.github/workflows/Ci.yaml` builds the Docker image and pushes to GHCR (`ghcr.io/<repo>:latest` and `:<sha>`) on push to `main`. No tests run in CI.

## miNotify — Centro de operaciones

Este proyecto está integrado con miNotify (`/home/tony/Desktop/miNotify`). Los emails con `[miFinca]`, `[MIFINCA]`, `mifinca` o `mi finca` en asunto/cuerpo/remitente son automáticamente despachados al agente Claude de este proyecto.

### Cuándo usar miNotify

- Para enviar una notificación a Discord (error en cosecha, alerta de clima, tarea completada)
- Para enviar un email externo
- Para pedirle algo a otro proyecto

### Cómo notificar (fast path — sin email)

```bash
# Notificar Discord
curl -s -X POST http://127.0.0.1:3099/notify \
  -H 'Content-Type: application/json' \
  -d '{"trigger":"miFinca","message":"Cosecha de lote #42 registrada"}'

# Enviar email
curl -s -X POST http://127.0.0.1:3099/email \
  -H 'Content-Type: application/json' \
  -d '{"trigger":"miFinca","to":"cliente@example.com","subject":"Reporte","text":"Texto"}'

# Pedir algo a otro proyecto
curl -s -X POST http://127.0.0.1:3099/dispatch \
  -H 'Content-Type: application/json' \
  -d '{"from":"miFinca","project":"VPS_CONTROLLER","message":"Verificar uptime del servidor de reportes"}'
```

### Cuándo me llaman a mí

Si miNotify me despacha un email, mi respuesta aparece automáticamente en Discord. No necesito hacer nada extra para confirmar — solo actuar y responder con texto claro.
