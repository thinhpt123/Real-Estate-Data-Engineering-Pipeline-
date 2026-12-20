from datetime import date

import pytest

from silver.clean import (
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


# ---------------- Ngày 5: giá ----------------
@pytest.mark.parametrize("raw, expected", [
    ("$1,200,000", 1_200_000),
    ("1,200,000", 1_200_000),
    ("1200000", 1_200_000),
    ("1200000.0", 1_200_000),
    (1_500_000.0, 1_500_000),
    (450000, 450_000),
    ("  $ 450,000 ", 450_000),
    (0, 0),
    ("0", 0),
])
def test_parse_price_ok(raw, expected):
    assert parse_price_usd(raw) == expected


@pytest.mark.parametrize("raw", ["$ -", "-", "", "  ", None, float("nan"), "abc", -5, "(500)"])
def test_parse_price_none(raw):
    assert parse_price_usd(raw) is None


# ---------------- Ngày 5: diện tích ----------------
@pytest.mark.parametrize("raw, expected", [
    ("2,943", 2943.0), (2943, 2943.0), ("1,516.5", 1516.5), ("995", 995.0),
])
def test_parse_area_sqft_ok(raw, expected):
    assert parse_area_sqft(raw) == expected


@pytest.mark.parametrize("raw", [0, "0", "-", "", None, float("nan"), "n/a", -10])
def test_parse_area_sqft_none(raw):
    assert parse_area_sqft(raw) is None     # 0 nghĩa là "không áp dụng" (vd đất trống, condo)


def test_sqft_to_m2():
    assert sqft_to_m2(1000) == pytest.approx(92.9, abs=0.01)
    assert sqft_to_m2(None) is None
    assert sqft_to_m2(float("nan")) is None


@pytest.mark.parametrize("raw, expected", [("12", 12), (12.0, 12), ("12.0", 12), (0, 0), ("1,001", 1001)])
def test_parse_int_ok(raw, expected):
    assert parse_int(raw) == expected


@pytest.mark.parametrize("raw", [None, "", "-", "abc", -1])
def test_parse_int_none(raw):
    assert parse_int(raw) is None


@pytest.mark.parametrize("raw, expected", [
    (1920, 1920), ("1920", 1920), ("1920.0", 1920), (0, None), ("0", None),
    (1500, None), (3000, None), (None, None),
])
def test_parse_year_built(raw, expected):
    assert parse_year_built(raw) == expected


@pytest.mark.parametrize("raw, expected", [
    (10457, "10457"), ("10457", "10457"), ("10457.0", "10457"), ("10457-1234", "10457"),
    ("1001", "01001"), (0, None), ("0", None), (None, None), ("abc", None),
])
def test_parse_zip(raw, expected):
    assert parse_zip(raw) == expected


@pytest.mark.parametrize("raw, expected", [
    ("2025-11-03", date(2025, 11, 3)),
    ("2025-11-03 00:00:00", date(2025, 11, 3)),
    ("11/03/2025", date(2025, 11, 3)),
    ("45933", date(2025, 10, 3)),           # serial Excel
    (date(2026, 1, 15), date(2026, 1, 15)),
    ("", None), (None, None), ("not a date", None), ("1900-01-01", None),
])
def test_parse_sale_date(raw, expected):
    assert parse_sale_date(raw) == expected


@pytest.mark.parametrize("raw, expected", [
    ("1", "1"), (1, "1"), ("1.0", "1"), ("2a", "2A"), (" a1 ", "A1"), ("CO", "CO"), (None, None), ("", None),
])
def test_normalize_code(raw, expected):
    assert normalize_code(raw) == expected


# ---------------- Ngày 6: quận, khu vực ----------------
@pytest.mark.parametrize("raw, expected", [
    (2, 2), ("2", 2), ("2.0", 2), ("Bronx", 2), (" the bronx ", 2), ("STATEN ISLAND", 5), (9, None), (None, None),
])
def test_parse_borough_code(raw, expected):
    assert parse_borough_code(raw) == expected


@pytest.mark.parametrize("raw, expected", [
    ("BATHGATE", "BATHGATE"),
    (" bedford park / norwood ", "BEDFORD PARK/NORWOOD"),
    ("CO-OP  CITY", "CO-OP CITY"),
    (None, None), ("", None),
])
def test_normalize_neighborhood(raw, expected):
    assert normalize_neighborhood(raw) == expected


# ---------------- Ngày 6: địa chỉ ----------------
@pytest.mark.parametrize("raw, expected", [
    ("1848 WASHINGTON AVE", "1848 WASHINGTON AVENUE"),
    ("1848 Washington Avenue", "1848 WASHINGTON AVENUE"),
    ("2092 WEBSTER AVE.", "2092 WEBSTER AVENUE"),
    ("  2032  BATHGATE   AVE ", "2032 BATHGATE AVENUE"),
    ("513 EAST 171 STREET", "513 EAST 171ST STREET"),
    ("463 EAST 178TH STREET", "463 EAST 178TH STREET"),
    ("4533 3 AVENUE", "4533 3RD AVENUE"),
    ("100 E 170 ST", "100 EAST 170TH STREET"),
    ("1497 CROTONA PLACE", "1497 CROTONA PLACE"),
    ("1497 CROTONA PL", "1497 CROTONA PLACE"),
    ("123 EAST 112 STREET, 4B", "123 EAST 112TH STREET"),
    ("463 EAST 178TH STREET- 25", "463 EAST 178TH STREET"),
    (None, None), ("", None), ("-", None),
])
def test_normalize_address(raw, expected):
    assert normalize_address(raw) == expected


def test_same_address_different_spelling_matches():
    assert normalize_address("2064 BATHGATE AVE") == normalize_address("2064 Bathgate Avenue.")


@pytest.mark.parametrize("raw, expected", [
    ("123 EAST 112 STREET, 4B", "4B"),
    ("463 EAST 178TH STREET- 25", "25"),
    ("1848 WASHINGTON AVE", None),
    (None, None),
])
def test_extract_unit_from_address(raw, expected):
    assert extract_unit_from_address(raw) == expected


@pytest.mark.parametrize("raw, expected", [
    ("APT 2A", "2A"), ("#2a", "2A"), ("2 A", "2A"), (12.0, "12"), ("PH 1", "PH1"),
    ("-", None), (None, None), ("", None),
])
def test_normalize_unit(raw, expected):
    assert normalize_unit(raw) == expected


# ---------------- Ngày 6: loại hình công trình ----------------
@pytest.mark.parametrize("raw, code", [
    ("01 ONE FAMILY DWELLINGS", "01"),
    ("05 TAX CLASS 1 VACANT LAND", "05"),
    ("07 RENTALS - WALKUP APARTMENTS", "07"),
    ("10 COOPS - ELEVATOR APARTMENTS", "10"),
    ("11A CONDO-RENTALS", "11A"),
    ("13 CONDOS - ELEVATOR APARTMENTS", "13"),
    ("  22 store buildings", "22"),
    (None, None), ("", None), ("ONE FAMILY", None),
])
def test_building_category_code(raw, code):
    assert building_category_code(raw) == code


def test_building_category_vi_and_group():
    assert building_category_vi("01") == "Nhà ở một gia đình"
    assert building_category_vi("10") == "Chung cư co-op, có thang máy"
    assert building_category_vi("99") == "Chưa phân loại"
    assert building_category_vi(None) is None
    assert usage_group("01") == "Nhà ở"
    assert usage_group("17") == "Nhà ở"
    assert usage_group("22") == "Phi nhà ở"
    assert usage_group(None) is None