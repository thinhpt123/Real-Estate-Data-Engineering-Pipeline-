import io

import pandas as pd
import pytest

from silver.transform import clean_dataframe, doc_du_lieu_tho

HEADER = [
    "BOROUGH", "NEIGHBORHOOD", "BUILDING CLASS CATEGORY", "TAX CLASS AT PRESENT", "BLOCK", "LOT",
    "EASEMENT", "BUILDING CLASS AT PRESENT", "ADDRESS", "APARTMENT NUMBER", "ZIP CODE",
    "RESIDENTIAL\nUNITS", "COMMERCIAL UNITS", "TOTAL UNITS", "LAND SQUARE FEET", "GROSS SQUARE FEET",
    "YEAR BUILT", "TAX CLASS AT TIME OF SALE", "BUILDING CLASS AT TIME OF SALE", "SALE PRICE", "SALE DATE",
]
TITLE = [
    ["Bronx Rolling Sales. All Sales From October 2025 - September 2026"],
    ["For sales prior to the Final Roll, Neighborhood Name and Descriptive Data reflect the most recent Final Roll."],
    ["Building Class Category is based on Building Class at Time of Sale."],
    ["Note: Condominium and cooperative sales are on the unit level and understood to have a count of one."],
]
ROWS = [
    # 0. bình thường
    [2, "BATHGATE", "01 ONE FAMILY DWELLINGS", "1", 2917, 15, None, "A1", "1848 WASHINGTON AVE", None, 10457,
     1, 0, 1, 2943, 2128, 1920, "1", "A1", 450000, "2025-11-03"],
    # 1. trùng dòng 0 (khác cách viết địa chỉ)
    [2, "BATHGATE", "01 ONE FAMILY DWELLINGS", "1", 2917, 15, None, "A1", "1848 WASHINGTON AVENUE", None, 10457,
     1, 0, 1, 2943, 2128, 1920, "1", "A1", 450000, "2025-11-03"],
    # 2. giá 0 -> không qua thị trường
    [2, "BATHGATE", "02 TWO FAMILY DWELLINGS", "1", 2912, 154, None, "B1", "513 EAST 171 STREET", None, 10457,
     2, 0, 2, 2000, 2400, 1993, "1", "B1", 0, "2025-12-01"],
    # 3. đất trống: sàn = 0, năm = 0 -> dùng diện tích đất
    [2, "BATHGATE", "05 TAX CLASS 1 VACANT LAND", "1B", 3043, 10, None, "V0", "484 EAST 178 STREET", None, 10457,
     0, 0, 0, 40104, 0, 0, "1", "V0", 900000, "2026-01-15"],
    # 4. condo, căn hộ nằm trong địa chỉ, không có diện tích đất
    [2, "BATHGATE", "13 CONDOS - ELEVATOR APARTMENTS", "2", 3052, 1001, None, "R4", "463 EAST 178TH STREET- 25", None,
     10457, 1, 0, 1, 0, 850, 2005, "2", "R4", 300000, "2026-02-02"],
    # 5. giá "$ -" -> thiếu
    [2, "BATHGATE", "01 ONE FAMILY DWELLINGS", "1", 3045, 15, None, "A1", "2058 BATHGATE AVENUE", None, 10457,
     1, 0, 1, 1173, 1516, 1910, "1", "A1", "$ -", "2026-02-10"],
    # 6. diện tích sàn 5 sq ft -> ngoài ngưỡng
    [2, "BATHGATE", "01 ONE FAMILY DWELLINGS", "1", 3000, 1, None, "A1", "1 TEST STREET", None, 10457,
     1, 0, 1, 100, 5, 1900, "1", "A1", 400000, "2026-03-01"],
]


def _xlsx_bytes(rows=ROWS):
    buf = io.BytesIO()
    pd.DataFrame(TITLE + [HEADER] + rows).to_excel(buf, header=False, index=False)
    return buf.getvalue()


def test_doc_excel_tim_dung_dong_header():
    raw = doc_du_lieu_tho("bronx.xlsx", _xlsx_bytes())
    assert len(raw) == len(ROWS)
    assert "RESIDENTIAL UNITS" in raw.columns        # xuống dòng trong tên cột đã được gộp
    assert "SALE PRICE" in raw.columns and (raw["tep_nguon"] == "bronx.xlsx").all()


def test_doc_csv_co_dong_tieu_de():
    buf = io.StringIO()
    pd.DataFrame(ROWS, columns=HEADER).to_csv(buf, index=False)
    csv = "\n".join([t[0] for t in TITLE]) + "\n" + buf.getvalue()
    raw = doc_du_lieu_tho("bronx.csv", csv.encode("utf-8"))
    assert len(raw) == len(ROWS)


def test_clean_dataframe_dem_dong_va_gia_tri():
    out, tk = clean_dataframe(doc_du_lieu_tho("bronx.xlsx", _xlsx_bytes()), ds="2026-11-01")

    assert tk["so_dong_dau_vao"] == 7
    assert tk["bo_thieu_truong"] == 1          # "$ -"
    assert tk["bo_phi_thi_truong"] == 1        # giá 0
    assert tk["bo_trung_lap"] == 1
    assert tk["bo_ngoai_nguong"] == 1          # sàn 5 sq ft
    assert tk["so_dong_dau_ra"] == 3 and len(out) == 3

    r0 = out[out["ma_bbl"] == "2-2917-15"].iloc[0]
    assert r0["ten_quan"] == "Bronx" and r0["khu_vuc"] == "BATHGATE"
    assert r0["dia_chi"] == "1848 WASHINGTON AVENUE"
    assert r0["ten_nhom_cong_trinh"] == "Nhà ở một gia đình" and r0["nhom_su_dung"] == "Nhà ở"
    assert r0["tong_dien_tich_san_m2"] == pytest.approx(2128 * 0.09290304, abs=0.01)
    assert r0["gia_moi_m2_usd"] == pytest.approx(450000 / r0["dien_tich_tinh_gia_m2"], abs=0.01)
    assert r0["thang_ban"] == "2025-11" and r0["ma_buu_chinh"] == "10457"

    dat = out[out["ma_bbl"] == "2-3043-10"].iloc[0]          # đất trống dùng diện tích đất
    assert dat["dien_tich_tinh_gia_m2"] == dat["dien_tich_dat_m2"] > 3000
    assert pd.isna(dat["nam_xay_dung"]) and dat["dia_chi"] == "484 EAST 178TH STREET"

    condo = out[out["ma_bbl"] == "2-3052-1001"].iloc[0]      # căn hộ tách khỏi địa chỉ
    assert condo["so_can_ho"] == "25" and condo["dia_chi"] == "463 EAST 178TH STREET"
    assert pd.isna(condo["dien_tich_dat_m2"])

    assert (out["ds"] == "2026-11-01").all()


def test_thieu_cot_gia_ban_bao_loi_ro_rang():
    ban = pd.DataFrame(TITLE + [HEADER[:19]] + [r[:19] for r in ROWS])
    buf = io.BytesIO()
    ban.to_excel(buf, header=False, index=False)
    raw = doc_du_lieu_tho("bronx.xlsx", buf.getvalue())
    with pytest.raises(ValueError, match="SALE PRICE"):
        clean_dataframe(raw, ds="2026-11-01")