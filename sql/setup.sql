-- Run in BigQuery with query location US.
-- For an independent deployment, replace the project ID throughout.

CREATE SCHEMA IF NOT EXISTS `german-electricity-2026.electricity`
OPTIONS(location = 'US');

CREATE TABLE IF NOT EXISTS `german-electricity-2026.electricity.generation_15min` (
  timestamp_utc TIMESTAMP NOT NULL,
  source STRING NOT NULL,
  power_mw FLOAT64
);

CREATE TABLE IF NOT EXISTS `german-electricity-2026.electricity.exchange_15min` (
  timestamp_utc TIMESTAMP NOT NULL,
  exchange_series STRING NOT NULL,
  exchange_gw FLOAT64
);

CREATE OR REPLACE VIEW `german-electricity-2026.electricity.generation_hourly` AS
SELECT
  TIMESTAMP_TRUNC(timestamp_utc, HOUR) AS hour_utc,
  source,
  ROUND(AVG(power_mw), 2) AS avg_power_mw,
  COUNT(power_mw) AS readings_in_hour,
  COUNT(power_mw) < 4 AS incomplete_hour
FROM `german-electricity-2026.electricity.generation_15min`
GROUP BY hour_utc, source;

CREATE OR REPLACE VIEW `german-electricity-2026.electricity.exchange_hourly` AS
SELECT
  TIMESTAMP_TRUNC(timestamp_utc, HOUR) AS hour_utc,
  exchange_series,
  ROUND(AVG(exchange_gw), 3) AS avg_exchange_gw,
  COUNT(exchange_gw) AS readings_in_hour,
  COUNT(exchange_gw) < 4 AS incomplete_hour
FROM `german-electricity-2026.electricity.exchange_15min`
GROUP BY hour_utc, exchange_series;
