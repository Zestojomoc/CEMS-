from django.conf import settings


def static_version(request):
    """Expose content-hash static asset version for automatic cache-busting."""
    return {'STATIC_VERSION': settings.STATIC_VERSION}
