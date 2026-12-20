
import math
import numbers
import re
import unicodedata
from datetime import date, datetime, timedelta
from typing import Optional

SQFT_TO_M2 = 0.09290304

_NULL_TOKENS = {"", "-", "--", "–", "—", "n/a", "na", "nan", "null", "none", "nat"}


# ============================================================
# Tiện ích chung
# ============================================================
def _is_null(value) -> bool:
    if value is None:
        return True
    try:
        if value != value:          # NaN / NaT
            return True
    except (TypeError, ValueError):
        pass
    if isinstance(value, str):
        return value.strip().lower() in _NULL_TOKENS
    return False


def _to_float(value) -> Optional[float]:
    if _is_null(value) or isinstance(value, bool):
        return None
    if isinstance(value, numbers.Real):
        x = float(value)
        return x if math.isfinite(x) else None
    s = str(value).strip().replace("$", "").replace(",", "").replace(" ", "")
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    if s.lower() in _NULL_TOKENS:
        return None
    if not re.fullmatch(r"-?\d+(\.\d+)?", s):
        return None
    x = float(s)
    return -x if neg else x

def parse_price_usd(value) -> Optional[int]:
    x = _to_float(value)
    if x is None or x < 0:
        return None
    return int(round(x))


def parse_area_sqft(value) -> Optional[float]:
    """Diện tích dạng sq ft. Giá trị 0 hoặc trống nghĩa là 'không áp dụng' -> None."""
    x = _to_float(value)
    if x is None or x <= 0:
        return None
    return round(x, 2)


def sqft_to_m2(sqft) -> Optional[float]:
    if sqft is None or sqft != sqft:
        return None
    return round(float(sqft) * SQFT_TO_M2, 2)


def parse_int(value) -> Optional[int]:
    """Số nguyên không âm (block, lot, số đơn vị...). '12.0' -> 12."""
    x = _to_float(value)
    if x is None or x < 0:
        return None
    return int(round(x))


def parse_year_built(value, min_year: int = 1800, max_year: int = 2100) -> Optional[int]:
    """Năm xây dựng. 0 (= không rõ) hoặc ngoài khoảng hợp lý -> None."""
    n = parse_int(value)
    if n is None or n == 0 or not (min_year <= n <= max_year):
        return None
    return n


def parse_zip(value) -> Optional[str]:
    """Mã bưu chính 5 chữ số. 10457 / '10457.0' / '10457-1234' -> '10457'; 0 -> None."""
    if _is_null(value):
        return None
    m = re.fullmatch(r"(\d{1,5})(?:\.0+)?(?:-\d{4})?", str(value).strip())
    if not m:
        return None
    z = m.group(1).zfill(5)
    return None if z == "00000" else z


_DATE_FORMATS = (
    "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d",
    "%m/%d/%Y", "%m/%d/%y", "%Y/%m/%d",
)


def parse_sale_date(value) -> Optional[date]:
    """Ngày bán. Nhận datetime, chuỗi ISO, 'MM/DD/YYYY' (kiểu Mỹ) hoặc số serial của Excel."""
    if _is_null(value):
        return None
    if isinstance(value, datetime):
        d = value.date()
    elif isinstance(value, date):
        d = value
    else:
        s = str(value).strip()
        d = None
        if re.fullmatch(r"\d+(\.\d+)?", s):                     # serial Excel, vd 45933
            x = float(s)
            if 20000 < x < 80000:
                d = (datetime(1899, 12, 30) + timedelta(days=x)).date()
        else:
            for fmt in _DATE_FORMATS:
                try:
                    d = datetime.strptime(s, fmt).date()
                    break
                except ValueError:
                    continue
    return d if d and 2000 <= d.year <= 2100 else None


def normalize_code(value) -> Optional[str]:
    """Mã ngắn như nhóm thuế ('1', '2A') hoặc loại công trình ('A1', 'CO'): trim + viết hoa."""
    if _is_null(value):
        return None
    s = str(value).strip().upper()
    if re.fullmatch(r"\d+\.0+", s):          # Excel đọc 1 thành '1.0'
        s = s.split(".")[0]
    return s or None


# ============================================================
# NGÀY 6: quận, khu vực, địa chỉ, loại hình công trình
# ============================================================
BOROUGH_NAMES = {1: "Manhattan", 2: "Bronx", 3: "Brooklyn", 4: "Queens", 5: "Staten Island"}
_BOROUGH_BY_NAME = {
    "MANHATTAN": 1, "BRONX": 2, "THE BRONX": 2, "BROOKLYN": 3, "QUEENS": 4, "STATEN ISLAND": 5,
}


def parse_borough_code(value) -> Optional[int]:
    """2 / '2' / 'Bronx' -> 2 (1 Manhattan, 2 Bronx, 3 Brooklyn, 4 Queens, 5 Staten Island)."""
    n = parse_int(value)
    if n in BOROUGH_NAMES:
        return n
    if isinstance(value, str):
        return _BOROUGH_BY_NAME.get(re.sub(r"\s+", " ", value.strip().upper()))
    return None


def normalize_neighborhood(value) -> Optional[str]:
    """' bedford park / norwood ' -> 'BEDFORD PARK/NORWOOD'."""
    if _is_null(value):
        return None
    s = unicodedata.normalize("NFKC", str(value)).upper()
    s = re.sub(r"\s*/\s*", "/", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s or None


# Tên Việt hóa của 'BUILDING CLASS CATEGORY', tra theo mã 2 chữ số (bền hơn tra theo tên tiếng Anh)
BUILDING_CATEGORY_VI = {
    "01": "Nhà ở một gia đình",
    "02": "Nhà ở hai gia đình",
    "03": "Nhà ở ba gia đình",
    "04": "Căn hộ condo thuộc nhóm thuế 1",
    "05": "Đất trống thuộc nhóm thuế 1",
    "06": "Bất động sản nhóm thuế 1 khác",
    "07": "Chung cư cho thuê, không thang máy",
    "08": "Chung cư cho thuê, có thang máy",
    "09": "Chung cư co-op, không thang máy",
    "10": "Chung cư co-op, có thang máy",
    "11": "Lô thanh toán condo đặc biệt",
    "11A": "Condo cho thuê",
    "12": "Condo không thang máy",
    "13": "Condo có thang máy",
    "14": "Nhà cho thuê 4–10 căn",
    "15": "Condo 2–10 căn ở",
    "16": "Condo 2–10 căn kèm đơn vị thương mại",
    "17": "Condo co-op",
    "18": "Tiện ích công cộng (nhóm thuế 3)",
    "21": "Tòa nhà văn phòng",
    "22": "Tòa nhà cửa hàng",
    "23": "Tòa nhà loft",
    "24": "Cơ sở tiện ích (nhóm thuế 4)",
    "25": "Khách sạn cao cấp",
    "26": "Khách sạn khác",
    "27": "Nhà máy",
    "28": "Condo thương mại",
    "29": "Gara thương mại",
    "30": "Nhà kho",
    "31": "Đất trống thương mại",
    "32": "Bệnh viện và cơ sở y tế",
    "33": "Cơ sở giáo dục",
    "34": "Nhà hát",
    "35": "Cơ sở văn hóa, công cộng trong nhà",
    "36": "Cơ sở giải trí ngoài trời",
    "37": "Cơ sở tôn giáo",
    "38": "Trại, nhà dưỡng lão và cơ sở xã hội",
    "39": "Cơ sở giao thông",
    "40": "Cơ sở chính phủ",
    "41": "Bất động sản nhóm thuế 4 khác",
    "42": "Condo văn hóa, y tế, giáo dục",
    "43": "Condo văn phòng",
    "44": "Condo bãi đỗ xe",
    "45": "Condo khách sạn",
    "46": "Condo cửa hàng",
    "47": "Condo thương mại, tạp",
}
UNCLASSIFIED_VI = "Chưa phân loại"
_CATEGORY_RE = re.compile(r"^\s*(\d{2}[A-Z]?)\b", re.I)


def building_category_code(value) -> Optional[str]:
    """'01 ONE FAMILY DWELLINGS' -> '01' | '11A CONDO-RENTALS' -> '11A'."""
    if _is_null(value):
        return None
    m = _CATEGORY_RE.match(str(value))
    return m.group(1).upper() if m else None


def building_category_vi(code: Optional[str]) -> Optional[str]:
    if code is None:
        return None
    return BUILDING_CATEGORY_VI.get(code, UNCLASSIFIED_VI)


def usage_group(code: Optional[str]) -> Optional[str]:
    """Mã 01–17 là nhà ở (kể cả đất ở/condo/co-op); từ 18 trở lên là phi nhà ở."""
    if code is None:
        return None
    return "Nhà ở" if int(code[:2]) <= 17 else "Phi nhà ở"


# ---------------- địa chỉ ----------------
_SUFFIX = {
    "AVE": "AVENUE", "AV": "AVENUE", "ST": "STREET", "STR": "STREET", "PL": "PLACE",
    "RD": "ROAD", "BLVD": "BOULEVARD", "DR": "DRIVE", "LN": "LANE", "CT": "COURT",
    "PKWY": "PARKWAY", "TER": "TERRACE", "TERR": "TERRACE",
}
_DIRECTIONS = {"E": "EAST", "W": "WEST", "N": "NORTH", "S": "SOUTH"}
_STREET_TYPES = ("STREET", "AVENUE", "PLACE", "ROAD", "DRIVE", "TERRACE",
                 "BOULEVARD", "LANE", "COURT", "PARKWAY")
_ORDINAL_RE = re.compile(r"(?<=\s)(\d+)(?=\s(?:" + "|".join(_STREET_TYPES) + r")\b)")
_UNIT_AFTER_STREET = re.compile(
    r"^(.*\b(?:ST|STREET|AVE|AVENUE|AV|PL|PLACE|RD|ROAD|BLVD|DR|DRIVE|LN|LANE|CT|COURT"
    r"|PKWY|PARKWAY|TER|TERRACE)\.?)\s*-\s*(\S+)$",
    re.I,
)


def _ordinal(n: int) -> str:
    if 10 <= n % 100 <= 20:
        suffix = "TH"
    else:
        suffix = {1: "ST", 2: "ND", 3: "RD"}.get(n % 10, "TH")
    return f"{n}{suffix}"


def _split_unit(raw: str):
    """'463 EAST 178TH STREET, 25' hoặc '...STREET- 25' -> (đường, căn hộ)."""
    s = raw.strip()
    if "," in s:
        street, unit = s.split(",", 1)
        return street.strip(), (unit.strip() or None)
    m = _UNIT_AFTER_STREET.match(s)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return s, None


def normalize_address(value) -> Optional[str]:
    """Đưa địa chỉ về một dạng viết duy nhất để so khớp/loại trùng.

    '2032 BATHGATE AVE.'      -> '2032 BATHGATE AVENUE'
    '513 EAST 171 STREET'     -> '513 EAST 171ST STREET'
    '4533 3 AVENUE'           -> '4533 3RD AVENUE'
    '100 E 170 ST'            -> '100 EAST 170TH STREET'
    '463 EAST 178TH STREET- 25' -> '463 EAST 178TH STREET'   (phần căn hộ tách riêng)
    """
    if _is_null(value):
        return None
    street, _ = _split_unit(unicodedata.normalize("NFKC", str(value)))
    s = re.sub(r"\s+", " ", street.upper().replace(".", "")).strip(" -")
    if not s:
        return None
    tokens = s.split(" ")
    if len(tokens) > 2 and tokens[1] in _DIRECTIONS and re.fullmatch(r"\d[\w-]*", tokens[0]):
        tokens[1] = _DIRECTIONS[tokens[1]]
    if len(tokens) > 1 and tokens[-1] in _SUFFIX:
        tokens[-1] = _SUFFIX[tokens[-1]]
    return _ORDINAL_RE.sub(lambda m: _ordinal(int(m.group(1))), " ".join(tokens))


def extract_unit_from_address(value) -> Optional[str]:
    """Phần căn hộ nằm lẫn trong địa chỉ: '463 EAST 178TH STREET, 25' -> '25'."""
    if _is_null(value):
        return None
    return _split_unit(unicodedata.normalize("NFKC", str(value)))[1]


def normalize_unit(value) -> Optional[str]:
    """'APT 2A' / '#2a' / '2 A' -> '2A' ; 12.0 -> '12'."""
    if _is_null(value):
        return None
    s = str(value).strip().upper()
    if re.fullmatch(r"\d+\.0+", s):
        s = s.split(".")[0]
    s = re.sub(r"^(APARTMENT|APT|UNIT|#)\.?\s*", "", s)
    s = re.sub(r"\s+", "", s).strip(".-")
    return s or None