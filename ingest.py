import argparse
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen
from zoneinfo import ZoneInfo

parser = argparse.ArgumentParser(description="Fetch one German electricity data batch.")
parser.add_argument(
    "day",
    nargs="?",
    type=date.fromisoformat,
    default=(datetime.now(ZoneInfo("Europe/Berlin")) - timedelta(days=1)).date(),
    help="Date in YYYY-MM-DD format (default: yesterday in Germany)",
)
args = parser.parse_args()

day = args.day.isoformat()
output_dir = Path("raw") / day
output_dir.mkdir(parents=True, exist_ok=True)

params = urlencode({"country": "de", "start": day, "end": day})

for endpoint, filename in [
    ("public_power", "generation.json"),
    ("cbet", "exchange.json"),
]:
    url = f"https://api.energy-charts.info/{endpoint}?{params}"
    with urlopen(url, timeout=30) as response:
        raw = response.read()

    data = json.loads(raw)
    timestamps = data["unix_seconds"]
    if not timestamps:
        raise ValueError(f"{endpoint} returned no timestamps for {day}")

    path = output_dir / filename
    path.write_bytes(raw)
    print(f"{path}: {len(timestamps)} timestamps")

from google.cloud import storage

storage_client = storage.Client(project="german-electricity-2026")
bucket = storage_client.bucket("german-electricity-2026-raw")

for filename in ("generation.json", "exchange.json"):
    local_path = output_dir / filename
    object_name = f"raw/{day}/{filename}"
    bucket.blob(object_name).upload_from_filename(
        str(local_path), content_type="application/json"
    )
    print(f"Uploaded gs://{bucket.name}/{object_name}")


from google.cloud import bigquery

generation = json.loads((output_dir / "generation.json").read_text())
timestamps = generation["unix_seconds"]
series = {
    item["name"]: item["data"]
    for item in generation["production_types"]
}

if len(timestamps) != len(set(timestamps)):
    raise ValueError("Generation response contains duplicate timestamps")

rows = []
for source in ("Solar", "Wind onshore", "Wind offshore", "Fossil gas"):
    readings = series[source]
    if len(readings) != len(timestamps):
        raise ValueError(f"{source}: timestamp and reading counts differ")

    for timestamp, power in zip(timestamps, readings):
        rows.append({
            "timestamp_utc": datetime.fromtimestamp(timestamp, timezone.utc).isoformat(),
            "source": source,
            "power_mw": power,
        })

client = bigquery.Client(project="german-electricity-2026")
job_config = bigquery.QueryJobConfig(
    query_parameters=[
        bigquery.ScalarQueryParameter("rows_json", "STRING", json.dumps(rows))
    ]
)

job = client.query("""
MERGE `german-electricity-2026.electricity.generation_15min` AS target
USING (
    SELECT
        CAST(JSON_VALUE(reading, '$.timestamp_utc') AS TIMESTAMP) AS timestamp_utc,
        JSON_VALUE(reading, '$.source') AS source,
        CAST(JSON_VALUE(reading, '$.power_mw') AS FLOAT64) AS power_mw
    FROM UNNEST(JSON_QUERY_ARRAY(@rows_json)) AS reading
) AS incoming
ON target.timestamp_utc = incoming.timestamp_utc
   AND target.source = incoming.source
WHEN MATCHED THEN
    UPDATE SET power_mw = incoming.power_mw
WHEN NOT MATCHED THEN
    INSERT (timestamp_utc, source, power_mw)
    VALUES (incoming.timestamp_utc, incoming.source, incoming.power_mw)
""", job_config=job_config)

job.result()
print(f"Merged {len(rows)} generation readings into BigQuery.")

exchange = json.loads((output_dir / "exchange.json").read_text())
exchange_timestamps = exchange["unix_seconds"]
exchange_series = exchange["countries"]

if len(exchange_timestamps) != len(set(exchange_timestamps)):
    raise ValueError("Exchange response contains duplicate timestamps")

series_names = [item["name"] for item in exchange_series]
if len(series_names) != len(set(series_names)):
    raise ValueError("Exchange response contains duplicate series names")

exchange_rows = []
for item in exchange_series:
    name = item["name"]
    readings = item["data"]
    if len(readings) != len(exchange_timestamps):
        raise ValueError(f"{name}: timestamp and reading counts differ")

    for timestamp, value in zip(exchange_timestamps, readings):
        exchange_rows.append({
            "timestamp_utc": datetime.fromtimestamp(timestamp, timezone.utc).isoformat(),
            "exchange_series": name,
            "exchange_gw": value,
        })

exchange_config = bigquery.QueryJobConfig(
    query_parameters=[
        bigquery.ScalarQueryParameter(
            "rows_json", "STRING", json.dumps(exchange_rows)
        )
    ]
)

client.query("""
MERGE `german-electricity-2026.electricity.exchange_15min` AS target
USING (
    SELECT
        CAST(JSON_VALUE(reading, '$.timestamp_utc') AS TIMESTAMP) AS timestamp_utc,
        JSON_VALUE(reading, '$.exchange_series') AS exchange_series,
        CAST(JSON_VALUE(reading, '$.exchange_gw') AS FLOAT64) AS exchange_gw
    FROM UNNEST(JSON_QUERY_ARRAY(@rows_json)) AS reading
) AS incoming
ON target.timestamp_utc = incoming.timestamp_utc
   AND target.exchange_series = incoming.exchange_series
WHEN MATCHED THEN
    UPDATE SET exchange_gw = incoming.exchange_gw
WHEN NOT MATCHED THEN
    INSERT (timestamp_utc, exchange_series, exchange_gw)
    VALUES (incoming.timestamp_utc, incoming.exchange_series, incoming.exchange_gw)
""", job_config=exchange_config).result()

print(f"Merged {len(exchange_rows)} exchange readings into BigQuery.")
