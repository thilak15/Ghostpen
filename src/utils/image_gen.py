"""Imagen 3 image generation via Google Gemini API."""

import io
import structlog
from PIL import Image

from google import genai
from google.genai import types

from src.config import settings

log = structlog.get_logger()


async def generate_image(prompt: str, aspect_ratio: str = "1:1") -> bytes | None:
    """Generate an image using Imagen 3 and return raw bytes.
    
    Args:
        prompt: Text description of the image to generate.
        aspect_ratio: Aspect ratio string, e.g. "1:1" for Instagram square,
                      "4:5" for Instagram portrait, "16:9" for landscape.
    
    Returns:
        Image bytes (PNG) or None if generation failed.
    """
    if not settings.gemini_api_key:
        log.error("gemini_api_key_not_set")
        return None

    client = genai.Client(api_key=settings.gemini_api_key)

    enhanced_prompt = (
        f"{prompt}. "
        "Style: Clean, modern, professional technical illustration. "
        "High contrast, vibrant colors on dark background. "
        "Suitable for social media."
    )

    models_to_try = [
        settings.imagen_model,
        "imagen-3.0-generate-001",
        "imagen-3.0-fast-generate-001",
    ]

    for model_name in models_to_try:
        try:
            response = client.models.generate_images(
                model=model_name,
                prompt=enhanced_prompt,
                config=types.GenerateImagesConfig(
                    number_of_images=1,
                ),
            )

            if response.generated_images:
                image_data = response.generated_images[0]
                image_bytes = image_data.image.image_bytes
                log.info("image_generated", model=model_name, prompt_preview=prompt[:80])
                return image_bytes

            log.warning("no_images_generated", model=model_name, prompt=prompt[:80])

        except Exception as e:
            log.warning("image_model_failed", model=model_name, error=str(e))
            continue

    log.error("all_image_models_failed", prompt=prompt[:80])
    return None


def resize_image(image_bytes: bytes, max_size: tuple[int, int] = (1080, 1080)) -> bytes:
    """Resize image to fit within max dimensions while maintaining aspect ratio."""
    img = Image.open(io.BytesIO(image_bytes))
    img.thumbnail(max_size, Image.Resampling.LANCZOS)

    output = io.BytesIO()
    img.save(output, format="PNG", quality=95)
    return output.getvalue()
