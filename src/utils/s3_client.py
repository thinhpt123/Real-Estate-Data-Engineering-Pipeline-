import os
import time
import boto3
from botocore.client import Config
from botocore.exceptions import ClientError, ConnectionClosedError, EndpointConnectionError
from src.utils.logger import get_logger

logger = get_logger(__name__)

def get_s3_client():
    """Khởi tạo S3 client kết nối tới MinIO, đọc cấu hình từ biến môi trường."""
    endpoint = os.getenv("MINIO_ENDPOINT")
    user = os.getenv("MINIO_ROOT_USER")
    password = os.getenv("MINIO_ROOT_PASSWORD")

    missing = [
        name for name, val in [
            ("MINIO_ENDPOINT", endpoint),
            ("MINIO_ROOT_USER", user),
            ("MINIO_ROOT_PASSWORD", password),
        ] if not val
    ]
    if missing:
        raise EnvironmentError(
            f"Thiếu biến môi trường: {', '.join(missing)}. "
            f"Kiểm tra file .env và docker-compose.yml."
        )

    if not endpoint.startswith("http"):
        endpoint = f"http://{endpoint}"

    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        aws_access_key_id=user,
        aws_secret_access_key=password,
        config=Config(signature_version="s3v4"),
        region_name="us-east-1",
    )

def ensure_bucket(s3_client, bucket: str, retries: int = 10, delay: int = 3) -> None:
    """Tạo bucket nếu chưa có; tự thử lại nếu MinIO chưa sẵn sàng."""
    for attempt in range(1, retries + 1):
        try:
            s3_client.head_bucket(Bucket=bucket)
            return
        except ClientError as e:
            code = str(e.response.get("Error", {}).get("Code", ""))
            if code in ("404", "NoSuchBucket", "NotFound"):
                logger.info("Bucket '%s' chưa có, đang tạo...", bucket)
                s3_client.create_bucket(Bucket=bucket)
                return
            raise
        except (EndpointConnectionError, ConnectionClosedError):
            if attempt == retries:
                raise
            logger.warning("MinIO chưa sẵn sàng (lần %d/%d), thử lại sau %ds", attempt, retries, delay)
            time.sleep(delay)