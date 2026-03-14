"""Image upload to Cloudinary for public URLs."""

import io
import structlog
import cloudinary
import cloudinary.uploader

from src.config import settings

log = structlog.get_logger()


def _ensure_configured():
    """Configure Cloudinary if not already done."""
    if not settings.cloudinary_cloud_name:
        raise ValueError("Cloudinary credentials not configured. Set CLOUDINARY_CLOUD_NAME in .env")

    cloudinary.config(
        cloud_name=settings.cloudinary_cloud_name,
        api_key=settings.cloudinary_api_key,
        api_secret=settings.cloudinary_api_secret,
        secure=True,
    )


async def upload_image(image_bytes: bytes, filename: str = "post_image") -> str:
    """Upload image bytes to Cloudinary and return the public URL.
    
    Args:
        image_bytes: Raw image bytes (PNG or JPEG).
        filename: Base filename for the upload.
    
    Returns:
        Public URL string for the uploaded image.
    """
    _ensure_configured()

    try:
        result = cloudinary.uploader.upload(
            io.BytesIO(image_bytes),
            public_id=f"social_ai/{filename}",
            overwrite=True,
            resource_type="image",
            folder="social_ai_posts",
        )

        url = result.get("secure_url", "")
        log.info("image_uploaded", url=url, public_id=result.get("public_id"))
        return url

    except Exception as e:
        log.error("image_upload_failed", error=str(e))
        raise


async def delete_image(public_id: str) -> bool:
    """Delete an image from Cloudinary by public ID."""
    _ensure_configured()

    try:
        result = cloudinary.uploader.destroy(public_id)
        return result.get("result") == "ok"
    except Exception:
        return False
