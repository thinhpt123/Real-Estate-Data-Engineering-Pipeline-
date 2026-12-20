"""Test nạp Postgres.

- test_chuan_bi_csv_*: chạy luôn, không cần DB.
- test_nap_*: cần Postgres thật, chỉ chạy khi đặt RUN_PG_TESTS=1 (và các biến POSTGRES_*).
  Mỗi test chạy trong transaction rồi ROLLBACK nên không để lại dữ liệu/bảng trong DB.
"""
import csv
import io
import os

import pandas as pd
import pytest

from src.load.load_postgres import BANG, COT_BANG, chuan_bi_csv, nap_vao_postgres


def mau_df(ds="2026-11-01") -> pd.DataFrame:
    dong = [
        # (bbl, căn hộ, ngày, giá, khu vực)
        ("9-999999-1", None, "2026-01-15", 450000, "BATHGATE"),
        ("9-999999-2", "4B", "2026-02-02", 300000, 'CO-OP CITY, "NORTH"'),   # có dấu phẩy và nháy kép
        ("9-999999-3", None, "2026-03-01", 900000, "MORRIS PARK/VAN NEST"),
    ]
    df = pd.DataFrame({
        "ma_bbl": [d[0] for d in dong],
        "ma_quan": 2, "ten_quan": "Bronx", "khu_vuc": [d[4] for d in dong],
        "ma_nhom_cong_trinh": "01", "ten_nhom_cong_trinh": "Nhà ở một gia đình", "nhom_su_dung": "Nhà ở",
        "so_khoi": 999999, "so_lo": [1, 2, 3], "dia_chi": "1848 WASHINGTON AVENUE",
        "so_can_ho": [d[1] for d in dong], "ma_buu_chinh": "10457",
        "nhom_thue_hien_tai": "1", "nhom_thue_luc_ban": "1",
        "loai_cong_trinh_hien_tai": "A1", "loai_cong_trinh_luc_ban": "A1",
        "so_don_vi_o": 1, "so_don_vi_thuong_mai": 0, "tong_so_don_vi": 1,
        "dien_tich_dat_m2": [273.41, None, 3725.8], "tong_dien_tich_san_m2": [197.7, 79.0, None],
        "dien_tich_tinh_gia_m2": [197.7, 79.0, 3725.8],
        "nam_xay_dung": pd.array([1920, None, None], dtype="Int64"),
        "gia_ban_usd": [d[3] for d in dong], "gia_moi_m2_usd": [2276.19, 3797.47, 241.57],
        "ngay_ban": pd.to_datetime([d[2] for d in dong]),
        "thang_ban": ["2026-01", "2026-02", "2026-03"],
        "tep_nguon": "bronx.xlsx", "ds": ds,
    })
    for c in ("so_khoi", "so_lo", "ma_quan", "so_don_vi_o", "so_don_vi_thuong_mai", "tong_so_don_vi"):
        df[c] = df[c].astype("Int64")
    return df


# ---------------- không cần DB ----------------
def test_chuan_bi_csv_thu_tu_cot_null_va_dau_phay():
    rows = list(csv.reader(chuan_bi_csv(mau_df())))
    assert len(rows) == 3 and all(len(r) == len(COT_BANG) for r in rows)

    r = dict(zip(COT_BANG, rows[0]))
    assert r["so_can_ho"] == "" and r["nam_xay_dung"] == "1920"       # thiếu -> ô trống (NULL)
    assert r["ngay_ban"] == "2026-01-15" and r["ds"] == "2026-11-01"
    assert dict(zip(COT_BANG, rows[1]))["khu_vuc"] == 'CO-OP CITY, "NORTH"'   # CSV bọc đúng
    assert dict(zip(COT_BANG, rows[1]))["dien_tich_dat_m2"] == ""


def test_chuan_bi_csv_thieu_cot_bao_loi():
    with pytest.raises(ValueError, match="gia_ban_usd"):
        chuan_bi_csv(mau_df().drop(columns=["gia_ban_usd"]))


# ---------------- cần Postgres thật ----------------
pg = pytest.mark.skipif(os.getenv("RUN_PG_TESTS") != "1", reason="đặt RUN_PG_TESTS=1 để chạy test Postgres")


@pytest.fixture
def conn():
    from src.utils.pg_client import get_pg_conn
    c = get_pg_conn()
    yield c
    c.rollback()         # huỷ mọi thứ test đã làm (kể cả CREATE TABLE nếu bảng chưa có)
    c.close()


def _dem(conn):
    with conn.cursor() as cur:
        cur.execute(f"SELECT count(*) FROM {BANG} WHERE ma_bbl LIKE '9-999999-%'")
        return cur.fetchone()[0]


@pg
def test_nap_lan_dau_them_moi(conn):
    tk = nap_vao_postgres(mau_df(), conn)
    assert tk["them_moi"] == 3 and tk["cap_nhat"] == 0 and _dem(conn) == 3


@pg
def test_nap_lai_khong_bi_trung(conn):
    nap_vao_postgres(mau_df(), conn)
    tk = nap_vao_postgres(mau_df(), conn)             # chạy lại cùng dữ liệu
    assert tk["them_moi"] == 0 and tk["cap_nhat"] == 3 and _dem(conn) == 3


@pg
def test_nap_ds_khac_van_khong_bi_trung_va_cap_nhat_ds(conn):
    nap_vao_postgres(mau_df("2026-11-01"), conn)
    nap_vao_postgres(mau_df("2026-11-02"), conn)      # file tĩnh, ngày chạy khác
    assert _dem(conn) == 3
    with conn.cursor() as cur:
        cur.execute(f"SELECT DISTINCT ds::text FROM {BANG} WHERE ma_bbl LIKE '9-999999-%'")
        assert cur.fetchall() == [("2026-11-02",)]


@pg
def test_dong_khong_co_can_ho_van_bi_coi_la_trung(conn):
    df = mau_df()
    nap_vao_postgres(df, conn)
    nap_vao_postgres(pd.concat([df, df.iloc[[0]]], ignore_index=True), conn)   # lặp ngay trong lô
    assert _dem(conn) == 3


@pg
def test_gia_tri_ghi_dung(conn):
    nap_vao_postgres(mau_df(), conn)
    with conn.cursor() as cur:
        cur.execute(f"""SELECT so_can_ho, khu_vuc, nam_xay_dung, ngay_ban::text, dien_tich_dat_m2::float8
                        FROM {BANG} WHERE ma_bbl IN ('9-999999-1', '9-999999-2') ORDER BY ma_bbl""")
        a, b = cur.fetchall()
    assert a == (None, "BATHGATE", 1920, "2026-01-15", 273.41)
    assert b == ("4B", 'CO-OP CITY, "NORTH"', None, "2026-02-02", None)