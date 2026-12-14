"""
CDE job: load synthetic historic JSONL from S3 into Iceberg demobank.fraud.silver_* / gold_*.

Wire Spark session + Iceberg catalog per CDP docs for jgarv-cdp-env before production use.
"""

from __future__ import annotations

import os
from pyspark.sql import SparkSession

HISTORIC_FILES = [
    "silver_customers.jsonl",
    "silver_accounts.jsonl",
    "silver_entities.jsonl",
    "silver_entity_links.jsonl",
    "silver_transactions.jsonl",
    "silver_fraud_alerts.jsonl",
    "gold_cases.jsonl",
    "gold_case_timeline.jsonl",
]


def build_spark_session(catalog: str) -> SparkSession:
    builder = (
        SparkSession.builder.appName("load_historic")
        .config(
            "spark.sql.extensions",
            "org.apache.iceberg.spark.extensions.IcebergSparkSessionExtensions",
        )
        .config(
            f"spark.sql.catalog.{catalog}",
            "org.apache.iceberg.spark.SparkCatalog",
        )
        .config(f"spark.sql.catalog.{catalog}.type", "hive")
        .enableHiveSupport()
    )
    return builder.getOrCreate()


def main():
    prefix = os.environ["SYNTHETIC_S3_PREFIX"].rstrip("/") + "/"
    catalog = os.environ.get("ICEBERG_CATALOG", "iceberg")
    schema = os.environ.get("ICEBERG_SCHEMA", "fraud")

    spark = build_spark_session(catalog)

    spark.sql(f"CREATE NAMESPACE IF NOT EXISTS {catalog}.{schema}")

    for filename in HISTORIC_FILES:
        path = f"{prefix}historic/{filename}"
        table = filename.replace(".jsonl", "")
        full_name = f"{catalog}.{schema}.{table}"

        df = spark.read.json(path)
        count = df.count()
        # Demo: full replace on each historic load
        df.writeTo(full_name).using("iceberg").createOrReplace()
        print(f"OK {full_name} rows={count} from {path}")

    print("load_historic complete")


if __name__ == "__main__":
    main()