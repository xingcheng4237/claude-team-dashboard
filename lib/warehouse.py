"""Data warehouse export: BigQuery and Redshift.

Both functions use lazy imports. Credentials:
  BigQuery  — GOOGLE_APPLICATION_CREDENTIALS env var or Application Default Credentials
  Redshift  — connection params stored in settings (host/db/user/password)
"""
from __future__ import annotations

import re

import pandas as pd

_IDENTIFIER_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")


def _validate_identifier(name: str, label: str) -> None:
    if not _IDENTIFIER_RE.match(name):
        raise ValueError(f"Invalid {label} identifier: {name!r}")


def push_to_bigquery(
    df: pd.DataFrame,
    project_id: str,
    dataset_id: str,
    table_id: str,
) -> int:
    """Append rows to a BigQuery table. Creates the table if absent (schema from df).
    Returns number of rows written.
    """
    try:
        from google.cloud import bigquery
    except ImportError:
        raise ImportError(
            "BigQuery export requires: pip install google-cloud-bigquery"
        )

    client = bigquery.Client(project=project_id)
    table_ref = f"{project_id}.{dataset_id}.{table_id}"
    job_config = bigquery.LoadJobConfig(write_disposition="WRITE_APPEND")
    job = client.load_table_from_dataframe(df, table_ref, job_config=job_config)
    job.result()
    return len(df)


def push_to_redshift(
    df: pd.DataFrame,
    host: str,
    database: str,
    table: str,
    user: str,
    password: str,
    port: int = 5439,
    schema: str = "public",
) -> int:
    """Append rows to a Redshift table via INSERT. Table must exist with compatible schema.
    Returns number of rows written.
    """
    try:
        import redshift_connector
    except ImportError:
        raise ImportError(
            "Redshift export requires: pip install redshift_connector"
        )

    _validate_identifier(schema, "schema")
    _validate_identifier(table, "table")
    for col in df.columns:
        _validate_identifier(str(col), "column")

    conn = redshift_connector.connect(
        host=host, database=database, user=user, password=password, port=port
    )
    try:
        cur = conn.cursor()
        cols = ", ".join(str(c) for c in df.columns)
        placeholders = ", ".join(["%s"] * len(df.columns))
        rows = [tuple(r) for r in df.itertuples(index=False, name=None)]
        cur.executemany(
            f"INSERT INTO {schema}.{table} ({cols}) VALUES ({placeholders})", rows
        )
        conn.commit()
        cur.close()
    finally:
        conn.close()
    return len(df)
