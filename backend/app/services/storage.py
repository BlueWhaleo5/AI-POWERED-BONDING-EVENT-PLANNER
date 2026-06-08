"""
S3-Compatible Storage Service
- Dev: MinIO (local Docker)
- Production: Cloudflare R2 (free 10GB)
Both use identical S3 API — only .env changes between envs.
"""
import io
import uuid
from pathlib import Path
import aioboto3
from botocore.config import Config
from app.core.config import get_settings

settings = get_settings()

# Shared session (created once, reused)
_session = aioboto3.Session(
    aws_access_key_id=settings.S3_ACCESS_KEY,
    aws_secret_access_key=settings.S3_SECRET_KEY,
    region_name=settings.S3_REGION,
)


def _get_client():
    return _session.client(
        "s3",
        endpoint_url=settings.S3_ENDPOINT_URL,
        config=Config(signature_version="s3v4"),
    )


async def ensure_bucket(bucket: str = None) -> None:
    """Create bucket if it doesn't exist (idempotent)."""
    bucket = bucket or settings.S3_BUCKET_VENUES
    async with _get_client() as s3:
        try:
            await s3.head_bucket(Bucket=bucket)
        except Exception:
            await s3.create_bucket(Bucket=bucket)
            # Make bucket public-readable for image serving
            await s3.put_bucket_policy(
                Bucket=bucket,
                Policy=f'{{"Version":"2012-10-17","Statement":[{{"Effect":"Allow","Principal":"*","Action":"s3:GetObject","Resource":"arn:aws:s3:::{bucket}/*"}}]}}',
            )
            print(f"✅ Created bucket: {bucket}")


async def upload_image(
    data: bytes,
    filename: str,
    content_type: str = "image/jpeg",
    bucket: str = None,
) -> str:
    """
    Upload image bytes to MinIO/R2.
    Returns the public URL for the uploaded file.
    """
    bucket = bucket or settings.S3_BUCKET_VENUES
    key = f"venues/{uuid.uuid4().hex[:8]}_{filename}"

    async with _get_client() as s3:
        await s3.put_object(
            Bucket=bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
        )

    return f"{settings.S3_PUBLIC_URL}/{bucket}/{key}"


async def upload_spatial_model(
    file_path: str,
    venue_id: str,
    bucket: str = None,
) -> str:
    """
    Upload a 3DGS .splat or .ply file for a venue.
    Returns the public URL.
    """
    bucket = bucket or settings.S3_BUCKET_SPATIAL
    suffix = Path(file_path).suffix
    key = f"spatial/{venue_id}{suffix}"

    async with _get_client() as s3:
        with open(file_path, "rb") as f:
            await s3.put_object(
                Bucket=bucket,
                Key=key,
                Body=f.read(),
                ContentType="application/octet-stream",
            )

    return f"{settings.S3_PUBLIC_URL}/{bucket}/{key}"


async def upload_raw_data(data: dict | list, source: str, filename: str) -> str:
    """
    Store raw scraped JSON to MinIO/R2 before any parsing.
    Enables re-processing without re-crawling.
    Key format: raw/{source}/{filename}
    """
    import json
    bucket = settings.S3_BUCKET_RAW
    key = f"raw/{source}/{filename}"
    body = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")

    async with _get_client() as s3:
        await s3.put_object(
            Bucket=bucket,
            Key=key,
            Body=body,
            ContentType="application/json",
        )

    return f"{settings.S3_PUBLIC_URL}/{bucket}/{key}"


async def download_raw_data(source: str, filename: str) -> dict | list:
    """Download and parse a previously stored raw JSON file."""
    import json
    bucket = settings.S3_BUCKET_RAW
    key = f"raw/{source}/{filename}"
    data = await download_file(key, bucket=bucket)
    return json.loads(data.decode("utf-8"))


async def delete_file(key: str, bucket: str = None) -> None:
    bucket = bucket or settings.S3_BUCKET_VENUES
    async with _get_client() as s3:
        await s3.delete_object(Bucket=bucket, Key=key)


async def download_file(key: str, bucket: str = None) -> bytes:
    bucket = bucket or settings.S3_BUCKET_VENUES
    async with _get_client() as s3:
        response = await s3.get_object(Bucket=bucket, Key=key)
        return await response["Body"].read()
