"""WSGI config for MiFinca."""
import os
from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "mifinca.settings")

application = get_wsgi_application()
