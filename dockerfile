FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV SQLITE_PATH=/data/db.sqlite3

# OpenCV headless needs libGL/libglib at runtime; imageio-ffmpeg ships its own ffmpeg binary.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN mkdir -p /data

VOLUME ["/data"]

EXPOSE 8000

CMD ["sh", "-c", "python manage.py migrate --noinput && python manage.py collectstatic --noinput && if [ \"${SEED_DEMO_DATA:-false}\" = \"true\" ]; then python manage.py seed_data; fi && python manage.py ensure_static_admin && exec python manage.py runserver 0.0.0.0:8000 --noreload"]
