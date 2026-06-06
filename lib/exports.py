"""Export integrations: Google Sheets row append and S3 CSV upload.

Both functions use lazy imports — gspread/boto3 are only required when the
feature is actually configured. Raises ImportError with install instructions
if the library is missing.
"""
from __future__ import annotations

from typing import Any


def push_row_to_sheets(
    spreadsheet_id: str,
    credentials_path: str,
    row: list[Any],
    tab_name: str = "Claude Usage",
) -> None:
    """Append one row to a Google Sheet via a service account JSON key file.

    Prerequisites:
    1. Enable Google Sheets API in Google Cloud Console.
    2. Create a service account, download the JSON key, set credentials_path.
    3. Share the target spreadsheet with the service account email (Editor).
    """
    try:
        import gspread
    except ImportError:
        raise ImportError(
            "Google Sheets push requires: pip install gspread google-auth"
        )

    gc = gspread.service_account(filename=credentials_path)
    sh = gc.open_by_key(spreadsheet_id)
    ws = sh.worksheet(tab_name)
    ws.append_row(row, value_input_option="USER_ENTERED")


def upload_csv_to_s3(
    csv_bytes: bytes,
    bucket: str,
    key: str,
    region: str = "us-east-1",
) -> None:
    """Upload CSV bytes to an S3 object.

    AWS credentials are resolved from the standard boto3 chain:
    environment vars (AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY),
    ~/.aws/credentials, or an IAM instance role.
    """
    try:
        import boto3
    except ImportError:
        raise ImportError("S3 export requires: pip install boto3")

    client = boto3.client("s3", region_name=region)
    client.put_object(
        Bucket=bucket,
        Key=key,
        Body=csv_bytes,
        ContentType="text/csv",
    )
