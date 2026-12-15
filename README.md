# German Electricity Pipeline

Cloud Computing project by Ishika Thakur and Sushma at SRH University Munich.

This project tracks German electricity generation from solar, onshore wind, offshore wind, and fossil gas, along with scheduled cross-border electricity trading. A daily pipeline collects data from the Fraunhofer ISE Energy-Charts API. Streamlit visualizes the hourly results.

## Architecture

```mermaid
flowchart TD
    Scheduler["Cloud Scheduler · 09:00 Germany time"] --> Job["Cloud Run Job · ingest.py"]
    API["Fraunhofer Energy-Charts API"] --> Job
    Job --> Storage["Cloud Storage · original JSON"]
    Job --> Tables["BigQuery · 15-minute readings"]
    Tables --> Views["BigQuery · hourly views"]
    Views --> Dashboard["Cloud Run Service · Streamlit"]
```

The ingestion job defaults to yesterday in `Europe/Berlin`. It also accepts a date for historical backfills. BigQuery stores timestamps in UTC and uses `MERGE` on timestamp and series so reruns update existing readings without adding duplicate rows.

The dashboard uses German calendar dates for filtering. It shows generation by source in MW, Germany’s overall scheduled trading balance in GW, and trading with a selected country. Positive trading values represent scheduled net imports from Germany’s perspective.

## Repository files

| File | Purpose |
|---|---|
| `ingest.py` | Downloads API responses, archives raw JSON, and merges readings into BigQuery |
| `app.py` | Streamlit dashboard |
| `Dockerfile.ingest` | Builds the ingestion container |
| `Dockerfile.dashboard` | Builds the dashboard container |
| `sql/setup.sql` | Creates the BigQuery dataset, tables, and hourly views |

## Run the dashboard locally

Install Docker and the Google Cloud CLI. To query the existing project, request **BigQuery Job User** on `german-electricity-2026` and **BigQuery Data Viewer** on its `electricity` dataset. Authenticate using your own Google account.

```bash
git clone https://github.com/ishikaxx/german-electricity-pipeline.git
cd german-electricity-pipeline
gcloud auth application-default login

docker build -f Dockerfile.dashboard -t electricity-dashboard:local .

docker run --rm \
  -p 127.0.0.1:8080:8080 \
  --mount "type=bind,source=${GOOGLE_APPLICATION_CREDENTIALS:-$HOME/.config/gcloud/application_default_credentials.json},target=/tmp/gcp-credentials.json,readonly" \
  -e GOOGLE_APPLICATION_CREDENTIALS=/tmp/gcp-credentials.json \
  electricity-dashboard:local
```

Open [localhost:8080](http://localhost:8080) and select **December 1–11, 2026**.

## Deploy on Google Cloud

To reproduce the pipeline in a separate billing-enabled GCP project, enable BigQuery, Cloud Storage, Artifact Registry, Cloud Run, and Cloud Scheduler. Create a raw-data bucket and a Docker Artifact Registry repository named `electricity-images` in `us-central1`. Replace the project ID in `app.py`, `ingest.py`, and `sql/setup.sql`, and update the bucket name in `ingest.py`. Run `sql/setup.sql` in BigQuery with the query location set to **US**.

Create two service accounts and grant them the following access:

| Service account | Permissions |
|---|---|
| `electricity-ingest` | BigQuery Job User on the project, BigQuery Data Editor on the dataset, and Storage Object User on the raw bucket |
| `electricity-dashboard` | BigQuery Job User on the project and BigQuery Data Viewer on the dataset |

Sign in with `gcloud auth login` and set `PROJECT` below to your project ID. The account deploying the containers needs permission to use their runtime service accounts.

```bash
PROJECT=german-electricity-2026
REGION=us-central1
REGISTRY="$REGION-docker.pkg.dev/$PROJECT/electricity-images"

gcloud auth configure-docker "$REGION-docker.pkg.dev"

docker buildx build --platform linux/amd64 -f Dockerfile.ingest \
  -t "$REGISTRY/electricity-ingest:demo" --push .

docker buildx build --platform linux/amd64 -f Dockerfile.dashboard \
  -t "$REGISTRY/electricity-dashboard:demo" --push .

gcloud run jobs deploy electricity-ingest \
  --image="$REGISTRY/electricity-ingest:demo" \
  --project="$PROJECT" --region="$REGION" \
  --service-account="electricity-ingest@$PROJECT.iam.gserviceaccount.com" \
  --args=""

gcloud run deploy electricity-dashboard \
  --image="$REGISTRY/electricity-dashboard:demo" \
  --project="$PROJECT" --region="$REGION" \
  --service-account="electricity-dashboard@$PROJECT.iam.gserviceaccount.com" \
  --port=8080 --no-allow-unauthenticated
```

Test ingestion with a date override:

```bash
gcloud run jobs execute electricity-ingest \
  --project="$PROJECT" --region="$REGION" \
  --args=2026-12-01 --wait
```

In the Cloud Run job’s **Triggers** tab, add a Cloud Scheduler trigger with `0 9 * * *` and the `Europe/Berlin` time zone. The trigger’s service account needs **Cloud Run Invoker** on the ingestion job. Use **Force run** and confirm the execution succeeded in Cloud Run History.

To open the private hosted dashboard, run the proxy as a user authorized to invoke the service:

```bash
gcloud run services proxy electricity-dashboard \
  --project="$PROJECT" --region="$REGION" --port=8081
```

Open [localhost:8081](http://localhost:8081) while the proxy is running.

## Verified results

For December 1–11, 2026, BigQuery showed **384 generation readings** and **1,152 exchange readings** per day. Cloud Run History showed successful scheduled executions on December 10–12.

Data source: [Fraunhofer ISE Energy-Charts API](https://api.energy-charts.info/).
