"""Nạp Silver (Parquet trên MinIO) vào PostgreSQL, schema `raw`, theo kiểu upsert (idempotent)."""
import io
import logging

import pandas as pd

logger = logging.getLogger(__name__)

BANG = "raw.giao_dich"
RANG_BUOC = "uq_giao_dich"
# Khoá nghiệp vụ của một giao dịch: trùng với tiêu chí loại trùng ở Silver
KHOA = ["ma_bbl", "so_can_ho", "ngay_ban", "gia_ban_usd"]

# Thứ tự cột của bảng (không gồm loaded_at, cột này tự điền)
COT_BANG = [
    "ma_bbl", "ma_quan", "ten_quan", "khu_vuc",
    "ma_nhom_cong_trinh", "ten_nhom_cong_trinh", "nhom_su_dung",
    "so_khoi", "so_lo", "dia_chi", "so_can_ho", "ma_buu_chinh",
    "nhom_thue_hien_tai", "nhom_thue_luc_ban",
    "loai_cong_trinh_hien_tai", "loai_cong_trinh_luc_ban",
    "so_don_vi_o", "so_don_vi_thuong_mai", "tong_so_don_vi",
    "dien_tich_dat_m2", "tong_dien_tich_san_m2", "dien_tich_tinh_gia_m2",
    "nam_xay_dung", "gia_ban_usd", "gia_moi_m2_usd",
    "ngay_ban", "thang_ban", "tep_nguon", "ds",
]

# Chạy mỗi lần nạp (IF NOT EXISTS nên an toàn): không phụ thuộc initdb chỉ chạy một lần.
# `staging` để sẵn cho dbt ở bước sau.
DDL = f"""
CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS staging;

CREATE TABLE IF NOT EXISTS {BANG} (
    ma_bbl                   text          NOT NULL,
    ma_quan                  smallint      NOT NULL,
    ten_quan                 text,
    khu_vuc                  text          NOT NULL,
    ma_nhom_cong_trinh       text,
    ten_nhom_cong_trinh      text,
    nhom_su_dung             text,
    so_khoi                  integer       NOT NULL,
    so_lo                    integer       NOT NULL,
    dia_chi                  text          NOT NULL,
    so_can_ho                text,
    ma_buu_chinh             text,
    nhom_thue_hien_tai       text,
    nhom_thue_luc_ban        text,
    loai_cong_trinh_hien_tai text,
    loai_cong_trinh_luc_ban  text,
    so_don_vi_o              integer,
    so_don_vi_thuong_mai     integer,
    tong_so_don_vi           integer,
    dien_tich_dat_m2         numeric(14,2),
    tong_dien_tich_san_m2    numeric(14,2),
    dien_tich_tinh_gia_m2    numeric(14,2),
    nam_xay_dung             smallint,
    gia_ban_usd              bigint        NOT NULL,
    gia_moi_m2_usd           numeric(14,2),
    ngay_ban                 date          NOT NULL,
    thang_ban                text          NOT NULL,
    tep_nguon                text,
    ds                       date          NOT NULL,
    loaded_at                timestamptz   NOT NULL DEFAULT now(),
    -- NULLS NOT DISTINCT (PostgreSQL 15+): nhiều dòng không có căn hộ vẫn bị coi là trùng nhau
    CONSTRAINT {RANG_BUOC} UNIQUE NULLS NOT DISTINCT ({", ".join(KHOA)})
);
"""


def chuan_bi_csv(df: pd.DataFrame) -> io.StringIO:
    """DataFrame Silver -> CSV trong bộ nhớ (đúng thứ tự COT_BANG) cho lệnh COPY."""
    thieu = [c for c in COT_BANG if c not in df.columns]
    if thieu:
        raise ValueError(f"Silver thiếu cột {thieu}, không nạp được vào {BANG}.")
    out = df[COT_BANG].copy()
    for c in ("ngay_ban", "ds"):
        out[c] = pd.to_datetime(out[c]).dt.strftime("%Y-%m-%d")
    buf = io.StringIO()
    out.to_csv(buf, index=False, header=False)    # giá trị thiếu -> ô trống -> NULL khi COPY
    buf.seek(0)
    return buf


def nap_vao_postgres(df: pd.DataFrame, conn) -> dict:
    """Upsert df vào raw.giao_dich trong CÙNG transaction của `conn` (người gọi commit/rollback).

    Chạy lại nhiều lần với cùng dữ liệu -> số dòng trong bảng không đổi.
    """
    if df.empty:
        raise ValueError("Silver rỗng, không có gì để nạp.")
    cot = ", ".join(COT_BANG)
    khoa = ", ".join(KHOA)
    cap_nhat = ", ".join(f"{c} = EXCLUDED.{c}" for c in COT_BANG if c not in KHOA)

    with conn.cursor() as cur:
        cur.execute(DDL)
        # 1. Đổ nhanh vào bảng tạm bằng COPY
        cur.execute("DROP TABLE IF EXISTS tmp_giao_dich")   # an toàn nếu gọi 2 lần trong cùng transaction
        cur.execute(f"CREATE TEMP TABLE tmp_giao_dich (LIKE {BANG} INCLUDING DEFAULTS) ON COMMIT DROP")
        cur.copy_expert(
            f"COPY tmp_giao_dich ({cot}) FROM STDIN WITH (FORMAT csv, NULL '')",
            chuan_bi_csv(df),
        )
        # 2. Upsert từ bảng tạm vào bảng chính; xmax = 0 nghĩa là dòng vừa được thêm mới
        cur.execute(f"""
            INSERT INTO {BANG} ({cot})
            SELECT DISTINCT ON ({khoa}) {cot}
            FROM tmp_giao_dich
            ORDER BY {khoa}
            ON CONFLICT ON CONSTRAINT {RANG_BUOC} DO UPDATE SET
                {cap_nhat}, loaded_at = now()
            RETURNING (xmax = 0) AS them_moi
        """)
        ket_qua = cur.fetchall()
        them_moi = sum(1 for (x,) in ket_qua if x)
        cur.execute(f"SELECT count(*) FROM {BANG}")
        tong = cur.fetchone()[0]
    return {
        "so_dong_silver": len(df),
        "them_moi": them_moi,
        "cap_nhat": len(ket_qua) - them_moi,
        "tong_trong_bang": tong,
    }


def load_silver_to_postgres(ds: str, bucket: str) -> dict:
    """Đọc silver/ds=<ds>/giao_dich.parquet từ MinIO và upsert vào Postgres."""
    from src.utils.pg_client import get_pg_conn
    from src.utils.s3_client import get_s3_client

    key = f"silver/ds={ds}/giao_dich.parquet"
    body = get_s3_client().get_object(Bucket=bucket, Key=key)["Body"].read()
    df = pd.read_parquet(io.BytesIO(body))
    logger.info("Đọc %s: %d dòng", key, len(df))

    conn = get_pg_conn()
    try:
        with conn:                      # thành công -> commit; lỗi -> rollback, không nạp dở dang
            thong_ke = nap_vao_postgres(df, conn)
    finally:
        conn.close()
    thong_ke["ds"] = ds
    logger.info("Nạp %s xong: %s", BANG, thong_ke)
    return thong_ke