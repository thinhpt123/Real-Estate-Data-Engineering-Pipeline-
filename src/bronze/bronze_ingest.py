import os
import sys
from src.utils.logger import get_logger
from src.utils.s3_client import get_s3_client, ensure_bucket
sys.path.append('/opt/airflow') 
logger = get_logger(__name__)

def ingest_to_bronze(ds: str, source_dir_path: str, bucket: str):
    """Upload toàn bộ file dữ liệu thô trong một thư mục lên tầng Bronze trên MinIO.
 
    Args:
        ds: ngày logic do Airflow truyền vào (YYYY-MM-DD).
        source_dir_path: thư mục chứa dữ liệu nguồn.
        bucket: tên bucket trên MinIO.
    """
    if not os.path.isdir(source_dir_path):
        raise NotADirectoryError(f"Đường dẫn không phải là thư mục: {source_dir_path}")
 
    files = [f for f in os.listdir(source_dir_path)
             if os.path.isfile(os.path.join(source_dir_path, f))]
    
    # Báo lỗi (task đỏ) thay vì chỉ cảnh báo, để không có chuyện task xanh mà Bronze trống
    if not files:
        raise FileNotFoundError(f"Không tìm thấy file nào trong thư mục: {source_dir_path}")
 
    s3_client = get_s3_client()
    ensure_bucket(s3_client, bucket)
 
    logger.info("Bắt đầu ingest %d file từ %s cho ngày %s", len(files), source_dir_path, ds)
    for file_name in files:
        object_key = f"bronze/ds={ds}/{file_name}"
        logger.info("Đang upload '%s' lên 's3://%s/%s'...", file_name, bucket, object_key)
        s3_client.upload_file(os.path.join(source_dir_path, file_name), bucket, object_key)
 
    logger.info("Upload thành công toàn bộ %d file.", len(files))
    return f"s3://{bucket}/bronze/ds={ds}/"