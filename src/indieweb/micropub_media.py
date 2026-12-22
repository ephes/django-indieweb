"""Micropub media uploads: limits, type checks, the site's sanitizer, storage and clean-up."""

from __future__ import annotations

import logging
import uuid
from contextlib import ExitStack
from dataclasses import dataclass, replace
from pathlib import PurePath
from tempfile import SpooledTemporaryFile

import filetype
from django.conf import settings
from django.core.files.base import File
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import UploadedFile
from django.http import HttpRequest
from django.utils.module_loading import import_string

from .log_redaction import exc_info_without_messages
from .micropub_requests import content_type_header_value

# Hosts filter on the logger name these messages have always had.
logger = logging.getLogger("indieweb.views")


MICROPUB_MEDIA_STORAGE_PREFIX = "indieweb/media"
DEFAULT_MICROPUB_MEDIA_MAX_UPLOAD_BYTES = 10 * 1024 * 1024
DEFAULT_MICROPUB_MEDIA_MAX_UPLOAD_COUNT = 10
DEFAULT_MICROPUB_MEDIA_MAX_UPLOAD_TOTAL_BYTES = 50 * 1024 * 1024
DEFAULT_MICROPUB_MEDIA_ALLOWED_TYPES = (
    "image/jpeg",
    "image/png",
    "image/gif",
    "image/webp",
    "image/heic",
    "image/heif",
    "audio/mpeg",
    "audio/mp4",
    "audio/ogg",
    "audio/wav",
    "audio/webm",
    "video/mp4",
    "video/quicktime",
    "video/ogg",
    "video/webm",
)
MICROPUB_MEDIA_TYPE_ALIASES = {
    "audio/mp3": "audio/mpeg",
    "audio/x-m4a": "audio/mp4",
    "audio/x-wav": "audio/wav",
}
# WebM, Ogg and MP4 hold audio or video in one container, and the signature
# often only names the container. Per declared type: the types sniffing may
# report for it. An MP4 recording is ``audio/mp4`` only with the brand ``M4A``.
MICROPUB_MEDIA_CONTAINER_SNIFFED_TYPES = {
    "audio/mp4": ("audio/mp4", "video/mp4"),
    "audio/webm": ("video/webm",),
    "video/ogg": ("audio/ogg",),
}
MICROPUB_MEDIA_TYPE_EXTENSIONS = {
    "image/jpeg": (".jpg", ".jpeg"),
    "image/png": (".png",),
    "image/gif": (".gif",),
    "image/webp": (".webp",),
    "image/heic": (".heic",),
    "image/heif": (".heif",),
    "audio/mpeg": (".mp3", ".mpeg", ".mpga"),
    "audio/mp4": (".m4a", ".mp4"),
    "audio/ogg": (".ogg", ".oga"),
    "audio/wav": (".wav",),
    "audio/webm": (".webm",),
    "video/mp4": (".mp4", ".m4v"),
    "video/quicktime": (".mov", ".qt"),
    "video/ogg": (".ogv", ".ogg"),
    "video/webm": (".webm",),
}
MICROPUB_MEDIA_TYPE_PREFERRED_SUFFIX = {
    content_type: suffixes[0] for content_type, suffixes in MICROPUB_MEDIA_TYPE_EXTENSIONS.items()
}


@dataclass(frozen=True)
class _ValidatedUpload:
    upload: UploadedFile
    content_type: str
    suffix: str


class MicropubMediaUploadError(Exception):
    """Internal exception carrying the HTTP status for upload validation/storage failures."""

    def __init__(self, status_code: int) -> None:
        self.status_code = status_code
        super().__init__(status_code)


def _canonical_content_type(value: str | None) -> str:
    """Return the canonical media type used for Micropub upload policy checks."""
    content_type = content_type_header_value(value)
    return MICROPUB_MEDIA_TYPE_ALIASES.get(content_type, content_type)


def _storage_name(suffix: str) -> str:
    """Return an unguessable storage key using a server-selected filename suffix."""
    return f"{MICROPUB_MEDIA_STORAGE_PREFIX}/{uuid.uuid4().hex}{suffix}"


def _storage_url(request: HttpRequest, stored_name: str) -> str:
    url = default_storage.url(stored_name)
    if url.startswith(("http://", "https://")):
        return url
    return request.build_absolute_uri(url)


def _upload_size_allowed(upload: UploadedFile) -> bool:
    max_bytes = getattr(settings, "INDIEWEB_MEDIA_MAX_UPLOAD_BYTES", DEFAULT_MICROPUB_MEDIA_MAX_UPLOAD_BYTES)
    if max_bytes is None:
        return True
    if upload.size is None:
        # Custom upload handler with unknown size; reject rather than storing an unbounded file.
        return False
    return upload.size <= int(max_bytes)


def _upload_count_allowed(uploads: list[UploadedFile]) -> bool:
    max_uploads = getattr(settings, "INDIEWEB_MEDIA_MAX_UPLOAD_COUNT", DEFAULT_MICROPUB_MEDIA_MAX_UPLOAD_COUNT)
    if max_uploads is None:
        return True
    return len(uploads) <= int(max_uploads)


def _upload_total_size_allowed(uploads: list[UploadedFile]) -> bool:
    max_bytes = getattr(
        settings, "INDIEWEB_MEDIA_MAX_UPLOAD_TOTAL_BYTES", DEFAULT_MICROPUB_MEDIA_MAX_UPLOAD_TOTAL_BYTES
    )
    if max_bytes is None:
        return True
    total_size = 0
    for upload in uploads:
        if upload.size is None:
            return False
        total_size += int(upload.size)
    return total_size <= int(max_bytes)


def _upload_type_allowed(content_type: str) -> bool:
    allowed_types = getattr(settings, "INDIEWEB_MEDIA_ALLOWED_TYPES", DEFAULT_MICROPUB_MEDIA_ALLOWED_TYPES)
    if allowed_types is None:
        return True
    return content_type in {_canonical_content_type(str(allowed_type)) for allowed_type in allowed_types}


def _sniffed_content_type(upload: UploadedFile) -> str | None:
    try:
        position = upload.tell()
    except (AttributeError, OSError):
        position = None
    try:
        upload.seek(0)
        # filetype inspects up to the first 261 bytes for supported signatures.
        kind = filetype.guess(upload.read(261))
    except (AttributeError, OSError):
        return None
    finally:
        try:
            upload.seek(0 if position is None else position)
        except (AttributeError, OSError):
            pass
    if kind is None:
        return None
    return _canonical_content_type(kind.mime)


def _validate_upload(upload: UploadedFile) -> _ValidatedUpload:
    """Validate a Micropub media upload before storage."""
    if not _upload_size_allowed(upload):
        raise MicropubMediaUploadError(413)
    sniffed_content_type = _sniffed_content_type(upload)
    declared_content_type = _canonical_content_type(upload.content_type)
    if not sniffed_content_type or not declared_content_type:
        raise MicropubMediaUploadError(415)
    if sniffed_content_type not in MICROPUB_MEDIA_CONTAINER_SNIFFED_TYPES.get(
        declared_content_type, (declared_content_type,)
    ):
        raise MicropubMediaUploadError(415)
    if declared_content_type not in MICROPUB_MEDIA_TYPE_EXTENSIONS:
        raise MicropubMediaUploadError(415)
    submitted_suffix = PurePath(upload.name or "").suffix.lower()
    if submitted_suffix and submitted_suffix not in MICROPUB_MEDIA_TYPE_EXTENSIONS[declared_content_type]:
        raise MicropubMediaUploadError(415)
    if not _upload_type_allowed(declared_content_type):
        raise MicropubMediaUploadError(415)
    return _ValidatedUpload(
        upload=upload,
        content_type=declared_content_type,
        suffix=MICROPUB_MEDIA_TYPE_PREFERRED_SUFFIX[declared_content_type],
    )


def _snapshot_upload(upload: UploadedFile, stack: ExitStack, remaining: int | None) -> UploadedFile:
    """Copy once with actual-byte limits; sniffing and storage share this owned file."""
    per_file = getattr(settings, "INDIEWEB_MEDIA_MAX_UPLOAD_BYTES", DEFAULT_MICROPUB_MEDIA_MAX_UPLOAD_BYTES)
    limits = [int(value) for value in (per_file, remaining) if value is not None]
    limit = min(limits) if limits else None
    snapshot = stack.enter_context(
        SpooledTemporaryFile(max_size=1024 * 1024, mode="w+b", dir=settings.FILE_UPLOAD_TEMP_DIR)
    )
    upload.seek(0)
    size = 0
    while True:
        read_size = 64 * 1024 if limit is None else min(64 * 1024, limit - size + 1)
        chunk = upload.read(read_size)
        if not chunk:
            break
        size += len(chunk)
        if limit is not None and size > limit:
            raise MicropubMediaUploadError(413)
        if snapshot.write(chunk) != len(chunk):
            raise OSError("Incomplete write to Micropub media upload spool")
    snapshot.seek(0)
    return UploadedFile(file=snapshot, name=upload.name, content_type=upload.content_type, size=size)


def _sanitize_upload(validated_upload: _ValidatedUpload) -> _ValidatedUpload:
    """Return the upload as ``INDIEWEB_MEDIA_SANITIZER`` wants it stored; any failure stores nothing."""
    sanitizer_path = getattr(settings, "INDIEWEB_MEDIA_SANITIZER", None)
    if not sanitizer_path:
        return validated_upload
    upload = validated_upload.upload
    try:
        sanitized = import_string(sanitizer_path)(upload)
    except ValueError as exc:
        logger.warning("INDIEWEB_MEDIA_SANITIZER refused a Micropub media upload")
        raise MicropubMediaUploadError(415) from exc
    if not isinstance(sanitized, File):
        raise TypeError("INDIEWEB_MEDIA_SANITIZER must return a File")
    if sanitized is not upload:
        # Storage backends read the media type from the file they are given.
        sanitized = UploadedFile(
            file=sanitized, name=upload.name, content_type=upload.content_type, size=sanitized.size
        )
    sanitized.seek(0)
    return replace(validated_upload, upload=sanitized)


def _validate_uploads(uploads: list[UploadedFile], stack: ExitStack) -> list[_ValidatedUpload]:
    if not _upload_count_allowed(uploads) or not _upload_total_size_allowed(uploads):
        raise MicropubMediaUploadError(413)
    total_limit = getattr(
        settings, "INDIEWEB_MEDIA_MAX_UPLOAD_TOTAL_BYTES", DEFAULT_MICROPUB_MEDIA_MAX_UPLOAD_TOTAL_BYTES
    )
    remaining = None if total_limit is None else int(total_limit)
    validated = []
    for upload in uploads:
        if not _upload_size_allowed(upload):
            raise MicropubMediaUploadError(413)
        snapshot = _snapshot_upload(upload, stack, remaining)
        if remaining is not None:
            remaining -= snapshot.size or 0
        validated.append(_sanitize_upload(_validate_upload(snapshot)))
    return validated


def _save_upload(validated_upload: _ValidatedUpload, owned_names: list[str]) -> str:
    """Store a Micropub media upload and return the stored name."""
    requested_name = _storage_name(validated_upload.suffix)
    # A collision is not ours to compensate. Storage must not overwrite keys.
    if default_storage.exists(requested_name):
        raise MicropubMediaUploadError(500)
    owned_names.append(requested_name)
    try:
        stored_name = default_storage.save(requested_name, validated_upload.upload)
        if stored_name != requested_name:
            # Storage chose another key because the requested one became
            # occupied after the check: that object belongs to another writer.
            owned_names.remove(requested_name)
            owned_names.append(stored_name)
        return stored_name
    except OSError as exc:
        logger.error("Unexpected error storing Micropub media upload", exc_info=exc_info_without_messages())
        raise MicropubMediaUploadError(500) from exc


def delete_stored_uploads(stored_names: list[str]) -> None:
    """Best-effort compensation for storage objects owned by this request."""
    for stored_name in stored_names:
        try:
            default_storage.delete(stored_name)
        except Exception:
            logger.error(
                "Failed to clean up owned Micropub media upload",
                exc_info=exc_info_without_messages(),
            )


def store_upload(request: HttpRequest, upload: UploadedFile) -> str:
    """Validate and publish one upload using the shared ownership boundary."""
    return store_uploads(request, [upload])[0]


def store_uploads(
    request: HttpRequest,
    uploads: list[UploadedFile],
    *,
    owned_names: list[str] | None = None,
) -> list[str]:
    """Own newly stored files until every URL is ready, then transfer ownership."""
    stored_names: list[str] = []
    cleanup_names: list[str] = []
    with ExitStack() as stack:
        try:
            validated_uploads = _validate_uploads(uploads, stack)
            for validated_upload in validated_uploads:
                stored_names.append(_save_upload(validated_upload, cleanup_names))
            urls = [_storage_url(request, stored_name) for stored_name in stored_names]
            if owned_names is not None:
                owned_names.extend(stored_names)
            return urls
        except Exception as exc:
            delete_stored_uploads(cleanup_names)
            if isinstance(exc, MicropubMediaUploadError):
                raise
            logger.error("Unexpected error publishing Micropub media upload", exc_info=exc_info_without_messages())
            raise MicropubMediaUploadError(500) from exc
