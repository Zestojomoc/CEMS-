import mimetypes
import re
from pathlib import Path
from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import Storage
from django.utils.deconstruct import deconstructible
from django.utils.encoding import filepath_to_uri


@deconstructible
class DatabaseMediaStorage(Storage):
    """
    Persistent Django file storage backed by PostgreSQL/SQLite via events.models.StoredMedia.
    Never writes to the local filesystem (safe on read-only serverless environments like Vercel),
    with a read-only fallback to MEDIA_ROOT for pre-bundled static media files.
    """

    @staticmethod
    def _normalize_name(name):
        return re.sub(r'/+', '/', (name or '').replace('\\', '/')).lstrip('/')

    @staticmethod
    def _local_fallback_path(norm_name):
        media_root = getattr(settings, 'MEDIA_ROOT', None)
        if not media_root or not norm_name:
            return None
        try:
            root = Path(media_root).resolve()
            candidate = (root / norm_name).resolve()
            candidate.relative_to(root)
            return candidate
        except (OSError, ValueError):
            return None

    def get_available_name(self, name, max_length=None):
        norm_name = self._normalize_name(name)
        available = super().get_available_name(norm_name, max_length=max_length)
        return self._normalize_name(available)

    def _save(self, name, content):
        from events.models import StoredMedia

        norm_name = self._normalize_name(name)
        if hasattr(content, 'seek') and callable(content.seek):
            try:
                content.seek(0)
            except (OSError, ValueError):
                pass

        raw_bytes = content.read()
        if isinstance(raw_bytes, str):
            raw_bytes = raw_bytes.encode('utf-8')
        elif isinstance(raw_bytes, memoryview):
            raw_bytes = raw_bytes.tobytes()

        content_type = (
            mimetypes.guess_type(norm_name)[0]
            or getattr(content, 'content_type', None)
            or 'application/octet-stream'
        )
        content_type = str(content_type)[:100]

        StoredMedia.objects.update_or_create(
            name=norm_name,
            defaults={
                'content_type': content_type,
                'data': raw_bytes,
                'size': len(raw_bytes),
            },
        )
        return norm_name

    def _open(self, name, mode='rb'):
        from events.models import StoredMedia

        norm_name = self._normalize_name(name)
        obj = StoredMedia.objects.only('data').filter(name=norm_name).first()
        if obj is not None:
            return ContentFile(bytes(obj.data), name=norm_name)

        local_path = self._local_fallback_path(norm_name)
        if local_path is not None and local_path.is_file():
            return ContentFile(local_path.read_bytes(), name=norm_name)

        raise FileNotFoundError(f'Media file not found: {norm_name}')

    def exists(self, name):
        from events.models import StoredMedia

        norm_name = self._normalize_name(name)
        if not norm_name:
            return False
        return StoredMedia.objects.filter(name=norm_name).exists()

    def delete(self, name):
        from events.models import StoredMedia

        norm_name = self._normalize_name(name)
        if not norm_name:
            return
        StoredMedia.objects.filter(name=norm_name).delete()

    def size(self, name):
        from events.models import StoredMedia

        norm_name = self._normalize_name(name)
        db_size = (
            StoredMedia.objects.filter(name=norm_name)
            .values_list('size', flat=True)
            .first()
        )
        if db_size is not None:
            return db_size

        local_path = self._local_fallback_path(norm_name)
        if local_path is not None and local_path.is_file():
            return local_path.stat().st_size

        raise FileNotFoundError(f'Media file not found: {norm_name}')

    def url(self, name):
        norm_name = self._normalize_name(name)
        media_url = (settings.MEDIA_URL or '/media/').rstrip('/')
        return f'{media_url}/{filepath_to_uri(norm_name)}'
