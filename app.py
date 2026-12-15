
from datetime import date

import altair as alt
import pandas as pd
import streamlit as st
from google.cloud import bigquery

PROJECT = "german-electricity-2026"
SOURCES = ["Solar", "Wind onshore", "Wind offshore", "Fossil gas"]
SOURCE_COLORS = ["#c98900", "#007d70", "#3b6ad5", "#9c547e"]
PARTNERS = [
    "Austria", "Belgium", "Czech Republic", "Denmark", "France",
    "Luxembourg", "Netherlands", "Norway", "Poland", "Sweden", "Switzerland",
]
DATE_FILTER = """
hour_utc >= TIMESTAMP(@start_date, 'Europe/Berlin')
AND hour_utc < TIMESTAMP(DATE_ADD(@end_date, INTERVAL 1 DAY), 'Europe/Berlin')
"""

st.set_page_config(page_title="German Electricity Dashboard", layout="wide")
st.title("German electricity dashboard")
st.caption("Hourly generation and scheduled cross-border trading · Fraunhofer ISE Energy-Charts")

with st.sidebar:
    st.header("Filters")
    selected_dates = st.date_input(
        "Date range (Germany)", value=(date(2026, 12, 1), date(2026, 12, 11)),
    )
    selected_sources = st.multiselect("Generation sources", SOURCES, default=SOURCES)
    trade_partner = st.selectbox("Trading partner", PARTNERS, index=4)

if len(selected_dates) != 2:
    st.info("Select a start and end date.")
    st.stop()

start_date, end_date = selected_dates
client = bigquery.Client(project=PROJECT)
date_parameters = [
    bigquery.ScalarQueryParameter("start_date", "DATE", start_date),
    bigquery.ScalarQueryParameter("end_date", "DATE", end_date),
]


def query_frame(sql, columns, parameters):
    config = bigquery.QueryJobConfig(query_parameters=parameters)
    rows = client.query(sql, job_config=config).result()
    frame = pd.DataFrame([dict(row) for row in rows], columns=columns)
    frame["hour_utc"] = pd.to_datetime(frame["hour_utc"], utc=True)
    frame["german_hour"] = frame["hour_utc"].dt.tz_convert(
        "Europe/Berlin"
    ).dt.strftime("%d %b %Y, %H:%M %Z")
    return frame


generation = query_frame(
    f"""
    SELECT hour_utc, source, avg_power_mw
    FROM `{PROJECT}.electricity.generation_hourly`
    WHERE {DATE_FILTER}
    ORDER BY hour_utc, source
    """,
    ["hour_utc", "source", "avg_power_mw"],
    date_parameters,
)

exchange_query = f"""
SELECT hour_utc, avg_exchange_gw
FROM `{PROJECT}.electricity.exchange_hourly`
WHERE exchange_series = @series AND {DATE_FILTER}
ORDER BY hour_utc
"""
exchange_columns = ["hour_utc", "avg_exchange_gw"]
exchange = query_frame(
    exchange_query, exchange_columns,
    [*date_parameters, bigquery.ScalarQueryParameter("series", "STRING", "sum")],
)
partner_exchange = query_frame(
    exchange_query, exchange_columns,
    [*date_parameters, bigquery.ScalarQueryParameter("series", "STRING", trade_partner)],
)

visible_generation = generation[generation["source"].isin(selected_sources)]
peak_by_source = visible_generation.groupby("source")["avg_power_mw"].max().dropna()
imports = exchange.loc[exchange["avg_exchange_gw"] > 0, "avg_exchange_gw"]
exports = exchange.loc[exchange["avg_exchange_gw"] < 0, "avg_exchange_gw"]

power_card, import_card, export_card = st.columns(3)
with power_card.container(border=True):
    st.metric(
        "Highest hourly output by source",
        f"{peak_by_source.max():,.0f} MW" if not peak_by_source.empty else "—",
    )
    st.caption(peak_by_source.idxmax() if not peak_by_source.empty else "Selected sources")
with import_card.container(border=True):
    st.metric("Germany’s peak net import", f"{imports.max():.1f} GW" if not imports.empty else "—")
with export_card.container(border=True):
    st.metric("Germany’s peak net export", f"{abs(exports.min()):.1f} GW" if not exports.empty else "—")

st.caption("Chart axes use UTC. Hover over the charts to see the hour in Germany.")
time_axis = alt.X("hour_utc:T", title="Time (UTC)", scale=alt.Scale(type="utc"))
time_tooltip = alt.Tooltip("german_hour:N", title="Germany time")

with st.container(border=True):
    st.subheader("Electricity generation")
    if generation.empty:
        st.info("No generation data for these dates.")
    elif visible_generation.empty:
        st.info("Select a generation source with data in this date range.")
    else:
        chart = alt.Chart(visible_generation).mark_line(strokeWidth=2.4).encode(
            x=time_axis,
            y=alt.Y("avg_power_mw:Q", title="Hourly average (MW)"),
            color=alt.Color(
                "source:N",
                title=None,
                scale=alt.Scale(domain=SOURCES, range=SOURCE_COLORS),
                legend=alt.Legend(orient="bottom"),
            ),
            tooltip=[
                time_tooltip,
                alt.Tooltip("source:N", title="Source"),
                alt.Tooltip("avg_power_mw:Q", title="MW", format=",.1f"),
            ],
        )
        st.altair_chart(chart.properties(height=330), use_container_width=True)


def show_trading_chart(frame):
    if frame.empty:
        st.info("No trading data for these dates.")
        return
    zero = alt.Chart(pd.DataFrame({"balance": [0]})).mark_rule(
        color="#6a7685", strokeDash=[4, 4],
    ).encode(y="balance:Q")
    bars = alt.Chart(frame).mark_bar().encode(
        x=time_axis,
        y=alt.Y("avg_exchange_gw:Q", title="Hourly net balance (GW)"),
        y2=alt.Y2(datum=0),
        color=alt.condition(
            alt.datum.avg_exchange_gw >= 0, alt.value("#007d70"), alt.value("#b45528"),
        ),
        tooltip=[
            time_tooltip,
            alt.Tooltip("avg_exchange_gw:Q", title="Net balance (GW)", format="+,.2f"),
        ],
    )
    st.altair_chart((bars + zero).properties(height=260), use_container_width=True)


with st.container(border=True):
    st.subheader("Scheduled cross-border trading")
    st.caption("Teal above zero shows net imports. Orange below zero shows net exports.")
    overall, partner = st.tabs(["Germany overall", "Selected trading partner"])
    with overall:
        show_trading_chart(exchange)
    with partner:
        st.markdown(f"**Germany ↔ {trade_partner}**")
        show_trading_chart(partner_exchange)
