"""LC50 Probit Calculator - Streamlit app with Supabase login and saved results."""
import math
from datetime import datetime, timedelta, timezone

import pandas as pd
import streamlit as st
from supabase import create_client

from lc50_core import (EXAMPLE, LC_LEVELS, analyze, df_to_text, equation, f3, fc,
                       parse_text, summary_dict)
from report import build_pdf, make_chart

st.set_page_config(page_title="LC50 Probit Calculator", page_icon="🧪", layout="wide")

TABLE = "lc50_results"
TRIAL_HOURS = int(st.secrets.get("TRIAL_HOURS", 48))
ADMINS = [e.lower() for e in st.secrets.get("ADMIN_EMAILS", [])]  # never expire


# --------------------------------------------------------------------------
# Supabase / auth
# --------------------------------------------------------------------------
def sb():
    """One Supabase client PER browser session (never share an authenticated client)."""
    if "sb" not in st.session_state:
        st.session_state.sb = create_client(st.secrets["SUPABASE_URL"], st.secrets["SUPABASE_KEY"])
    return st.session_state.sb


def to_dt(v):
    d = v if isinstance(v, datetime) else datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def set_user(r):
    st.session_state.user = {"id": r.user.id, "email": r.user.email, "created": to_dt(r.user.created_at)}


def login_screen():
    st.title("🧪 LC50 Probit Calculator")
    st.caption(f"Enter your email and a password to start your free {TRIAL_HOURS // 24}-day trial. "
               "New email? Your account is created automatically. Returning? Use the same password.")
    _, mid, _ = st.columns([1, 2, 1])
    with mid:
        with st.form("login"):
            email = st.text_input("Email")
            pw = st.text_input("Password (min 6 characters)", type="password")
            ok = st.form_submit_button("Start / continue", type="primary", use_container_width=True)
        if ok:
            email = email.strip().lower()
            if "@" not in email or len(pw) < 6:
                st.error("Enter a valid email and a password of at least 6 characters.")
                return
            r = None
            try:
                r = sb().auth.sign_in_with_password({"email": email, "password": pw})
            except Exception:
                r = None  # wrong password OR new user: try to create the account
            if r is None:
                try:
                    r = sb().auth.sign_up({"email": email, "password": pw})
                    if not r.session:
                        st.error("Supabase still requires email confirmation. In Supabase go to "
                                 "Authentication > Providers > Email and turn off 'Confirm email'.")
                        return
                except Exception as e:
                    if "already" in str(e).lower():
                        st.error("This email already has an account and the password is incorrect.")
                    else:
                        st.error(f"Could not sign in: {e}")
                    return
            set_user(r)
            st.rerun()
        with st.expander("Forgot password"):
            fe = st.text_input("Email", key="rs_email")
            if st.button("Send reset link"):
                try:
                    sb().auth.reset_password_for_email(fe.strip())
                    st.success("If the account exists, a reset email has been sent.")
                except Exception as e:
                    st.error(f"Could not send reset email: {e}")


def logout():
    try:
        sb().auth.sign_out()
    except Exception:
        pass
    st.session_state.clear()


if "user" not in st.session_state:
    login_screen()
    st.stop()

user = st.session_state.user
is_admin = user["email"].lower() in ADMINS
trial_end = user["created"] + timedelta(hours=TRIAL_HOURS)
time_left = trial_end - datetime.now(timezone.utc)
if not is_admin and time_left.total_seconds() <= 0:
    st.title("🧪 LC50 Probit Calculator")
    st.error("Your free trial has ended. Please contact the owner to continue.")
    st.button("Log out", on_click=lambda: (sb().auth.sign_out(), st.session_state.clear()))
    st.stop()

# --------------------------------------------------------------------------
# Session defaults and callbacks
# --------------------------------------------------------------------------
def example_df():
    d, _, _ = parse_text(EXAMPLE)
    return pd.DataFrame({"Concentration": [o["conc"] for o in d],
                         "Exposed": [o["n"] for o in d],
                         "Dead": [o["d"] for o in d]})


def empty_df():
    return pd.DataFrame({"Concentration": pd.Series(dtype="float"),
                         "Exposed": pd.Series(dtype="int"),
                         "Dead": pd.Series(dtype="int")})


ss = st.session_state
ss.setdefault("base_df", example_df())
ss.setdefault("ver", 0)
ss.setdefault("method", "Table")
ss.setdefault("paste_text", EXAMPLE)
ss.setdefault("lbl", "Test 1")
ss.setdefault("exp", "96 h")
ss.setdefault("unit", "mg/L")
ss.setdefault("notes", "")
ss.setdefault("ctrl_use", True)
ss.setdefault("ctrl_n", 20)
ss.setdefault("ctrl_d", 0)


def cb_example():
    ss.base_df = example_df(); ss.ver += 1
    ss.paste_text = EXAMPLE
    ss.ctrl_use, ss.ctrl_n, ss.ctrl_d = True, 20, 0
    ss.pop("pdf_bytes", None)


def cb_clear():
    ss.base_df = empty_df(); ss.ver += 1
    ss.paste_text = ""
    ss.pop("pdf_bytes", None)


def cb_load_saved(rec):
    inp = rec["input_data"]
    rows = inp.get("doses", [])
    ss.base_df = pd.DataFrame({"Concentration": [r["conc"] for r in rows],
                               "Exposed": [r["n"] for r in rows],
                               "Dead": [r["d"] for r in rows]})
    ss.ver += 1
    ss.paste_text = "\n".join(f"{r['conc']}, {r['n']}, {r['d']}" for r in rows)
    ss.method = "Table"
    ctrl = inp.get("control")
    ss.ctrl_use = bool(ctrl)
    ss.ctrl_n = ctrl["n"] if ctrl else 20
    ss.ctrl_d = ctrl["d"] if ctrl else 0
    ss.lbl, ss.exp, ss.unit = rec["label"], rec.get("exposure") or "", rec.get("unit") or ""
    ss.notes = rec.get("notes") or ""
    ss.pop("pdf_bytes", None)


# --------------------------------------------------------------------------
# Sidebar
# --------------------------------------------------------------------------
with st.sidebar:
    st.markdown("### 🧪 LC50 Probit")
    st.caption(f"Signed in as **{user['email']}**")
    if is_admin:
        st.caption("Admin: no trial limit")
    else:
        h = int(time_left.total_seconds() // 3600)
        st.info(f"Trial: {h // 24}d {h % 24}h left")
    st.button("Log out", on_click=logout, use_container_width=True)

st.title("LC50 Probit Calculator")
tab_in, tab_res, tab_saved = st.tabs(["1 · Data input", "2 · Results & report", "3 · Saved results"])

# --------------------------------------------------------------------------
# TAB 1: DATA INPUT
# --------------------------------------------------------------------------
with tab_in:
    st.subheader("Test information")
    c1, c2, c3 = st.columns([3, 1, 1])
    c1.text_input("Species / toxicant", key="lbl")
    c2.text_input("Exposure", key="exp")
    c3.text_input("Unit", key="unit")
    st.text_area("Notes (optional, appears in the PDF)", key="notes", height=70)

    st.subheader("Mortality data")
    st.radio("Input method", ["Table", "Paste text", "Upload file"], key="method", horizontal=True)

    data_text = ""
    if ss.method == "Table":
        st.caption("One row per concentration. Add rows with the + at the bottom of the table.")
        edited = st.data_editor(
            ss.base_df, key=f"editor_{ss.ver}", num_rows="dynamic", use_container_width=True,
            column_config={
                "Concentration": st.column_config.NumberColumn(min_value=0.0, format="%g"),
                "Exposed": st.column_config.NumberColumn(min_value=1, step=1),
                "Dead": st.column_config.NumberColumn(min_value=0, step=1),
            })
        data_text = df_to_text(edited)
    elif ss.method == "Paste text":
        st.caption("One line per concentration: concentration, number exposed, number dead. "
                   "You can paste three columns straight from Excel or Google Sheets.")
        data_text = st.text_area("Data", key="paste_text", height=200, label_visibility="collapsed")
    else:
        up = st.file_uploader("CSV or Excel file (first three columns: concentration, exposed, dead)",
                              type=["csv", "xlsx", "xls"])
        if up is not None:
            try:
                raw = pd.read_csv(up, header=None) if up.name.lower().endswith(".csv") \
                    else pd.read_excel(up, header=None)
                raw = raw.iloc[:, :3]
                raw = raw[pd.to_numeric(raw.iloc[:, 0], errors="coerce").notna()]  # drops header row
                data_text = df_to_text(raw)
                st.success(f"Read {len(raw)} rows from {up.name}.")
                st.dataframe(raw.rename(columns={0: "Concentration", 1: "Exposed", 2: "Dead"}),
                             use_container_width=True, hide_index=True)
            except Exception as e:
                st.error(f"Could not read file: {e}")

    st.subheader("Control group")
    cc1, cc2, cc3 = st.columns([2, 1, 1])
    cc1.checkbox("A control group was tested (Abbott's correction is applied if animals died)", key="ctrl_use")
    cc2.number_input("Control exposed", min_value=0, step=1, key="ctrl_n", disabled=not ss.ctrl_use)
    cc3.number_input("Control dead", min_value=0, step=1, key="ctrl_d", disabled=not ss.ctrl_use)
    st.caption("A line with concentration 0 in your data is also treated as the control.")

    b1, b2, _ = st.columns([1, 1, 4])
    b1.button("Load example", on_click=cb_example, use_container_width=True)
    b2.button("Clear", on_click=cb_clear, use_container_width=True)

# --------------------------------------------------------------------------
# Analysis (runs on every rerun, cheap)
# --------------------------------------------------------------------------
doses, errs, ctrl_text = parse_text(data_text)
ctrl = None
if ss.ctrl_use and ss.ctrl_n > 0:
    ctrl = {"n": int(ss.ctrl_n), "d": int(ss.ctrl_d)}
    if ctrl["d"] > ctrl["n"]:
        errs.append("Control dead cannot exceed control exposed")
        ctrl = None
elif not ss.ctrl_use:
    ctrl = ctrl_text

res, res_err = None, None
if doses:
    out = analyze(doses, ctrl)
    if "error" in out:
        res_err = out["error"]
    else:
        res = out

meta = {"label": ss.lbl or "Sample", "exposure": ss.exp, "unit": ss.unit, "notes": ss.notes}

with tab_in:
    for e in errs:
        st.error(e)
    if res_err:
        st.error(res_err)
    if res:
        st.success(f"Data OK. LC50 = {fc(res['LC'][50]['est'])} {ss.unit}. See the Results tab.")

# --------------------------------------------------------------------------
# TAB 2: RESULTS
# --------------------------------------------------------------------------
with tab_res:
    if not res:
        st.info("Enter valid data in the **Data input** tab to see results.")
    else:
        m = res["LC"][50]
        k1, k2, k3, k4 = st.columns(4)
        k1.metric("LC50", f"{fc(m['est'])} {ss.unit}")
        k2.metric("95% limits", f"{fc(m['lo'])} – {fc(m['hi'])}" if math.isfinite(m["lo"]) else "–")
        k3.metric("Slope ± SE", f"{f3(res['b'])} ± {f3(res['se'])}")
        k4.metric(f"Chi-square (df {res['df']})", f3(res["chi"]), f"P = {f3(res['pchi'])}", delta_color="off")
        st.caption(equation(res))
        for w in res["warnings"]:
            st.warning(w)

        left, right = st.columns([5, 7])
        with left:
            st.markdown("**LC values**")
            st.dataframe(pd.DataFrame([{"LC value": f"LC{p}", f"Estimate ({ss.unit})": fc(v["est"]),
                                        "Lower 95%": fc(v["lo"]), "Upper 95%": fc(v["hi"])}
                                       for p, v in res["LC"].items()]),
                         hide_index=True, use_container_width=True)
            st.markdown("**Observed and fitted**")
            st.dataframe(pd.DataFrame([{
                "Conc.": fc(r["conc"]), "log10": round(r["x"], 3), "Exposed": r["n"], "Dead": r["dead"],
                "Observed %": round(r["p"] * 100, 1),
                "Probit": round(r["probit_obs"], 2) if r["probit_obs"] is not None else None,
                "Fitted %": round(r["fit"] * 100, 1)} for r in res["rows"]]),
                hide_index=True, use_container_width=True)
            st.caption("Observed % is corrected for control mortality when a control is given.")
        with right:
            mode = st.radio("Plot", ["Mortality % (S-curve)", "Probit line"], horizontal=True)
            png = make_chart(res, ss.unit, "s" if mode.startswith("Mortality") else "p")
            st.image(png, use_container_width=True)
            st.download_button("Download chart image", png, "lc50-curve.png", "image/png")

        st.divider()
        a1, a2, a3 = st.columns(3)
        if a1.button("💾 Save result to my account", type="primary", use_container_width=True):
            try:
                sb().table(TABLE).insert({
                    "user_id": user["id"],
                    "label": meta["label"], "exposure": meta["exposure"], "unit": meta["unit"],
                    "notes": meta["notes"],
                    "input_data": {"doses": doses, "control": ctrl},
                    "lc50": float(m["est"]), "lc50_lower": None if not math.isfinite(m["lo"]) else float(m["lo"]),
                    "lc50_upper": None if not math.isfinite(m["hi"]) else float(m["hi"]),
                    "slope": float(res["b"]), "chi_square": float(res["chi"]), "p_value": float(res["pchi"]),
                    "summary": summary_dict(res),
                }).execute()
                st.success("Saved. See the Saved results tab.")
            except Exception as e:
                st.error(f"Could not save: {e}")
        if a2.button("📄 Generate PDF report", use_container_width=True):
            with st.spinner("Building PDF..."):
                ss.pdf_bytes = build_pdf(res, meta, author=user["email"])
        if ss.get("pdf_bytes"):
            a3.download_button("⬇️ Download PDF", ss.pdf_bytes,
                               f"lc50-report-{(meta['label'] or 'sample').replace(' ', '_')}.pdf",
                               "application/pdf", use_container_width=True)
            st.caption("Click Generate PDF again after changing data so the report matches.")

# --------------------------------------------------------------------------
# TAB 3: SAVED RESULTS
# --------------------------------------------------------------------------
with tab_saved:
    top = st.columns([1, 5])
    top[0].button("🔄 Refresh")
    try:
        data = sb().table(TABLE).select("*").order("created_at", desc=True).execute().data
    except Exception as e:
        data = []
        st.error(f"Could not load saved results: {e}")

    if not data:
        st.info("No saved results yet.")
    else:
        def row(r):
            return {"ID": r["id"][:8], "Saved": r["created_at"][:16].replace("T", " "),
                    "Sample": r["label"], "Exposure": r.get("exposure"), "Unit": r.get("unit"),
                    "LC50": fc(r["lc50"]), "Lower 95%": fc(r["lc50_lower"] if r["lc50_lower"] is not None else float("nan")),
                    "Upper 95%": fc(r["lc50_upper"] if r["lc50_upper"] is not None else float("nan")),
                    "Slope": f3(r["slope"]), "P (fit)": f3(r["p_value"])}
        table = pd.DataFrame([row(r) for r in data])
        st.dataframe(table, hide_index=True, use_container_width=True)
        st.download_button("Download all as CSV", table.to_csv(index=False), "lc50-results.csv", "text/csv")

        st.markdown("**Open a saved result**")
        labels = {r["id"]: f"{r['created_at'][:16].replace('T', ' ')} · {r['label']} {r.get('exposure') or ''}" for r in data}
        pick = st.selectbox("Select", list(labels), format_func=lambda i: labels[i], label_visibility="collapsed")
        rec = next(r for r in data if r["id"] == pick)

        s1, s2, s3, s4 = st.columns(4)
        s1.button("Load into Data input", on_click=cb_load_saved, args=(rec,), use_container_width=True)

        # rebuild the analysis from the stored raw data for the PDF
        inp = rec["input_data"]
        saved_res = analyze(inp.get("doses", []), inp.get("control"))
        if "error" not in saved_res:
            if s2.button("Prepare PDF", use_container_width=True, key="prep_saved"):
                ss[f"pdf_{pick}"] = build_pdf(
                    saved_res, {"label": rec["label"], "exposure": rec.get("exposure") or "",
                                "unit": rec.get("unit") or "", "notes": rec.get("notes") or ""},
                    author=user["email"])
            if ss.get(f"pdf_{pick}"):
                s3.download_button("⬇️ Download PDF", ss[f"pdf_{pick}"], f"lc50-report-{pick[:8]}.pdf",
                                   "application/pdf", use_container_width=True)
        if s4.button("🗑 Delete", use_container_width=True):
            try:
                sb().table(TABLE).delete().eq("id", pick).execute()
                st.rerun()
            except Exception as e:
                st.error(f"Could not delete: {e}")
