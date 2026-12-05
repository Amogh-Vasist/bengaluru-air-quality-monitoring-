# CPCB live data cloud archive

The dashboard can fetch current readings on demand. This addition also provides
an hourly GitHub Actions collector that writes CPCB responses to a private
Supabase PostgreSQL project. Live readings and credentials are never committed
to this repository.

## What is stored

- Current CPCB dashboard metric snapshots: station identity, pollutant, unit,
  average/minimum/maximum as returned, CPCB's raw last-update label, the
  dashboard-requested India-local hour string, retrieval time, and capture path.
- Raw chart points: the timestamp text and value returned by CPCB's chart
  payload. The timestamp is deliberately kept as text until its timezone and
  interval semantics are independently verified.
- Missing numeric metric values remain SQL NULL. The collector does not
  fabricate readings, interpolate gaps, or convert units.

The collector upserts on source identity keys, so repeated runs do not create
unbounded duplicates for the same CPCB source update/chart point. If CPCB
changes its update label or point value, the stored row is refreshed.

**Important:** these dashboard values may be averages or rolling aggregates.
Persistence does not make them valid hourly observations. The current archive
is not automatically used by Phase-Shift. Training integration remains blocked
until timestamp timezone, cadence, units, and averaging/value semantics are
verified against CPCB source documentation. No live forecast is enabled here.

## 1. Create the Supabase project

1. Create a project at https://supabase.com/.
2. Choose a strong database password and keep it private.
3. Open **SQL Editor** in the Supabase dashboard.
4. Paste and run the SQL in
   supabase/migrations/202612050001_cpcb_live_archive.sql.
5. In **Project Settings → API**, copy the Project URL and the service_role
   key. Treat the service-role key like a database password. Never use the
   anon/public key for writes and never commit either secret.

## 2. Configure the scheduled collector

In GitHub, open **Settings → Secrets and variables → Actions → New repository
secret** and add:

- SUPABASE_URL — the Supabase Project URL.
- SUPABASE_SERVICE_ROLE_KEY — the Supabase service_role key.

The workflow .github/workflows/cpcb-live-collector.yml runs once per hour at
minute 17 UTC and can also be started manually from **Actions → CPCB live
archive → Run workflow**. GitHub-hosted Actions is the cloud scheduler; it
does not depend on the Streamlit app being open.

The collector makes one sequential CPCB request per configured Bengaluru
station per run. It is intentionally hourly, not a rapid polling loop. CPCB's
dashboard endpoint is browser-facing and is not a versioned API contract, so
the job can fail if CPCB changes or restricts the endpoint. It does not bypass
access controls, CAPTCHA, or rate limits.

## 3. Configure manual dashboard archiving

In Streamlit Community Cloud, open the app's **Settings → Secrets** and add:

    [supabase]
    url = "https://YOUR_PROJECT_REF.supabase.co"
    service_role_key = "YOUR_SUPABASE_SERVICE_ROLE_KEY"

The dashboard will then save a snapshot whenever its manual CPCB refresh
button is used. If this section is not configured, live display continues to
work, but the app will report that manual cloud archiving is unavailable. The
scheduled GitHub Actions collector works independently using GitHub Actions
secrets.

## 4. Verify collection

After adding the GitHub Actions secrets:

1. Run the workflow manually once.
2. Confirm the run succeeds and reports metric snapshot/chart point counts.
3. In Supabase **Table Editor**, inspect cpcb_live_metric_snapshots and
   cpcb_live_chart_points.
4. Check that retrieved_at advances on later successful collection runs.

The Streamlit app's manual refresh path reports the number of rows upserted.
Do not share screenshots containing credentials.

## Security and data-use notes

- The database tables have Row Level Security enabled and no public or
  authenticated-user read/write policies. The server-side service-role
  credential is required for the collector and dashboard writer.
- Keep the service-role key only in GitHub Actions secrets and Streamlit
  Community Cloud secrets. Do not put it in Python source, committed .env files,
  screenshots, or issue comments.
- This architecture keeps live readings out of public GitHub. It does not
  by itself settle CPCB's terms for automated collection, retention, ML use,
  or redistribution. The scheduled workflow is opt-in and should only be
  enabled while the collection method is permitted.
- Supabase free-tier quotas and retention limits can change; monitor usage in
  the Supabase dashboard and arrange backups/retention before relying on this
  as the sole archive.
