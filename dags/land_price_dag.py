from datetime import datetime, timedelta
import sys
from airflow import DAG
from airflow.operators.python import PythonOperator
default_args = {
    "owner": "me",
    "retries": 2,
    "retry_delay": timedelta(minutes=2),
}

def extract_to_bronze(**context):
    # Lấy ds từ context (Airflow tự bơm vào)
    ds = context["ds"]
    
    # Import bên trong hàm để DAG parse nhanh (best practice)
    from bronze.bronze_ingest import ingest_to_bronze
    
    print(f"Logical date (ds) = {ds}")
    
    # Gọi hàm với đầy đủ 3 tham số
    ingest_to_bronze(
        ds=ds, 
        source_dir_path="/opt/airflow/data_raw", 
        bucket="landprice"
    )

with DAG(
    dag_id="landprice_bronze_ingest",
    start_date=datetime(2026, 10, 1),
    schedule="@daily",    
    catchup=False,
    default_args=default_args,
    tags=["landprice", "bronze"],
) as dag:

    extract = PythonOperator(
        task_id="extract_to_bronze",
        python_callable=extract_to_bronze,
    )