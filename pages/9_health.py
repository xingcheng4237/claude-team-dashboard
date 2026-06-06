import os
from pathlib import Path

import streamlit as st

from lib.sidebar import render_sidebar
from lib.settings import load_settings

st.set_page_config(page_title="Health Check", page_icon="🩺", layout="wide")
render_sidebar()
st.markdown("<h1>Health Check</h1>", unsafe_allow_html=True)
st.caption("Diagnostics for all integrations and configuration. Run this when something looks wrong.")

_run_checks = st.button("🔄 Re-run checks", help="Runs network checks (Slack, webhook). Other checks always run.")

st.divider()

_results: list[tuple[str, str, str]] = []  # (label, status, detail)

# 1. Admin API key
_admin_key = st.session_state.get("admin_key", "").strip()
if not _admin_key:
    _results.append(("Admin API key", "❌ Missing", "Enter key in sidebar or set ANTHROPIC_ADMIN_KEY in .env"))
elif not _admin_key.startswith("sk-ant-admin"):
    _results.append(("Admin API key", "⚠️ Wrong format", "Key should start with `sk-ant-admin`"))
else:
    try:
        from lib.admin_api import validate_key
        _ok, _msg = validate_key(_admin_key)
        _results.append(("Admin API key", "✅ Valid" if _ok else "❌ Invalid", _msg))
    except Exception as exc:
        _results.append(("Admin API key", "❌ Error", str(exc)))

# 2. .env file
_env_path = Path(__file__).parent.parent / ".env"
if _env_path.exists():
    _results.append((".env file", "✅ Present", str(_env_path)))
else:
    _results.append((".env file", "⚠️ Missing", "Create .env with ANTHROPIC_ADMIN_KEY (see README)"))

# 3. identity_map.yaml
_map_path = Path(__file__).parent.parent / "identity_map.yaml"
if _map_path.exists():
    try:
        from lib.identity import load_identity_map
        _imap = load_identity_map()
        _results.append(("Identity map", "✅ Loaded", f"{len(_imap)} entries in identity_map.yaml"))
    except Exception as exc:
        _results.append(("Identity map", "❌ Parse error", str(exc)))
else:
    _results.append(("Identity map", "⚠️ Not configured", "Create identity_map.yaml to enable the People page"))

# 4. Settings file
_settings_path = Path(__file__).parent.parent / ".dashboard_settings.json"
_s = load_settings()
if _settings_path.exists():
    _results.append(("Settings file", "✅ Present", str(_settings_path)))
else:
    _results.append(("Settings file", "ℹ️ Not created yet", "Will be created on first Save in Settings page"))

# 5. Slack webhook
_slack_url = _s.get("slack_webhook_url", "").strip() or os.environ.get("SLACK_WEBHOOK_URL", "").strip()
if not _slack_url:
    _results.append(("Slack webhook", "⚠️ Not configured", "Set in Settings page or SLACK_WEBHOOK_URL env var"))
elif _run_checks:
    try:
        from lib.notify import send_slack
        send_slack(_slack_url, "🩺 Claude Dashboard health check ping — ignore.")
        _results.append(("Slack webhook", "✅ Reachable", "Test message sent successfully"))
    except Exception as exc:
        _results.append(("Slack webhook", "❌ Unreachable", str(exc)))
else:
    _results.append(("Slack webhook", "✅ Configured", "Click 'Re-run checks' to send a test ping"))

# 6. Outbound webhook
_wh_url = _s.get("webhook_url", "").strip()
if not _wh_url:
    _results.append(("Outbound webhook", "ℹ️ Not configured", "Optional — set in Settings to enable alert forwarding"))
elif _run_checks:
    try:
        from lib.notify import send_webhook
        send_webhook(_wh_url, {"type": "health_check", "status": "ok"})
        _results.append(("Outbound webhook", "✅ Reachable", f"POST to {_wh_url[:40]}... succeeded"))
    except Exception as exc:
        _results.append(("Outbound webhook", "❌ Unreachable", str(exc)))
else:
    _results.append(("Outbound webhook", "✅ Configured", "Click 'Re-run checks' to send a test ping"))

# 7. Auto-refresh package
_refresh_secs = int(_s.get("auto_refresh_secs", 0))
if _refresh_secs > 0:
    try:
        import streamlit_autorefresh  # noqa: F401
        _results.append(("streamlit-autorefresh", "✅ Installed", f"Auto-refresh set to {_refresh_secs}s"))
    except ImportError:
        _results.append(("streamlit-autorefresh", "❌ Not installed",
                         "Run: pip install streamlit-autorefresh  (required for auto-refresh)"))
else:
    _results.append(("streamlit-autorefresh", "ℹ️ Disabled", "Enable auto-refresh in Settings"))

# 8. Alert log
_log_path = Path(__file__).parent.parent / ".alert_history.jsonl"
if _log_path.exists():
    try:
        from lib.alert_log import load_alert_history
        _hist = load_alert_history(n=5)
        _results.append(("Alert history log", "✅ Present", f"{len(_hist)} recent entries in .alert_history.jsonl"))
    except Exception as exc:
        _results.append(("Alert history log", "❌ Error", str(exc)))
else:
    _results.append(("Alert history log", "ℹ️ Empty", "Will be created when first alert fires"))

# --- Render results ---
_pass = sum(1 for _, s, _ in _results if s.startswith("✅"))
_warn = sum(1 for _, s, _ in _results if s.startswith("⚠️"))
_fail = sum(1 for _, s, _ in _results if s.startswith("❌"))

if _fail:
    st.error(f"{_fail} check(s) failed — see details below.")
elif _warn:
    st.warning(f"All critical checks passed · {_warn} warning(s).")
else:
    st.success(f"All {_pass} checks passed.")

st.divider()

for label, status, detail in _results:
    col_a, col_b, col_c = st.columns([2, 1.5, 4])
    col_a.write(f"**{label}**")
    col_b.write(status)
    col_c.caption(detail)
