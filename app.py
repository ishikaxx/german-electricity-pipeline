from datetime import date

import pandas as pd
import streamlit as st
from google.cloud import bigquery

st.title("German Electricity Dashboard")

first_day = date(2026, 12, 1)
selected_dates = st.date_input(
    "Date range (Germany)", value=(first_day, first_day)
)

if len(selected_dates) != 2:
    st.info("Select a start and end date.")
    st.stop()

start_date, end_date = selected_dates
client = bigquery.Client(project="german-electricity-2026")

job_config = bigquery.QueryJobConfig(
    query_parameters=[
        bigquery.ScalarQueryParameter("start_date", "DATE", start_date),
        bigquery.ScalarQueryParameter("end_date", "DATE", end_date),
    ]
)

date_filter = """
hour_utc >= TIMESTAMP(@start_date, 'Europe/Berlin')
AND hour_utc < TIMESTAMP(
    DATE_ADD(@end_date, INTERVAL 1 DAY), 'Europe/Berlin'
)
"""

st.subheader("Hourly generation by source (MW)")
generation_query = f"""
SELECT hour_utc, source, avg_power_mw
FROM `german-electricity-2026.electricity.generation_hourly`
WHERE {date_filter}
ORDER BY hour_utc, source
"""
generation = pd.DataFrame(
    [dict(row) for row in client.query(generation_query, job_config=job_config).result()]
)

if generation.empty:
    st.info("No generation data for these dates.")
else:
    st.line_chart(
        generation.pivot(index="hour_utc", columns="source", values="avg_power_mw")
    )

st.subheader("Hourly cross-border trading balance (GW)")
st.caption("Positive values indicate scheduled net imports. Negative values indicate scheduled net exports.")

exchange_query = f"""
SELECT hour_utc, avg_exchange_gw
FROM `german-electricity-2026.electricity.exchange_hourly`
WHERE exchange_series = 'sum' AND {date_filter}
ORDER BY hour_utc
"""
exchange = pd.DataFrame(
    [dict(row) for row in client.query(exchange_query, job_config=job_config).result()]
)

if exchange.empty:
    st.info("No exchange data for these dates.")
else:
    st.line_chart(exchange.set_index("hour_utc").rename(columns={"avg_exchange_gw": "Net balance (GW)"}))

st.subheader("Cross-border trading by country")
st.caption("From Germany’s perspective: positive means scheduled net imports, negative means scheduled net exports.")

trade_partner = st.selectbox(
    "Trading partner",
    ["Austria", "Belgium", "Czech Republic", "Denmark", "France",
     "Luxembourg", "Netherlands", "Norway", "Poland", "Sweden", "Switzerland"],
    index=4,
)

trade_start, trade_end = selected_dates
trade_config = bigquery.QueryJobConfig(
    query_parameters=[
        bigquery.ScalarQueryParameter("partner", "STRING", trade_partner),
        bigquery.ScalarQueryParameter("start_date", "DATE", trade_start),
        bigquery.ScalarQueryParameter("end_date", "DATE", trade_end),
    ]
)

trade_query = """
SELECT hour_utc, avg_exchange_gw
FROM `german-electricity-2026.electricity.exchange_hourly`
WHERE exchange_series = @partner
  AND hour_utc >= TIMESTAMP(@start_date, 'Europe/Berlin')
  AND hour_utc < TIMESTAMP(DATE_ADD(@end_date, INTERVAL 1 DAY), 'Europe/Berlin')
ORDER BY hour_utc
"""

trade_client = bigquery.Client(project="german-electricity-2026")
trade_rows = trade_client.query(trade_query, job_config=trade_config).result()
trade_data = pd.DataFrame([dict(row) for row in trade_rows])

if trade_data.empty:
    st.info(f"No trading data with {trade_partner} for these dates.")
else:
    st.line_chart(
        trade_data.set_index("hour_utc").rename(
            columns={"avg_exchange_gw": f"{trade_partner} (GW)"}
        )
    )
