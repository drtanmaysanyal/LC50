# LC50 Probit Calculator (Streamlit + Supabase)

Features: Supabase email login, dedicated data-input tab (table / paste / CSV-Excel upload),
LC50 with 95% Fieller limits, probit equation, chi-square fit, S-curve and probit-line charts,
save results per user, PDF report (LC values + probit regression + both charts).

## Setup
1. Create a project at supabase.com. In **SQL Editor** run `supabase_schema.sql`.
2. Authentication > Providers > Email is enabled by default. For quick testing you can turn off
   "Confirm email" (Authentication > Providers > Email); otherwise users confirm by email first.
3. Copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml` and fill in
   Project URL and **anon** key (Project Settings > API).
4. Install and run:
       pip install -r requirements.txt
       streamlit run app.py

## Deploy (Streamlit Community Cloud)
Push the folder to GitHub, create the app, and paste the two secrets in App settings > Secrets.
Do not commit secrets.toml.

## Files
- app.py: UI, login, saving
- lc50_core.py: probit maths (port of the JavaScript tool)
- report.py: charts and PDF
- supabase_schema.sql: table + row-level security
