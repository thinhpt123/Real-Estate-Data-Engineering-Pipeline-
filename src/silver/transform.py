"""Bronze (file Excel/CSV NYC Rolling Sales thô trên MinIO) -> Silver (Parquet sạch, tên cột tiếng Việt)."""
import io
import json
import os
import re
from datetime import date

import numpy as np
import pandas as pd

# SỬA LỖI 1: Import từ file clean.py thay vì cleaners
from silver.clean import (
    BOROUGH_NAMES,
    building_category_code,
    building_category_vi,
    extract_unit_from_address,
    normalize_address,
    normalize_code,
    normalize_neighborhood,
    normalize_unit,
    parse_area_sqft,
    parse_borough_code,
    parse_int,
    parse_price_usd,
    parse_sale_date,
    parse_year_built,
    parse_zip,
    sqft_to_m2,
    usage_group,
)

# SỬA LỖI 2: Dùng logger chuẩn từ utils
from utils.logger import get_logger

logger = get_logger(__name__)

# ------------------------------------------------------------
# Việt hóa tên cột: tên gốc (đã viết hoa, gộp khoảng trắng) -> tên cột Silver
# ------------------------------------------------------------
COT_NGUON = {
    "BOROUGH": "ma_quan",
    "NEIGHBORHOOD": "khu_vuc",
    "BUILDING CLASS CATEGORY": "nhom_cong_trinh",
    "TAX CLASS AT PRESENT": "nhom_thue_hien_tai",
    "BLOCK": "so_khoi",
    "LOT": "so_lo",
    "EASEMENT": "dia_dich",                       # không đưa vào Silver (gần như luôn trống)
    "BUILDING CLASS AT PRESENT": "loai_cong_trinh_hien_tai",
    "ADDRESS": "dia_chi",
    "APARTMENT NUMBER": "so_can_ho",
    "ZIP CODE": "ma_buu_chinh",
    "RESIDENTIAL UNITS": "so_don_vi_o",
    "COMMERCIAL UNITS": "so_don_vi_thuong_mai",
    "TOTAL UNITS": "tong_so_don_vi",
    "LAND SQUARE FEET": "dien_tich_dat_sqft",
    "GROSS SQUARE FEET": "tong_dien_tich_san_sqft",
    "YEAR BUILT": "nam_xay_dung",
    "TAX CLASS AT TIME OF SALE": "nhom_thue_luc_ban",
    "BUILDING CLASS AT TIME OF SALE": "loai_cong_trinh_luc_ban",
    "SALE PRICE": "gia_ban_usd",
    "SALE DATE": "ngay_ban",
}
BAT_BUOC = ["BOROUGH", "NEIGHBORHOOD", "BUILDING CLASS CATEGORY", "BLOCK", "LOT",
            "ADDRESS", "SALE PRICE", "SALE DATE"]

# Ngưỡng làm sạch (sửa tại đây nếu thấy loại quá tay/quá nhẹ)
MIN_GIA_USD = 10_000              # dưới mức này coi là chuyển nhượng không qua thị trường
MAX_GIA_USD = 5_000_000_000
MIN_DIEN_TICH_M2 = 9              # ~100 sq ft
MAX_DIEN_TICH_M2 = 1_000_000
IQR_K = 3.0                       # hệ số rào IQR cho giá/m² (trên thang log10)
IQR_MIN_NHOM = 30                 # nhóm công trình ít hơn số này thì bỏ qua bước IQR

COT_DAU_RA = [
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
COT_SO_NGUYEN = ["ma_quan", "so_khoi", "so_lo", "so_don_vi_o", "so_don_vi_thuong_mai",
                 "tong_so_don_vi", "nam_xay_dung"]


def chuan_hoa_ten_cot(x) -> str:
    """'Residential\\nUnits ' -> 'RESIDENTIAL UNITS'."""
    return re.sub(r"\s+", " ", str(x)).strip().upper()


# ============================================================
# Đọc file thô (Excel/CSV có vài dòng tiêu đề trước dòng header)
# ============================================================
def doc_du_lieu_tho(ten_tep: str, noi_dung: bytes) -> pd.DataFrame:
    """Đọc file, tự tìm dòng header (dòng chứa ô 'BOROUGH'), trả DataFrame toàn chuỗi."""
    buf = io.BytesIO(noi_dung)
    ten = ten_tep.lower()
    if ten.endswith((".xlsx", ".xlsm", ".xls")):
        tho = pd.read_excel(buf, header=None, dtype=str)
    elif ten.endswith(".csv"):
        # names=range(30): dòng tiêu đề có ít cột hơn dòng dữ liệu, tránh lỗi ParserError
        tho = pd.read_csv(buf, header=None, dtype=str, names=range(30))
        tho = tho.dropna(axis=1, how="all")
    else:
        raise ValueError(f"Định dạng không hỗ trợ: {ten_tep}")

    idx = None
    for i in range(min(len(tho), 30)):
        o = {chuan_hoa_ten_cot(c) for c in tho.iloc[i].tolist() if isinstance(c, str)}
        if "BOROUGH" in o:
            idx = i
            break
    if idx is None:
        raise ValueError(f"Không tìm thấy dòng header (ô 'BOROUGH') trong {ten_tep}")

    ten_cot = [chuan_hoa_ten_cot(c) if isinstance(c, str) else "" for c in tho.iloc[idx]]
    bang = tho.iloc[idx + 1:].copy()
    bang.columns = ten_cot
    bang = bang.loc[:, [bool(c) for c in ten_cot]]
    bang = bang.dropna(how="all").reset_index(drop=True)
    bang["tep_nguon"] = ten_tep
    return bang


# ============================================================
# Làm sạch
# ============================================================
def clean_dataframe(raw: pd.DataFrame, ds: str) -> tuple:
    """Trả (DataFrame Silver, dict thống kê số dòng bị loại ở từng bước)."""
    tk = {"so_dong_dau_vao": len(raw)}
    df = raw.rename(columns=COT_NGUON)

    thieu = [k for k in BAT_BUOC if COT_NGUON[k] not in df.columns]
    if thieu:
        raise ValueError(
            f"Thiếu cột bắt buộc {thieu}. Kiểm tra file có đủ cột đến SALE PRICE, SALE DATE "
            f"(ảnh mẫu chỉ hiện đến cột BUILDING CLASS AT TIME OF SALE)."
        )

    def cot(ten):
        if ten in df.columns:
            return df[ten]
        return pd.Series([None] * len(df), index=df.index, dtype=object)

    max_nam = date.today().year + 3
    ma_nhom = cot("nhom_cong_trinh").map(building_category_code)
    so_can_ho = cot("so_can_ho").map(normalize_unit)
    # căn hộ đôi khi nằm lẫn trong địa chỉ: '..., 25' hoặc '...STREET- 25'
    so_can_ho = so_can_ho.where(so_can_ho.notna(), cot("dia_chi").map(extract_unit_from_address).map(normalize_unit))

    out = pd.DataFrame({
        "ma_quan": cot("ma_quan").map(parse_borough_code),
        "khu_vuc": cot("khu_vuc").map(normalize_neighborhood),
        "ma_nhom_cong_trinh": ma_nhom,
        "so_khoi": cot("so_khoi").map(parse_int),
        "so_lo": cot("so_lo").map(parse_int),
        "dia_chi": cot("dia_chi").map(normalize_address),
        "so_can_ho": so_can_ho,
        "ma_buu_chinh": cot("ma_buu_chinh").map(parse_zip),
        "nhom_thue_hien_tai": cot("nhom_thue_hien_tai").map(normalize_code),
        "nhom_thue_luc_ban": cot("nhom_thue_luc_ban").map(normalize_code),
        "loai_cong_trinh_hien_tai": cot("loai_cong_trinh_hien_tai").map(normalize_code),
        "loai_cong_trinh_luc_ban": cot("loai_cong_trinh_luc_ban").map(normalize_code),
        "so_don_vi_o": cot("so_don_vi_o").map(parse_int),
        "so_don_vi_thuong_mai": cot("so_don_vi_thuong_mai").map(parse_int),
        "tong_so_don_vi": cot("tong_so_don_vi").map(parse_int),
        "dien_tich_dat_m2": cot("dien_tich_dat_sqft").map(parse_area_sqft).map(sqft_to_m2),
        "tong_dien_tich_san_m2": cot("tong_dien_tich_san_sqft").map(parse_area_sqft).map(sqft_to_m2),
        "nam_xay_dung": cot("nam_xay_dung").map(lambda v: parse_year_built(v, max_year=max_nam)),
        "gia_ban_usd": cot("gia_ban_usd").map(parse_price_usd),
        "ngay_ban": cot("ngay_ban").map(parse_sale_date),
        "tep_nguon": cot("tep_nguon"),
    })

    # 1. Thiếu trường cốt lõi (giá không đọc được, không có ngày bán, thiếu block/lot...)
    truoc = len(out)
    out = out.dropna(subset=["ma_quan", "khu_vuc", "so_khoi", "so_lo",
                             "dia_chi", "gia_ban_usd", "ngay_ban"])
    tk["bo_thieu_truong"] = truoc - len(out)
    out = out.assign(
        gia_ban_usd=out["gia_ban_usd"].astype("int64"),
        ngay_ban=pd.to_datetime(out["ngay_ban"]),
    )

    # 2. Giao dịch không qua thị trường (giá 0 hoặc quá thấp: thừa kế, tặng cho, chuyển nhượng nội bộ)
    truoc = len(out)
    out = out[out["gia_ban_usd"] >= MIN_GIA_USD]
    tk["bo_phi_thi_truong"] = truoc - len(out)

    # 3. Loại trùng: cùng thửa (quận-block-lot) + căn hộ + ngày bán + giá
    out = out.assign(ma_bbl=(out["ma_quan"].astype("int64").astype(str) + "-"
                             + out["so_khoi"].astype("int64").astype(str) + "-"
                             + out["so_lo"].astype("int64").astype(str)))
    truoc = len(out)
    out = out.drop_duplicates(subset=["ma_bbl", "so_can_ho", "ngay_ban", "gia_ban_usd"], keep="first")
    tk["bo_trung_lap"] = truoc - len(out)

    # 4. Diện tích dùng để tính giá/m²: ưu tiên diện tích sàn, đất trống thì dùng diện tích đất
    out["dien_tich_tinh_gia_m2"] = out["tong_dien_tich_san_m2"].fillna(out["dien_tich_dat_m2"])
    dt = out["dien_tich_tinh_gia_m2"]
    truoc = len(out)
    hop_le = (
        out["gia_ban_usd"].le(MAX_GIA_USD)
        & (dt.isna() | dt.between(MIN_DIEN_TICH_M2, MAX_DIEN_TICH_M2))
    )
    out = out[hop_le].copy()
    tk["bo_ngoai_nguong"] = truoc - len(out)

    # 5. Giá/m² bất thường theo từng nhóm công trình (IQR trên log10); dòng không có diện tích thì giữ nguyên
    out["gia_moi_m2_usd"] = (out["gia_ban_usd"] / out["dien_tich_tinh_gia_m2"]).round(2)
    truoc = len(out)
    if len(out):
        log_gia = np.log10(out["gia_moi_m2_usd"])
        nhom = log_gia.groupby(out["ma_nhom_cong_trinh"].fillna("KHAC"))
        q1 = nhom.transform(lambda s: s.quantile(0.25))
        q3 = nhom.transform(lambda s: s.quantile(0.75))
        iqr = q3 - q1
        bat_thuong = (nhom.transform("count") >= IQR_MIN_NHOM) & (
            (log_gia < q1 - IQR_K * iqr) | (log_gia > q3 + IQR_K * iqr)
        )
        out = out[~bat_thuong].copy()
    tk["bo_bat_thuong_iqr"] = truoc - len(out)

    # 6. Trường dẫn xuất và Việt hóa giá trị
    out["ten_quan"] = out["ma_quan"].map(BOROUGH_NAMES)
    out["ten_nhom_cong_trinh"] = out["ma_nhom_cong_trinh"].map(building_category_vi)
    out["nhom_su_dung"] = out["ma_nhom_cong_trinh"].map(usage_group)
    out["thang_ban"] = out["ngay_ban"].dt.strftime("%Y-%m")
    out["ds"] = ds
    for c in COT_SO_NGUYEN:
        out[c] = out[c].astype("Int64")

    out = out[[c for c in COT_DAU_RA if c in out.columns]].reset_index(drop=True)
    tk["so_dong_dau_ra"] = len(out)
    tk["giu_nhung_khong_co_dien_tich"] = int(out["dien_tich_tinh_gia_m2"].isna().sum())
    tk["chua_phan_loai_nhom_cong_trinh"] = int((out["ten_nhom_cong_trinh"] == "Chưa phân loại").sum())
    return out, tk


# ============================================================
# I/O với MinIO
# ============================================================
_DUOI_HOP_LE = (".xlsx", ".xlsm", ".xls", ".csv")


def transform_to_silver(ds: str, bucket: str) -> str:
    """Đọc mọi file trong bronze/ds=<ds>/, làm sạch, ghi Parquet + thống kê vào silver/ds=<ds>/."""
    
    # SỬA LỖI 3: Import từ utils.s3_client thay vì bronze.bronze_ingest
    from utils.s3_client import get_s3_client

    s3 = get_s3_client()
    prefix = f"bronze/ds={ds}/"
    keys = [
        obj["Key"]
        for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix)
        for obj in page.get("Contents", [])
        if obj["Key"].lower().endswith(_DUOI_HOP_LE)
        and not os.path.basename(obj["Key"]).startswith(("~$", "."))
    ]
    if not keys:
        raise FileNotFoundError(f"Không có file Excel/CSV nào trong s3://{bucket}/{prefix}")

    raw = pd.concat(
        [doc_du_lieu_tho(os.path.basename(k), s3.get_object(Bucket=bucket, Key=k)["Body"].read())
         for k in keys],
        ignore_index=True,
    )
    sach, tk = clean_dataframe(raw, ds)
    logger.info("Silver ds=%s: %s", ds, tk)
    if sach.empty:
        raise ValueError(f"Silver rỗng sau khi làm sạch, thống kê={tk}")

    buf = io.BytesIO()
    sach.to_parquet(buf, index=False)
    key_out = f"silver/ds={ds}/giao_dich.parquet"
    s3.put_object(Bucket=bucket, Key=key_out, Body=buf.getvalue())
    s3.put_object(
        Bucket=bucket, Key=f"silver/ds={ds}/_thong_ke.json",
        Body=json.dumps(tk, ensure_ascii=False, indent=2).encode("utf-8"),
    )
    return f"s3://{bucket}/{key_out}"