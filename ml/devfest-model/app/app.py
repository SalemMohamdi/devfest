"""Streamlit entry point for the synthetic Transaction Forecast demo."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from datetime import datetime

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import psycopg
import streamlit as st
from psycopg_pool import PoolTimeout

from app.db import CHANNELS, ROOT, ZONE, accounts, app_transaction, application_pool, read_frame
from app.events import CALENDAR, DECLARED, VISIBILITIES
from app.features import HORIZONS, NOVEMBER
from app.gemini_assistant import GeminiAssistant, QuestionPlan, query_answer
from app.inference_service import InferenceService
from app.reports import event_calendar, latest_alerts, latest_forecasts, observations, qualified_metrics, scope_bank
from app.workflow import EventDraft, acknowledge, amend, decide, declare, save_rule

NOV_START, NOV_END = NOVEMBER[0], NOVEMBER[-1]
OCT_START = pd.Timestamp("2026-10-01", tz=ZONE)
OCT_REPLAY_END = OCT_START + pd.Timedelta(hours=719)
COLOR = {1: "#127d83", 24: "#245ed2", 168: "#8d51ad"}
BAND = {1: "rgba(18,125,131,.13)", 24: "rgba(36,94,210,.16)", 168: "rgba(141,81,173,.13)"}
STATUS = {"confirmé": "#245ed2", "estimé": "#cc842f", "proposé": "#ab8dbc",
          "approuvé": "#127d83", "en_attente": "#9f55a9", "rejeté": "#bc5260"}


@st.cache_resource
def db_pool():
    return application_pool()


@st.cache_resource
def inference():
    return InferenceService()


@st.cache_resource
def gemini():
    return GeminiAssistant()


def local_axis(values):
    return pd.to_datetime(values, utc=True).dt.tz_convert(ZONE).dt.tz_localize(None)


def data_table(frame, **kwargs):
    display = frame.copy()
    for name in display:
        if pd.api.types.is_datetime64_any_dtype(display[name]):
            display[name] = display[name].map(lambda t: t.isoformat() if pd.notna(t) else "")
        elif name.endswith("_id") and display[name].dtype == object:
            display[name] = display[name].map(lambda v: str(v) if pd.notna(v) else "")
    st.dataframe(display, hide_index=True, width="stretch", **kwargs)


def chart_style(fig, height=405):
    fig.update_layout(height=height, paper_bgcolor="white", plot_bgcolor="white", font_color="#243650",
                      margin=dict(l=24, r=25, t=38, b=24), hovermode="x unified",
                      legend=dict(orientation="h", y=1.12, x=0, font=dict(size=11)))
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(gridcolor="#e6edf7", zerolinecolor="#e6edf7")
    return fig


def forecast_chart(forecasts, observed=None, published=None):
    fig = go.Figure()
    if observed is not None and not observed.empty:
        grouped = observed.groupby("timestamp_hour")
        summary = grouped.tx_count.sum(min_count=1).mask(grouped.is_missing_telemetry.any()).reset_index()
        fig.add_scatter(x=local_axis(summary.timestamp_hour), y=summary.tx_count.astype(float),
                        name="Observed", line=dict(color="#23334f", width=1.5))
    if published is not None and not published.empty:
        summary = published.groupby("timestamp_hour").tx_p50.sum().reset_index()
        fig.add_scatter(x=local_axis(summary.timestamp_hour), y=summary.tx_p50, name="Published P50",
                        line=dict(color="#52627c", width=2, dash="dash"))
    for horizon, rows in forecasts.groupby("horizon_hours", sort=True):
        stats = rows.groupby("timestamp_hour")[["tx_p10", "tx_p50", "tx_p90", "tx_p99"]].sum().reset_index()
        x = local_axis(stats.timestamp_hour)
        fig.add_scatter(x=x, y=stats.tx_p10, line=dict(width=0), showlegend=False, hoverinfo="skip")
        fig.add_scatter(x=x, y=stats.tx_p90, line=dict(width=0), fill="tonexty", fillcolor=BAND[horizon],
                        name=f"+{horizon}h P10–P90", hovertemplate="%{y:,.0f} tx/h (P90)<extra></extra>")
        fig.add_scatter(x=x, y=stats.tx_p50, name=f"+{horizon}h P50", line=dict(color=COLOR[horizon], width=1.5),
                        customdata=stats[["tx_p10", "tx_p90", "tx_p99"]],
                        hovertemplate="P50 %{y:,.0f} · P10–P90 %{customdata[0]:,.0f}–%{customdata[1]:,.0f}"
                                      " · P99 %{customdata[2]:,.0f}<extra></extra>")
    fig.update_yaxes(title_text="Transactions/hour")
    fig.update_xaxes(title_text="Local time (UTC+01:00)")
    return chart_style(fig)


def filters_for_events(frame, event_rows, category):
    if category == "All events" or frame.empty:
        return frame
    mask = pd.Series(False, index=frame.index)
    for event in event_rows.loc[event_rows.category.eq(category) &
                                event_rows.validation_status.isin(["confirmé", "estimé", "approuvé"])].itertuples():
        selected = frame.timestamp_hour.between(event.start_datetime, event.end_datetime)
        selected &= frame.channel.isin(event.channels_concerned.split(","))
        if event.bank_id and event.visibility == "organisation_uniquement":
            selected &= frame.bank_id.eq(event.bank_id)
        mask |= selected
    return frame.loc[mask]


def explorer(account, bank):
    st.subheader("Forecast & observed")
    replay = st.toggle("Accelerated demo replay · October 2026", value=False)
    default = (OCT_START.date(), OCT_REPLAY_END.date()) if replay else (datetime(2026, 10, 25).date(), NOV_END.date())
    filters = st.columns([1.8, 1, 1.2, 1.4])
    earliest = OCT_START.date() if replay else datetime(2025, 1, 1).date()
    period = filters[0].date_input("Period", default, min_value=earliest, max_value=NOV_END.date(), key=f"period-{replay}")
    channel = filters[1].selectbox("Channel", ["All channels", *CHANNELS])
    selected = filters[2].multiselect("Forecast horizons", HORIZONS, default=[24], format_func=lambda h: f"+{h}h")
    category = filters[3].selectbox("Event category", ["All events", *CALENDAR, *DECLARED])
    if not isinstance(period, tuple) or len(period) != 2 or not selected:
        st.info("Select a date range and a forecast horizon.")
        return
    start = pd.Timestamp(period[0], tz=ZONE)
    end = pd.Timestamp(period[1], tz=ZONE) + pd.Timedelta(hours=23)
    reveal = end
    if replay:
        day = st.slider("Reveal observed history through October day", 1, 30, 30)
        reveal = min(end, OCT_START + pd.Timedelta(hours=24 * day - 1))
    channel = None if channel == "All channels" else channel
    with app_transaction(account, pool=db_pool()) as conn:
        forecast = latest_forecasts(conn, start, end, selected, bank, channel, replay=replay)
        observed = observations(conn, start, reveal, bank, channel)
        alerts = latest_alerts(conn, start, end, selected, bank, channel, replay=replay)
        events = event_calendar(conn) if category != "All events" else None
    forecast = filters_for_events(forecast, events, category)
    observed = filters_for_events(observed, events, category)
    first_horizon = forecast.loc[forecast.horizon_hours.eq(min(selected))]
    peak = first_horizon.groupby("timestamp_hour")[["tx_p10", "tx_p50", "tx_p90"]].sum()
    a, b, c = st.columns(3)
    if not peak.empty:
        top = peak.loc[peak.tx_p50.idxmax()]
        a.metric(f"Peak estimate · +{min(selected)}h", f"{top.tx_p50:,.0f} tx/h")
        b.metric("Estimated range at peak (tx/h)", f"{top.tx_p10:,.0f}–{top.tx_p90:,.0f}")
    else:
        a.metric("Peak estimate", "—")
        b.metric("Estimated range", "—")
    c.metric("Expected Volume Peak alerts", int(alerts.alert_category.eq("expected_volume_peak").sum()))
    if forecast.empty and observed.empty:
        st.info("No data matches the selected filters.")
    else:
        st.plotly_chart(forecast_chart(forecast, observed), width="stretch", config={"displaylogo": False})
        st.caption("Forecasts are statistical estimates. Aggregate bands sum channel quantiles. Gaps indicate incomplete telemetry.")


def declaration_fields(account, bank, draft, revision):
    default_bank = bank or "BNK_01"
    allowed = [account.bank_id] if account.bank_id else [f"BNK_0{i}" for i in range(1, 6)]
    current = draft.bank_id if draft else default_bank
    with st.form(f"declare-{account.user_id}-{revision}"):
        a, b = st.columns(2)
        selected_bank = a.selectbox("Declaring bank", allowed, index=allowed.index(current))
        title = b.text_input("Event title", draft.title if draft else "", max_chars=160)
        kind = a.selectbox("Event type", DECLARED, index=DECLARED.index(draft.event_type) if draft else 0)
        impact = b.selectbox("Estimated impact", ["faible", "moyen", "élevé"],
                             index=["faible","moyen","élevé"].index(draft.declared_impact) if draft else 1)
        start = a.text_input("Start · ISO 8601", draft.start_datetime.isoformat() if draft else "2026-11-18T08:00:00+01:00")
        end = b.text_input("End · ISO 8601", draft.end_datetime.isoformat() if draft else "2026-11-18T18:00:00+01:00")
        channels = a.multiselect("Affected channels", CHANNELS, default=draft.channels if draft else ["MOBILE", "ECOMMERCE"])
        visibility = b.selectbox("Visibility", VISIBILITIES, index=VISIBILITIES.index(draft.visibility) if draft else 0)
        description = st.text_area("Synthetic description", draft.description if draft else "", max_chars=600)
        reviewed = st.checkbox("I reviewed the dates, channels and visibility")
        sent = st.form_submit_button("Submit declaration", type="primary")
    if sent and not reviewed:
        st.warning("Confirm your review before submitting.")
    if sent and reviewed:
        model = EventDraft(bank_id=selected_bank, title=title, event_type=kind, start_datetime=start,
                           end_datetime=end, channels=channels, declared_impact=impact, description=description,
                           visibility=visibility)
        with app_transaction(account, pool=db_pool(), read_only=False) as conn:
            row, result = declare(conn, account, model, inference())
        st.session_state.pop(f"draft-{account.user_id}", None)
        record_mutation(account, row, result)


def show_mutation(row, result):
    st.success(f"{row['title']} · {row['validation_status']} · {row['declared_event_id']}")
    if result:
        st.caption(f"{result['forecasts']:,} scenario estimates · {result['alerts']:,} alerts · {result['seconds']:.2f}s refresh")


def record_mutation(account, row, result):
    feedback = {key: result[key] for key in ("forecasts", "alerts", "seconds")} if result else None
    st.session_state[f"event-feedback-{account.user_id}"] = (row, feedback)
    st.rerun()


def events_view(account, bank):
    st.subheader("Event calendar")
    feedback = st.session_state.pop(f"event-feedback-{account.user_id}", None)
    if feedback:
        show_mutation(*feedback)
    with app_transaction(account, pool=db_pool()) as conn:
        calendar = event_calendar(conn)
        declared = read_frame(conn, "SELECT * FROM raw_declared_events ORDER BY start_datetime DESC")
        audit = read_frame(conn, "SELECT * FROM raw_event_audit_log ORDER BY action_timestamp DESC, audit_id DESC")
    browse, submit, review = st.tabs(["Calendar", "Declare event", "Validation & audit"])
    with browse:
        period = st.radio("Calendar window", ["November", "October", "2026 calendar"], horizontal=True)
        start, end = {"November": (NOV_START, NOV_END), "October": (OCT_START, OCT_START + pd.Timedelta(days=31)),
                      "2026 calendar": (pd.Timestamp("2026-01-01", tz=ZONE), pd.Timestamp("2026-12-31T23:00", tz=ZONE))}[period]
        visible = calendar[(calendar.end_datetime >= start) & (calendar.start_datetime <= end)].copy()
        if bank and account.bank_id is None:
            visible = visible[visible.bank_id.isna() | visible.bank_id.eq(bank)]
        if not visible.empty:
            visible["Starts"] = local_axis(visible.start_datetime)
            visible["Ends"] = local_axis(visible.end_datetime)
            visible["Scope"] = visible.bank_id.fillna("Central calendar")
            fig = px.timeline(visible, x_start="Starts", x_end="Ends", y="Scope", color="validation_status",
                              hover_name="title", hover_data=["event_id", "category", "channels_concerned"],
                              color_discrete_map=STATUS, labels={"validation_status": "Status"})
            fig.update_xaxes(range=[start.tz_localize(None), end.tz_localize(None)])
            st.plotly_chart(chart_style(fig, 330), width="stretch", config={"displaylogo": False})
        data_table(visible[["event_id","title","category","bank_id","validation_status","confidence_level","start_datetime","end_datetime"]])
    with submit:
        assistant = gemini()
        draft_key, revision_key = f"draft-{account.user_id}", f"draft-revision-{account.user_id}"
        if assistant.enabled:
            with st.expander("Draft with Gemini"):
                text = st.text_area("Describe a synthetic event in French, English or Darija", key=f"draft-prompt-{account.user_id}",
                                    placeholder="Campagne Sonelgaz mobile et e-commerce du 18 au 20 novembre pour BNK_01, impact élevé")
                if st.button("Draft for review"):
                    try:
                        st.session_state[draft_key] = assistant.draft(text, account)
                        st.session_state[revision_key] = st.session_state.get(revision_key, 0) + 1
                    except (ValueError, PermissionError):
                        st.error("Check the synthetic text, dates and authorized bank.")
                    except Exception:
                        st.error("Gemini could not produce a structured draft.")
        else:
            st.caption("Add GEMINI_API_KEY in .env to enable draft assistance.")
        try:
            declaration_fields(account, bank, st.session_state.get(draft_key), st.session_state.get(revision_key, 0))
        except (ValueError, PermissionError, psycopg.Error) as error:
            st.error(f"Declaration could not be saved. {str(error).splitlines()[0]}")
    with review:
        own = declared if account.bank_id is None else declared.loc[declared.bank_id.eq(account.bank_id)]
        pending = own.loc[own.validation_status.eq("en_attente")].set_index("declared_event_id")
        if not pending.empty:
            event_id = st.selectbox("Pending declaration", pending.index, format_func=lambda value: f"{value} · {pending.at[value,'title']}")
            target = pending.loc[event_id]
            columns = st.columns(3)
            if columns[0].button("Preview pending estimate"):
                with app_transaction(account, pool=db_pool()) as conn:
                    result = inference().calculate(conn, account, start=target.start_datetime, end=target.end_datetime,
                                                   bank_id=target.bank_id, pending=(event_id,), horizons=(24,))
                    prior = latest_forecasts(conn, target.start_datetime, target.end_datetime, [24], target.bank_id)
                if result.empty:
                    st.info("This event falls outside the November forecast.")
                else:
                    st.plotly_chart(forecast_chart(result, published=prior), width="stretch")
                    st.caption("Pending-event scenario · estimated uncertainty band · review state unchanged")
            if account.can_review:
                approved = columns[1].button("Approve", type="primary")
                rejected = columns[2].button("Reject")
                if approved or rejected:
                    with app_transaction(account, pool=db_pool(), read_only=False) as conn:
                        row, result = decide(conn, account, event_id, "approuvé" if approved else "rejeté", inference())
                    record_mutation(account, row, result)
        else:
            st.info("No pending declarations in the active scope.")
        editable = own if account.can_review else own.loc[own.created_by.eq(account.user_id) & own.validation_status.eq("en_attente")]
        if not editable.empty:
            with st.expander("Amend dates or impact"):
                lookup = editable.set_index("declared_event_id")
                selected = st.selectbox("Declaration to amend", lookup.index, format_func=lambda value: f"{value} · {lookup.at[value,'title']}")
                item = lookup.loc[selected]
                with st.form(f"edit-{selected}"):
                    start = st.text_input("New start", item.start_datetime.isoformat())
                    end = st.text_input("New end", item.end_datetime.isoformat())
                    impact = st.selectbox("New estimated impact", ["faible","moyen","élevé"],
                                          index=["faible","moyen","élevé"].index(item.declared_impact))
                    update = st.form_submit_button("Save amendment")
                if update:
                    begin, finish = datetime.fromisoformat(start), datetime.fromisoformat(end)
                    if begin.tzinfo is None or finish.tzinfo is None:
                        st.error("Enter dates with the +01:00 offset.")
                    else:
                        with app_transaction(account, pool=db_pool(), read_only=False) as conn:
                            row, result = amend(conn, account, selected, begin, finish, impact, inference())
                        record_mutation(account, row, result)
        st.markdown("#### Audit trail")
        data_table(audit[["action_timestamp","entity_id","action","actor_user_id","field_changed","old_value","new_value"]], height=315)


def alert_view(account, bank):
    st.subheader("Alerts & risk")
    a, b, c = st.columns(3)
    period = a.selectbox("Window", ["November", "October replay"])
    horizon = b.radio("Horizon", HORIZONS, index=1, format_func=lambda v: f"+{v}h", horizontal=True)
    history = c.toggle("Include superseded alerts", value=False)
    start, end = (OCT_START, OCT_REPLAY_END) if period != "November" else (NOV_START, NOV_END)
    with app_transaction(account, pool=db_pool()) as conn:
        data = latest_alerts(conn, start, end, [horizon], bank, replay=period != "November", history=history)
        rules = read_frame(conn, "SELECT * FROM alert_rules ORDER BY bank_id, channel NULLS FIRST")
    for column, name in zip(st.columns(3), ("Expected Volume Peak", "Capacity Overload Risk", "Unusual Deviation")):
        column.metric(name if name != "Capacity Overload Risk" else "Nominal bank capacity risk",
                      int(data.display_label.eq(name).sum()))
    if not data.empty:
        notice = data.rename(columns={
            "tx_p10": "P10 (tx/h)", "tx_p90": "P90 (tx/h)",
            "capacity_utilization_p90_pct": "Estimated bank utilization P90 (%)",
            "capacity_utilization_observed_pct": "Observed bank utilization (%)",
        })
        data_table(notice.reindex(columns=[
            "timestamp_hour", "bank_id", "channel", "display_label", "priority", "P10 (tx/h)", "P90 (tx/h)",
            "Estimated bank utilization P90 (%)", "Observed bank utilization (%)", "acknowledged_at",
        ]), height=335)
        lookup = data.set_index("alert_id")
        alert_id = st.selectbox("Inspect alert", lookup.index,
            format_func=lambda i: f"{lookup.at[i, 'bank_id']} · {lookup.at[i, 'display_label']} · {lookup.at[i, 'timestamp_hour']:%d %b %H:%M}")
        item = lookup.loc[alert_id]
        st.markdown(f"**{item.display_label} · {item.priority}**")
        st.write(item.reason)
        if pd.notna(item.top_event_driver):
            st.caption(f"Estimated event driver · {item.top_event_driver}")
        if pd.notna(item.estimated_event_uplift_pct):
            st.caption(f"Estimated event difference {item.estimated_event_uplift_pct:+.1f}% · "
                       f"scenario range [{item.uplift_p10_pct:+.1f}%, {item.uplift_p90_pct:+.1f}%]")
        st.write(item.suggested_verification_action)
        if pd.isna(item.acknowledged_at) and st.button("Acknowledge alert"):
            with app_transaction(account, pool=db_pool(), read_only=False) as conn:
                acknowledge(conn, account, alert_id)
            st.rerun()
    else:
        st.info("No alerts match the active filters.")
    with st.expander("Alert thresholds", expanded=False):
        rule_bank = bank or st.selectbox("Rule bank", sorted(rules.bank_id.unique()))
        channel = st.selectbox("Rule scope", ["Bank total", *CHANNELS])
        selected = rules.loc[rules.bank_id.eq(rule_bank) & (rules.channel.isna() if channel == "Bank total" else rules.channel.eq(channel))]
        if selected.empty:
            st.info("No threshold is configured in this scope.")
            return
        current = selected.iloc[0]
        disabled = not account.can_review
        with st.form(f"rules-{rule_bank}-{channel}"):
            absolute = st.slider("Absolute threshold (tx/h, 0 = off)", 0, 25000,
                                 int(current.absolute_tx_per_hour) if pd.notna(current.absolute_tx_per_hour) else 0, disabled=disabled)
            relative = st.slider("Relative surge (%, 0 = off)", 0, 150,
                                 int(current.relative_surge_pct) if pd.notna(current.relative_surge_pct) else 0, disabled=disabled)
            warning = critical = None
            if channel == "Bank total":
                use_capacity = st.checkbox("Compare with nominal bank capacity",
                                           value=pd.notna(current.capacity_warning_pct), disabled=disabled)
                warning_default = int(current.capacity_warning_pct) if pd.notna(current.capacity_warning_pct) else 75
                critical_default = int(current.capacity_critical_pct) if pd.notna(current.capacity_critical_pct) else 95
                warning = st.slider("Nominal capacity warning (%)", 40, 120, warning_default, disabled=disabled)
                critical = st.slider("Nominal capacity critical P50 (%)", 50, 130, critical_default, disabled=disabled)
                if not use_capacity:
                    warning = critical = None
            enabled = st.checkbox("Rule enabled", value=bool(current.enabled), disabled=disabled)
            apply = st.form_submit_button("Save thresholds", disabled=disabled)
        st.caption("Saved thresholds apply to the next scenario refresh.")
        if apply:
            with app_transaction(account, pool=db_pool(), read_only=False) as conn:
                save_rule(conn, account, rule_bank, None if channel == "Bank total" else channel,
                          absolute, relative, warning, critical, enabled)
            st.success("Alert threshold saved.")


def quality_view(account, bank):
    st.subheader("Model quality")
    with app_transaction(account, pool=db_pool()) as conn:
        metrics = qualified_metrics(conn, bank)
    fold = st.selectbox("Validation fold", ["F4 Oct", "F3 Sep", "F2 Jun", "F1 Mar"])
    channel = st.selectbox("Benchmark channel", ["All channels", *CHANNELS])
    rows = metrics.loc[metrics.fold.eq(fold) & metrics.slice.eq("all") &
                       (metrics.channel.isna() if channel == "All channels" else metrics.channel.eq(channel))].copy()
    calibrated = rows.loc[rows.model.eq("Ensemble + CQR")]
    ensemble = calibrated if not calibrated.empty else rows.loc[rows.model.eq("Ensemble")]
    for column, h in zip(st.columns(3), HORIZONS):
        part = ensemble[ensemble.horizon_hours.eq(h)]
        if not part.empty:
            row = part.iloc[0]
            column.metric(f"+{h}h WAPE", f"{row.wape:.1%}")
            column.caption(f"MASE {row.mase:.3f} · coverage {row.picp:.1%}")
    if not rows.empty:
        fig = px.bar(rows, x="horizon_hours", y="wape", color="model", barmode="group",
                     color_discrete_sequence=["#245ed2","#168990","#cd853c","#985cb0","#bd596e","#61728f"],
                     labels={"horizon_hours":"Horizon (hours)", "wape":"WAPE", "model":"Model"})
        fig.update_xaxes(type="category")
        fig.update_yaxes(tickformat=".0%")
        st.plotly_chart(chart_style(fig, 335), width="stretch", config={"displaylogo": False})
    combined = rows.peak_precision + rows.peak_recall
    rows["peak_f1"] = (2 * rows.peak_precision * rows.peak_recall / combined).mask(combined.eq(0), 0)
    data_table(rows[["horizon_hours","model","n","wape","mase","wql","picp","peak_recall","peak_precision","peak_f1",
                     "peak_pr_auc","false_alarm_rate"]])


def assistant_view(account, bank):
    st.subheader("Forecast assistant")
    assistant = gemini()
    if assistant.enabled:
        with st.form(f"ask-{account.user_id}"):
            question = st.text_area("Ask about peaks, high-priority alerts or model quality", max_chars=1200,
                                    placeholder="What is the next Expected Volume Peak?")
            ask = st.form_submit_button("Ask Gemini", type="primary")
        if ask:
            try:
                st.markdown(assistant.ask(question, account, pool=db_pool()))
            except (ValueError, PermissionError):
                st.error("Ask about synthetic data in the active bank scope.")
            except Exception:
                st.error("The structured Gemini request could not be completed.")
    else:
        st.caption("Gemini becomes available with GEMINI_API_KEY. The same scoped reports are available below.")
    query = st.radio("Preset report", ["next_peak", "high_alerts", "model_quality"],
                     format_func=lambda s: {"next_peak":"Next expected peak", "high_alerts":"High-priority alerts", "model_quality":"Model quality"}[s])
    if st.button("Run scoped report"):
        st.markdown(query_answer(QuestionPlan(report=query, bank_id=bank), account, pool=db_pool()))


def main():
    st.set_page_config(page_title="Transaction Forecast", page_icon="📈", layout="wide")
    st.html(f"<style>{(ROOT / 'app/style.css').read_text(encoding='utf-8')}</style>")
    people = accounts()
    with st.sidebar:
        st.html('<div class="tf-brand">SATIM / GDG ALGIERS</div>')
        selected = st.selectbox("Demo account", list(people), format_func=lambda key: f"{key} · {people[key].bank_id or 'SATIM'}")
        account = people[selected]
        st.caption(account.role.replace("_", " "))
        page = st.radio("Workspace", ["Forecast explorer", "Event calendar", "Alerts & risk", "Model quality", "Assistant"])
        choices = ["All banks", *[f"BNK_0{i}" for i in range(1,6)]]
        bank = account.bank_id or st.selectbox("Bank scope", choices, index=1)
        st.caption("Synthetic demo accounts · Africa/Algiers")
    bank = scope_bank(account, None if bank == "All banks" else bank)
    st.html('<section class="tf-masthead"><div class="tf-kicker">DEVFEST ALGIERS 2026</div>'
            '<h1>Transaction Forecast</h1><p>Payment volume estimates · Africa/Algiers (UTC+01:00)</p></section>')
    views = {"Forecast explorer": explorer, "Event calendar": events_view, "Alerts & risk": alert_view,
             "Model quality": quality_view, "Assistant": assistant_view}
    try:
        views[page](account, bank)
    except (PoolTimeout, psycopg.OperationalError, FileNotFoundError, RuntimeError):
        st.error("The demo data connection or final artifacts are unavailable. Run stages 1–6 and configure .env.")
    except (ValueError, PermissionError, psycopg.Error) as error:
        st.error(str(error).splitlines()[0])


if __name__ == "__main__":
    main()
