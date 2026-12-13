# German Electricity Pipeline

Cloud Computing project by Ishika Thakur and Sushma.

A daily Cloud Run job fetches German electricity generation and scheduled
cross-border trading data from the Fraunhofer Energy-Charts API. It archives
raw JSON in Cloud Storage and merges 15-minute readings into BigQuery.
Streamlit reads hourly BigQuery views and charts generation by source,
Germany's overall trading balance, and trading with a selected country.
