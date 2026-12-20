-# Dự án 1: Data Pipeline Giá Đất / Bất Động Sản

> Kiến trúc: Medallion (Bronze / Silver / Gold) + MinIO + Postgres + dbt + Airflow + Metabase
> Thời gian: 14 ngày, mỗi ngày khoảng 3 tiếng (tổng ~42 giờ)
> Phạm vi: dùng dataset có sẵn (Kaggle, nhà đất Việt Nam), Postgres làm warehouse. Crawl dữ liệu mới là phần mở rộng sau.

---

## 1. Luồng dữ liệu

```
Nguồn (dataset)
   ↓  Airflow task: extract
BRONZE  (MinIO: s3://landprice/bronze/ds=YYYY-MM-DD/)    ← giữ nguyên dữ liệu gốc
   ↓  Airflow task: transform (Python/Polars)
SILVER  (MinIO: s3://landprice/silver/*.parquet)          ← đã làm sạch, đúng kiểu dữ liệu
   ↓  Airflow task: load
Postgres (schema raw / staging)
   ↓  dbt
GOLD    (star schema: fact + dimension)
   ↓
Metabase (dashboard)
```

## 2. Cấu trúc thư mục

```
land-price-pipeline/
├── dags/
│   └── land_price_dag.py
├── src/
│   ├── extract/        # đưa dữ liệu gốc vào Bronze
│   ├── transform/      # làm sạch Bronze → Silver
│   └── utils/          # kết nối MinIO, logging, config
├── dbt_project/
│   ├── models/
│   │   ├── staging/
│   │   └── marts/      # fact_listing, dim_location, dim_property_type, dim_date
│   └── tests/
├── tests/              # pytest cho các hàm làm sạch
├── docs/               # sơ đồ kiến trúc, ERD, ảnh dashboard
├── docker-compose.yml
├── Dockerfile.airflow
├── .env.example
└── README.md
```

## 3. Công nghệ cần ôn tập

| Công nghệ | Vai trò trong dự án | Nên ôn những gì |
|---|---|---|
| **Docker, Docker Compose** | Chạy toàn bộ hệ thống | image vs container, volume, network, `depends_on`, healthcheck, biến môi trường `.env` |
| **Apache Airflow** | Điều phối pipeline | DAG, task, operator, `@task`/TaskFlow, schedule, retry, `ds` (logical date), backfill, catchup |
| **MinIO (S3)** | Data lake | bucket, object, prefix, kết nối bằng `boto3`/`s3fs`, partition theo ngày |
| **Python, Polars** (hoặc pandas) | Làm sạch Bronze → Silver | đọc/ghi Parquet, regex xử lý chuỗi, ép kiểu, xử lý null, loại trùng |
| **Parquet** | Định dạng lưu Silver | columnar vs row, schema, nén, vì sao nhanh hơn CSV/JSON |
| **PostgreSQL** | Warehouse | schema, index, `COPY`, window function, `INSERT ... ON CONFLICT` |
| **dbt** | Transform Silver → Gold | source, model, ref, materialization (view/table/incremental), tests, docs, macro cơ bản |
| **Mô hình hóa dữ liệu** | Gold layer | star schema, fact vs dimension, grain, surrogate key, slowly changing dimension (khái niệm) |
| **Metabase** | Dashboard | kết nối DB, question, dashboard, filter |
| **Pytest** | Unit test hàm làm sạch | test hàm thuần, fixture |
| **Git, GitHub Actions** | Quản lý mã, CI | commit rõ ràng, `.gitignore`, workflow chạy lint/test |

### Khái niệm nên nắm để trả lời phỏng vấn

- Medallion architecture (bronze/silver/gold) và vì sao giữ dữ liệu raw
- ETL vs ELT
- Idempotency (chạy lại không bị trùng dữ liệu)
- Incremental load và backfill
- Data quality (dbt test, kiểm tra sau load)
- Star schema: fact, dimension, grain

## 4. Quyết định thiết kế (ghi vào README)

1. **Giữ Bronze:** để chạy lại phần làm sạch khi sửa logic mà không cần lấy lại dữ liệu.
2. **Partition theo ngày (`ds=YYYY-MM-DD`):** hỗ trợ incremental và backfill.
3. **Idempotent:** chạy lại một ngày thì ghi đè đúng partition của ngày đó.
4. **Silver dùng Parquet:** nhỏ, có schema, đọc nhanh.
5. **Gold là star schema:** `fact_listing` (giá, diện tích, giá/m²) nối với các dimension.

---

## 5. Timeline 14 ngày

### Tuần 1: Hạ tầng, Bronze, Silver

**Ngày 1: Chuẩn bị môi trường**
- [ ] Tạo repo, cấu trúc thư mục, `.gitignore`, `.env.example`
- [ ] Thêm MinIO và Postgres vào docker-compose, kiểm tra Airflow cũ vẫn chạy
- ✅ *Xong khi:* `docker compose up` chạy ổn, mở được giao diện Airflow và MinIO

**Ngày 2: Kết nối MinIO và chọn dữ liệu**
- [ ] Tạo bucket `landprice`, viết script ghi/đọc thử file bằng `boto3`
- [ ] Chọn dataset, tải về, khám phá nhanh (số dòng, các cột, loại dữ liệu bẩn)
- ✅ *Xong khi:* ghi/đọc được file vào MinIO từ container Airflow, có ghi chú danh sách lỗi dữ liệu

**Ngày 3: Bronze (ingest)**
- [ ] Viết hàm đưa dữ liệu gốc vào `bronze/ds=YYYY-MM-DD/`, không sửa gì
- [ ] Đảm bảo idempotent: chạy lại cùng ngày thì ghi đè đúng partition
- ✅ *Xong khi:* chạy hai lần liên tiếp, MinIO không bị nhân đôi file

**Ngày 4: DAG đầu tiên**
- [ ] Viết DAG với task extract, có retry, đặt lịch
- [ ] Làm quen `ds` (logical date), thử trigger tay và thử backfill
- ✅ *Xong khi:* trigger DAG từ giao diện, task xanh và dữ liệu vào Bronze

**Ngày 5: Silver, phần 1**
- [ ] Viết hàm làm sạch giá ("5,2 tỷ" → số) và diện tích
- [ ] Viết unit test (pytest) cho từng hàm ngay khi viết xong
- ✅ *Xong khi:* test pass cho các trường hợp giá/diện tích

**Ngày 6: Silver, phần 2**
- [ ] Chuẩn hóa địa chỉ (quận/phường), loại hình
- [ ] Loại trùng, loại giá hoặc diện tích bất thường
- [ ] Ghi kết quả ra Parquet vào `silver/`
- ✅ *Xong khi:* có file Silver sạch và test chạy qua

**Ngày 7: Ngày đệm**
- [ ] Bù phần đang dang dở, dọn code, commit gọn gàng
- [ ] Nếu đã kịp tiến độ thì nghỉ hoặc đọc trước tài liệu dbt

### Tuần 2: Warehouse, dbt, dashboard, README

**Ngày 8: Nối Silver vào Airflow**
- [ ] Thêm task transform vào DAG (extract → transform)
- [ ] Thêm kiểm tra cơ bản sau transform (số dòng, cột bắt buộc không null)
- ✅ *Xong khi:* DAG chạy từ nguồn đến Silver trong một lần trigger

**Ngày 9: Load vào Postgres**
- [ ] Tạo schema `raw`/`staging`, load Silver vào Postgres (`COPY` hoặc bulk insert)
- [ ] Đảm bảo load idempotent (xóa rồi nạp lại đúng phần ngày đó, hoặc upsert)
- ✅ *Xong khi:* dữ liệu nằm trong Postgres và chạy lại không bị trùng

**Ngày 10: dbt, staging**
- [ ] Khởi tạo dbt project, cấu hình kết nối, khai báo source
- [ ] Viết staging models
- ✅ *Xong khi:* `dbt run` chạy được cho tầng staging

**Ngày 11: dbt, star schema**
- [ ] Viết `dim_location`, `dim_property_type`, `dim_date`, `fact_listing`
- [ ] Thêm test: `not_null`, `unique`, `relationships`, `accepted_values`
- ✅ *Xong khi:* `dbt run` và `dbt test` đều pass

**Ngày 12: Airflow gọi dbt và dựng dashboard**
- [ ] Gọi `dbt run`/`dbt test` từ DAG
- [ ] Thêm Metabase, kết nối Postgres
- [ ] Dựng dashboard: giá/m² theo quận, xu hướng theo thời gian, phân bố theo loại hình
- ✅ *Xong khi:* trigger một lần thì dữ liệu đi hết pipeline và hiện lên dashboard

**Ngày 13: README và sơ đồ**
- [ ] Viết README: bài toán, sơ đồ kiến trúc, cách chạy bằng một lệnh, ảnh dashboard, quyết định thiết kế, hạn chế
- [ ] Vẽ sơ đồ kiến trúc và ERD, chạy `dbt docs generate` để lấy lineage
- ✅ *Xong khi:* README đủ các mục trên

**Ngày 14: Kiểm tra cuối và CI**
- [ ] Thêm GitHub Actions chạy lint và pytest
- [ ] Clone repo vào thư mục mới, chạy lại từ đầu theo README
- ✅ *Xong khi:* người lạ clone về và chạy được theo README

---

## 6. Mẹo giữ nhịp với 3 tiếng mỗi ngày

- Mỗi ngày chỉ một mục tiêu và một tiêu chí "xong", tránh dở dang rồi để sang hôm sau.
- Kết thúc mỗi buổi bằng một commit, kèm một dòng ghi chú "mai làm gì tiếp".
- Ngày 5-6 (làm sạch dữ liệu) dễ trễ nhất: giới hạn ở 4-5 lỗi quan trọng nhất, phần còn lại ghi vào mục "hướng cải thiện".
- Nếu bị trễ, cắt CI và bớt biểu đồ trước, đừng cắt test dbt và README.
- Chuẩn bị trước khi bắt đầu: chọn sẵn dataset và đảm bảo Docker chạy được trên máy.

## 7. Hướng mở rộng (sau khi xong)

- Tự crawl tin rao để có dữ liệu mới theo ngày (đọc kỹ điều khoản và robots.txt của trang nguồn)
- Chuyển lên GCS + BigQuery bằng cách đổi cấu hình
- Thêm Great Expectations hoặc kiểm tra chất lượng dữ liệu nâng cao
- Thêm alert khi DAG fail (email/Slack)
