import os
import sys
import pytest

# Thêm đường dẫn gốc để Python tìm thấy thư mục src (dành cho lúc chạy test)
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

# Import các hàm từ file đã tách
from src.utils.s3_client import get_s3_client, ensure_bucket
from src.bronze.ingest_bronze import ingest_to_bronze

def test_s3_connection():
    """Test xem có kết nối được tới MinIO không và tạo bucket thành công không."""
    try:
        s3 = get_s3_client()
        bucket_name = "test-bucket-pytest"
        
        # Thử tạo bucket
        ensure_bucket(s3, bucket_name)
        
        # Kiểm tra bucket đã tồn tại chưa
        response = s3.list_buckets()
        buckets = [b['Name'] for b in response.get('Buckets', [])]
        
        assert bucket_name in buckets, "Bucket chưa được tạo thành công"
        print(f"\n✅ Kết nối MinIO thành công, đã tạo bucket {bucket_name}")
        
    except Exception as e:
        pytest.fail(f"Lỗi kết nối MinIO: {e}")

