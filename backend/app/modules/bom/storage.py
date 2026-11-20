from functools import lru_cache
import logging

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.config import settings

logger = logging.getLogger(__name__)


@lru_cache
def s3():
    config = settings()
    if not (config.s3_endpoint and config.s3_access_key and config.s3_secret_key):
        raise StorageUnavailable
    return boto3.client(
        "s3", endpoint_url=config.s3_endpoint, aws_access_key_id=config.s3_access_key,
        aws_secret_access_key=config.s3_secret_key, region_name=config.s3_region,
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"},
                      connect_timeout=4, read_timeout=20, retries={"max_attempts": 2}),
    )


class StorageUnavailable(Exception):
    pass


def ensure_bucket():
    client, bucket = s3(), settings().s3_bucket
    try:
        client.head_bucket(Bucket=bucket)
    except ClientError as exc:
        if exc.response["ResponseMetadata"]["HTTPStatusCode"] != 404:
            raise
        try:
            client.create_bucket(Bucket=bucket)
        except ClientError as race:
            if race.response["Error"]["Code"] not in {"BucketAlreadyExists", "BucketAlreadyOwnedByYou"}:
                raise
            client.head_bucket(Bucket=bucket)


def put(key: str, content: bytes, content_type: str) -> None:
    s3().put_object(Bucket=settings().s3_bucket, Key=key, Body=content, ContentType=content_type)


def fetch(key: str):
    return s3().get_object(Bucket=settings().s3_bucket, Key=key)


def remove(keys: list[str]) -> None:
    if not keys:
        return
    try:
        for offset in range(0, len(keys), 1000):
            result = s3().delete_objects(
                Bucket=settings().s3_bucket,
                Delete={"Objects": [{"Key": key} for key in keys[offset:offset + 1000]], "Quiet": True},
            )
            if result.get("Errors"):
                logger.warning("BOM object storage cleanup was incomplete")
    except Exception:
        logger.warning("BOM object storage cleanup failed", exc_info=True)
