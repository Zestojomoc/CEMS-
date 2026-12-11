import re

from django.conf import settings
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.static import serve


def serve_media(request, path):
    """Serve bundled media files with cache headers even when DEBUG=False."""
    response = serve(request, path, document_root=settings.MEDIA_ROOT)
    response.setdefault(
        'Cache-Control',
        'public, max-age=86400, s-maxage=604800, stale-while-revalidate=2592000',
    )
    return response


urlpatterns = [
    path('django-admin/', admin.site.urls),
    path('admin-panel/', include('dashboard.urls')),
    path('admin-panel/', include('accounts.urls')),
    path('register/', include('registrations.urls')),
    path('', include('events.urls')),
]

if not settings.MEDIA_URL.startswith(('http://', 'https://')):
    urlpatterns.append(
        re_path(
            r'^%s(?P<path>.*)$' % re.escape(settings.MEDIA_URL.lstrip('/')),
            serve_media,
        )
    )
