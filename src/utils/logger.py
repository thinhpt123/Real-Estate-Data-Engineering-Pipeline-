import logging
import sys

def get_logger(name: str):
    """
    Khởi tạo logger chuẩn cho toàn bộ project.
    Tự động in log ra console với format rõ ràng.
    """
    logger = logging.getLogger(name)
    
    # Nếu logger chưa có handler nào thì mới cấu hình (tránh bị in trùng lặp)
    if not logger.handlers:
        logger.setLevel(logging.INFO)
        
        # Tạo handler in ra màn hình console
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(logging.INFO)
        
        # Format: [Thời gian] - [Tên file] - [Cấp độ] - Nội dung
        formatter = logging.Formatter(
            '%(asctime)s - %(name)s - %(levelname)s - %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        console_handler.setFormatter(formatter)
        logger.addHandler(console_handler)
        
    return logger