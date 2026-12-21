
import cloudinary
import cloudinary.uploader
import cloudinary.api

from app.core.config import settings

from io import BytesIO
from typing import Optional
from fastapi import UploadFile, HTTPException
from starlette.concurrency import run_in_threadpool

# Cloudinary automatically reads CLOUDINARY environment variables
cloudinary.config(
    cloud_name=settings.cloudinary_cloud_name,
    api_key=settings.cloudinary_api_key,
    api_secret=settings.cloudinary_api_secret,
    secure=True,
)


MAX_FILE_SIZE = 5 * 1024 * 1024

ALLOWED_CONTENT_TYPES = {
    "image/jpeg",
    "image/png",
    "image/webp",
}


async def upload_image(
    file: UploadFile,
    folder: str,
    public_id: Optional[str] = None,
):
    """
    Upload an image to Cloudinary.
    """

    if file.content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(
            status_code=400,
            detail="Only JPEG, PNG and WEBP images are allowed."
        )

    contents = await file.read()

    if not contents:
        raise HTTPException(
            status_code=400,
            detail="Empty image file."
        )

    if len(contents) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=400,
            detail="Image size cannot exceed 5 MB."
        )

    # Basic file-signature validation
    valid_signatures = (
        contents.startswith(b"\xff\xd8\xff")  # JPEG
        or contents.startswith(b"\x89PNG\r\n\x1a\n")  # PNG
        or (
            len(contents) >= 12
            and contents[:4] == b"RIFF"
            and contents[8:12] == b"WEBP"
        )
    )

    if not valid_signatures:
        raise HTTPException(
            status_code=400,
            detail="Invalid image file."
        )

    image_stream = BytesIO(contents)

    try:
        result = await run_in_threadpool(
            cloudinary.uploader.upload,
            image_stream,
            folder=folder,
            public_id=public_id,
            resource_type="image",
            overwrite=False,
            transformation=[
                {
                    "quality": "auto",
                    "fetch_format": "auto"
                }
            ],
        )

        return {
            "url": result["secure_url"],
            "public_id": result["public_id"],
            "asset_id": result["asset_id"],
            "format": result["format"],
            "width": result["width"],
            "height": result["height"],
        }

    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail="Cloudinary image upload failed."
        ) from exc

    finally:
        await file.close()


async def delete_image(public_id: str):
    """
    Delete an image using its Cloudinary public ID.
    """

    try:
        result = await run_in_threadpool(
            cloudinary.uploader.destroy,
            public_id,
            resource_type="image",
            invalidate=True,
        )

        if result.get("result") not in ("ok", "not found"):
            raise HTTPException(
                status_code=502,
                detail="Unable to delete image from Cloudinary."
            )

        return {
            "success": result.get("result") == "ok",
            "public_id": public_id,
            "result": result.get("result"),
        }

    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail="Cloudinary deletion failed."
        ) from exc


async def replace_image(
    new_file: UploadFile,
    old_public_id: str,
    folder: str,
):
    """
    Upload new image first, then delete the old image.
    """

    new_image = await upload_image(
        file=new_file,
        folder=folder,
    )

    try:
        await delete_image(old_public_id)

    except Exception:
        # Avoid leaving an unnecessary new asset behind
        await delete_image(new_image["public_id"])
        raise

    return new_image


def get_image_url(public_id: str):
    """
    Generate a delivery URL from a Cloudinary public ID.
    """

    return cloudinary.CloudinaryImage(public_id).build_url(
        secure=True,
        quality="auto",
        fetch_format="auto",
    )
