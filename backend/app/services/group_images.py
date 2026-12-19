"""Group pictures: decoded in full, checked, shrunk and re-encoded before anything is stored.

Only PNG, JPEG and WebP are accepted, whatever the file is called or claims to be. The size on disk, the
declared dimensions and the pixel count are checked before decoding, so a small file that would unpack
into a huge image (a decompression bomb) is refused without being decoded. The stored copy is a fresh
WebP built from the pixels alone: no EXIF, XMP, text chunks or colour profiles survive, and photos keep
their intended orientation.
"""
import hashlib
import warnings
from dataclasses import dataclass
from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError

from app.config import settings
from app.core.errors import AppError

FORMATS = ("PNG", "JPEG", "WEBP")
MEDIA_TYPE = "image/webp"
MIN_SIDE = 16


class InvalidImage(AppError):
    status_code = 422
    code = "invalid_image"
    detail = "Choose a PNG, JPEG or WebP picture."


@dataclass(frozen=True)
class Picture:
    data: bytes
    media_type: str
    width: int
    height: int
    digest: str


def too_large() -> AppError:
    kb = settings.group_image_bytes // 1024
    return AppError(f"Choose a picture of {kb} KB or less.", code="payload_too_large", status_code=413)


def prepare(data: bytes) -> Picture:
    if len(data) > settings.group_image_bytes:
        raise too_large()
    if not data:
        raise InvalidImage()
    with warnings.catch_warnings():
        # Pillow warns before raising on very large images; either way the picture is refused.
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        try:
            with Image.open(BytesIO(data), formats=FORMATS) as image:
                width, height = image.size
                if (min(width, height) < MIN_SIDE or max(width, height) > settings.group_image_max_side
                        or width * height > settings.group_image_max_pixels):
                    raise InvalidImage(f"Choose a picture between {MIN_SIDE} and {settings.group_image_max_side} "
                                       "pixels on each side.")
                if getattr(image, "n_frames", 1) > 1:
                    raise InvalidImage("Choose a still picture, not an animation.")
                image.load()
                upright = ImageOps.exif_transpose(image)
                clean = pixels_only(upright)
        except InvalidImage:
            raise
        except (UnidentifiedImageError, Image.DecompressionBombError, Image.DecompressionBombWarning, OSError,
                SyntaxError, ValueError, EOFError):
            raise InvalidImage() from None
    clean.thumbnail((settings.group_image_side, settings.group_image_side), Image.Resampling.LANCZOS)
    out = BytesIO()
    clean.save(out, "WEBP", quality=85, method=4)
    stored = out.getvalue()
    return Picture(stored, MEDIA_TYPE, clean.width, clean.height, hashlib.sha256(stored).hexdigest())


def pixels_only(image: Image.Image) -> Image.Image:
    """A new image holding only the pixels, in RGB or RGBA, with none of the original's metadata."""
    alpha = image.mode in ("RGBA", "LA", "PA") or (image.mode == "P" and "transparency" in image.info)
    mode = "RGBA" if alpha else "RGB"
    converted = image.convert(mode)
    return Image.frombytes(mode, converted.size, converted.tobytes())
