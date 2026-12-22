"""S3 버킷 설정과 SDK 연결."""
import os
import re
from dataclasses import dataclass

from dotenv import load_dotenv

from app.paths import ENV_FILE


@dataclass(frozen=True)
class S3BucketSettings:
    bucket: str
    region: str

    configuration_error = ValueError

    def __post_init__(self):
        if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", self.bucket):
            raise self.configuration_error("invalid_s3_bucket")

        if not re.fullmatch(r"[a-z0-9-]+", self.region):
            raise self.configuration_error("invalid_aws_region")

    @classmethod
    def _bucket_environment(cls):
        load_dotenv(ENV_FILE)

        if not os.getenv("S3_BUCKET") or not os.getenv("AWS_REGION"):
            raise cls.configuration_error("missing_s3_bucket_or_region")

        return os.environ["S3_BUCKET"], os.environ["AWS_REGION"]

    @classmethod
    def from_environment(cls):
        return cls(*cls._bucket_environment())


def create_s3_client(settings):
    import boto3
    from botocore.config import Config

    return boto3.client("s3", region_name=settings.region,
                        config=Config(connect_timeout=5, read_timeout=30,
                                      retries={"mode": "standard", "total_max_attempts": 3}))


def error_code(error):
    response = getattr(error, "response", None)

    if not isinstance(response, dict):
        return ""

    detail = response.get("Error")
    return str(detail.get("Code", "")) if isinstance(detail, dict) else ""
