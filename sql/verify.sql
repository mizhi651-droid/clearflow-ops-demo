-- PostgreSQL 16, run from the job directory against a database with seeded events.
-- psql -d database -v channel=招聘平台 -v city=云川 -v station=北湾站 -v start=2026-11-01 -v end=2026-11-07 -f sql/verify.sql
-- Omit any filter or assign an empty value to leave it unset. psql :'name' quotes literals.
-- The application binds the same five values as DB-API parameters after the query marker.
-- Dates are inclusive by inbound day (UTC+08:00); downstream actions retain that cohort date.
-- Rates use distinct conversations: AI/lead, completed/lead, attended/booked, handoff/AI.
-- The first reply is first AI receipt minus inbound time. P95 uses the nearest rank, ceil(0.95*n).
-- Rates and the mean round half up to two places; empty denominators and latency samples return zero.

\if :{?channel}
\else
\set channel ''
\endif
\if :{?city}
\else
\set city ''
\endif
\if :{?station}
\else
\set station ''
\endif
\if :{?start}
\else
\set start ''
\endif
\if :{?end}
\else
\set end ''
\endif

-- BEGIN VERIFICATION QUERY
WITH filters AS (
    SELECT NULLIF(:'channel', '') AS channel,
           NULLIF(:'city', '') AS city,
           NULLIF(:'station', '') AS station,
           NULLIF(:'start', '') AS first_day,
           NULLIF(:'end', '') AS last_day
),
session_events AS (
    SELECT e.conversation_id,
           MIN(CASE WHEN e.event_type = 'lead' THEN e.occurred_ms END) AS lead_at,
           MIN(CASE WHEN e.event_type = 'ai_greeted' THEN e.occurred_ms END) AS reply_at,
           MAX(CASE WHEN e.event_type = 'registration_completed' THEN 1 ELSE 0 END) AS completed,
           MAX(CASE WHEN e.event_type = 'appointment_booked' THEN 1 ELSE 0 END) AS booked,
           MAX(CASE WHEN e.event_type = 'appointment_attended' THEN 1 ELSE 0 END) AS attended,
           MAX(CASE WHEN e.event_type = 'handoff' THEN 1 ELSE 0 END) AS handed_off,
           MAX(CASE WHEN e.event_type = 'hired' THEN 1 ELSE 0 END) AS hired
    FROM analytics_events e
    CROSS JOIN filters f
    WHERE (f.channel IS NULL OR e.channel = f.channel)
      AND (f.city IS NULL OR e.city = f.city)
      AND (f.station IS NULL OR e.station = f.station)
      AND (f.first_day IS NULL OR e.lead_day >= f.first_day)
      AND (f.last_day IS NULL OR e.lead_day <= f.last_day)
    GROUP BY e.conversation_id
),
tallies AS (
    SELECT COUNT(*) AS leads,
           COALESCE(SUM(CASE WHEN reply_at IS NOT NULL THEN 1 ELSE 0 END), 0) AS ai,
           COALESCE(SUM(completed), 0) AS completed,
           COALESCE(SUM(booked), 0) AS booked,
           COALESCE(SUM(booked * attended), 0) AS attended,
           COALESCE(SUM(CASE WHEN reply_at IS NOT NULL THEN handed_off ELSE 0 END), 0) AS handed_off,
           COALESCE(SUM(hired), 0) AS hires
    FROM session_events
    WHERE lead_at IS NOT NULL
),
latencies AS (
    SELECT reply_at - lead_at AS response_ms
    FROM session_events
    WHERE lead_at IS NOT NULL AND reply_at >= lead_at
),
ranked AS (
    SELECT response_ms,
           ROW_NUMBER() OVER (ORDER BY response_ms) AS response_rank,
           COUNT(*) OVER () AS sample_size
    FROM latencies
),
latency_totals AS (
    SELECT COUNT(*) AS sample_size,
           COALESCE(SUM(response_ms), 0) AS total_ms
    FROM latencies
)
SELECT t.leads,
       COALESCE(ROUND(((20000 * t.ai + t.leads) / NULLIF(2 * t.leads, 0)) / 100.0, 2), 0.00) AS ai_rate,
       COALESCE(ROUND(((20000 * t.completed + t.leads) / NULLIF(2 * t.leads, 0)) / 100.0, 2), 0.00) AS completion_rate,
       COALESCE(ROUND((CAST(200 * l.total_ms + l.sample_size AS BIGINT) / NULLIF(2 * l.sample_size, 0)) / 100.0, 2), 0.00) AS first_avg_ms,
       COALESCE((SELECT response_ms FROM ranked WHERE response_rank = (95 * sample_size + 99) / 100), 0) AS first_p95_ms,
       COALESCE(ROUND(((20000 * t.attended + t.booked) / NULLIF(2 * t.booked, 0)) / 100.0, 2), 0.00) AS attendance_rate,
       COALESCE(ROUND(((20000 * t.handed_off + t.ai) / NULLIF(2 * t.ai, 0)) / 100.0, 2), 0.00) AS handoff_rate,
       t.hires
FROM tallies t
CROSS JOIN latency_totals l;
