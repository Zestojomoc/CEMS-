import hashlib
import re

from django.conf import settings
from django.contrib import admin
from django.http import Http404, HttpResponse, HttpResponseNotModified
from django.urls import include, path, re_path
from django.views.static import serve

MEDIA_CACHE_CONTROL = (
    'public, max-age=86400, s-maxage=604800, stale-while-revalidate=2592000'
)


def serve_media(request, path):
    """Serve DB-stored uploads first, falling back to bundled MEDIA_ROOT files."""
    norm_path = path.replace('\\', '/').lstrip('/')
    if not norm_path or '\x00' in norm_path or '..' in norm_path.split('/'):
        raise Http404('Invalid media path')

    from events.models import StoredMedia

    media_obj = (
        StoredMedia.objects.only('data', 'content_type', 'size', 'updated_at')
        .filter(name=norm_path)
        .first()
    )
    if media_obj is not None:
        ts = media_obj.updated_at.timestamp() if media_obj.updated_at else 0
        raw_etag = f'{media_obj.size}:{ts:.6f}'
        etag = f'"{hashlib.md5(raw_etag.encode("utf-8"), usedforsecurity=False).hexdigest()}"'
        if_none_match = request.META.get('HTTP_IF_NONE_MATCH', '')
        if if_none_match and (
            if_none_match.strip() == '*'
            or any(
                tag.strip().removeprefix('W/') == etag
                for tag in if_none_match.split(',')
            )
        ):
            response = HttpResponseNotModified()
            response['ETag'] = etag
            response['Cache-Control'] = MEDIA_CACHE_CONTROL
            return response

        payload = bytes(media_obj.data)
        response = HttpResponse(payload, content_type=media_obj.content_type)
        response['Content-Length'] = str(len(payload))
        response['ETag'] = etag
        response['Cache-Control'] = MEDIA_CACHE_CONTROL
        return response

    response = serve(request, norm_path, document_root=settings.MEDIA_ROOT)
    response.setdefault('Cache-Control', MEDIA_CACHE_CONTROL)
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
