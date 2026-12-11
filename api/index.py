"""Expose the Django WSGI application to Vercel's Python runtime."""

import os
import sys
from pathlib import Path

BASE_DIR = str(Path(__file__).resolve().parent.parent)
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "cems.settings")

from django.core.wsgi import get_wsgi_application

app = get_wsgi_application()
