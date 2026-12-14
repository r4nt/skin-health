import hashlib
import os
import stat
import tempfile
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

THUMB_MAX_SIZE = (480, 480)


class StorageError(Exception):
    """Base storage error."""


class InvalidImageError(StorageError):
    """Raised when uploaded bytes are not a valid JPEG image."""


class ImmutableCollisionError(StorageError):
    """Raised if attempting to overwrite an immutable raw capture."""


@dataclass(frozen=True)
class StoredMedia:
    raw_path: str  # POSIX relative path under STORAGE_ROOT
    sha256: str
    size_bytes: int


class MediaStorage:
    """Manages immutable raw/ archives and rebuildable derived/ artifacts."""

    def __init__(self, storage_root: Path, max_upload_bytes: int = 25 * 1024 * 1024) -> None:
        self.root = storage_root.expanduser().resolve()
        self.raw_dir = self.root / "raw"
        self.derived_dir = self.root / "derived"
        self.max_upload_bytes = max_upload_bytes
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        self.derived_dir.mkdir(parents=True, exist_ok=True)

    def _validate_jpeg_bytes(self, data: bytes) -> None:
        if not data:
            raise InvalidImageError("Uploaded image payload is empty.")
        if len(data) > self.max_upload_bytes:
            raise InvalidImageError(
                f"Uploaded image exceeds max size of {self.max_upload_bytes} bytes."
            )
        try:
            with Image.open(BytesIO(data)) as img:
                if img.format != "JPEG":
                    raise InvalidImageError("Only JPEG captures are accepted.")
                img.verify()
        except InvalidImageError:
            raise
        except (UnidentifiedImageError, OSError, ValueError) as exc:
            raise InvalidImageError("Uploaded file is not a valid JPEG image.") from exc

    def _write_immutable_file(self, relative_path: Path, data: bytes) -> StoredMedia:
        self._validate_jpeg_bytes(data)
        target = (self.root / relative_path).resolve()
        if not target.is_relative_to(self.raw_dir):
            raise StorageError("Target path escapes raw storage directory.")
        if target.exists():
            raise ImmutableCollisionError(f"Immutable raw file already exists: {relative_path}")

        target.parent.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256(data).hexdigest()

        fd, tmp_name = tempfile.mkstemp(prefix=".tmp_", suffix=".jpg", dir=target.parent)
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(tmp_path, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
            try:
                # Hard-link fails atomically if target already exists (write-once guarantee)
                os.link(tmp_path, target)
            except FileExistsError as exc:
                raise ImmutableCollisionError(
                    f"Immutable raw file already exists: {relative_path}"
                ) from exc
        finally:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)

        return StoredMedia(
            raw_path=relative_path.as_posix(),
            sha256=digest,
            size_bytes=len(data),
        )

    def save_spot_capture(
        self, person_id: str, spot_id: str, capture_id: str, data: bytes
    ) -> StoredMedia:
        rel = Path("raw") / person_id / spot_id / f"{capture_id}.jpg"
        stored = self._write_immutable_file(rel, data)
        # Eagerly build derived thumbnail (always rebuildable if derived/ is purged)
        self.ensure_thumbnail(stored.raw_path)
        return stored

    def save_episode_photo(
        self, person_id: str, episode_id: str, photo_id: str, data: bytes
    ) -> StoredMedia:
        rel = Path("raw") / person_id / "episodes" / episode_id / f"{photo_id}.jpg"
        stored = self._write_immutable_file(rel, data)
        self.ensure_thumbnail(stored.raw_path)
        return stored

    def resolve_raw_path(self, raw_path: str) -> Path:
        candidate = (self.root / raw_path).resolve()
        if not candidate.is_relative_to(self.raw_dir):
            raise StorageError("Invalid raw_path outside raw storage directory.")
        if not candidate.is_file():
            raise FileNotFoundError(f"Raw media not found: {raw_path}")
        return candidate

    def thumbnail_path_for(self, raw_path: str) -> Path:
        raw_rel = Path(raw_path)
        parts = raw_rel.parts
        if len(parts) < 2 or parts[0] != "raw":
            raise StorageError(f"Unexpected raw_path structure: {raw_path}")
        sub_parts = parts[1:-1]
        filename = parts[-1]
        thumb = (self.derived_dir.joinpath(*sub_parts, "thumbs", filename)).resolve()
        if not thumb.is_relative_to(self.derived_dir):
            raise StorageError("Thumbnail path escapes derived directory.")
        return thumb

    def ensure_thumbnail(self, raw_path: str) -> Path:
        """Return EXIF-stripped thumbnail in derived/, rebuilding from raw/ if absent."""
        thumb_path = self.thumbnail_path_for(raw_path)
        if thumb_path.is_file():
            return thumb_path

        source_path = self.resolve_raw_path(raw_path)
        thumb_path.parent.mkdir(parents=True, exist_ok=True)
        with Image.open(source_path) as img:
            oriented = ImageOps.exif_transpose(img).convert("RGB")
            oriented.thumbnail(THUMB_MAX_SIZE, Image.Resampling.LANCZOS)
            buf = BytesIO()
            # Re-encoding without exif= strips all EXIF/GPS metadata from derived thumbnails
            oriented.save(buf, format="JPEG", quality=82, optimize=True)
            thumb_bytes = buf.getvalue()

        fd, tmp_name = tempfile.mkstemp(prefix=".thumb_", suffix=".jpg", dir=thumb_path.parent)
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(thumb_bytes)
                handle.flush()
            os.replace(tmp_path, thumb_path)
        finally:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)

        return thumb_path

    def verify_sha256(self, raw_path: str, expected_sha256: str) -> bool:
        path = self.resolve_raw_path(raw_path)
        hasher = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(65536), b""):
                hasher.update(chunk)
        return hasher.hexdigest() == expected_sha256
