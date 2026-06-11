import streamlit as st
import datetime
import time
import os
import sys
import threading

# Add src to path if needed to import main
sys.path.append(os.path.dirname(__file__))
from main import run_agent  # ייבוא לוגיקת הסריקה מתוך main.py

# קבצי עזר לסנכרון מצב
LOCK_FILE = "agent.lock"
RUNTIME_LOG_FILE = "agent_runtime.log"

# הגדרת עמוד בסיסית
st.set_page_config(page_title="Autonomous Agent UI", page_icon="🤖", layout="centered")

# 1. בורר שפה
lang = st.selectbox("🌐 Choose Language / בחרי שפה:", ["עברית", "English"])

# 2. מילון תרגומים
strings = {
    "עברית": {
        "title": "🤖 סוכן ניהול יומן ומיילים אוטונומי",
        "subtitle": "מערכת ניהול לוז חכמה מבוססת Gemini API - פרויקט מצטיין BIU",
        "settings_hdr": "⚙️ הגדרות תפעול ואבטחה",
        "api_label": "מפתח Gemini API (נטען אוטומטית מהסביבה):",
        "api_error": "אנא ודאי שמפתח ה-API קיים לפני ההפעלה.",
        "slider_label": "בחרי את שעות הפעילות הרציפה של הסוכן (במהלך יום העבודה):",
        "special_hours_hdr": "**🔄 שעות איסוף מרוכזות (מחוץ לשעות העבודה):**",
        "night_label": "שעת איסוף לילה:",
        "morning_label": "שעת איסוף בוקר:",
        "info_msg": "💡 הסוכן ירוץ בכל שעה עגולה בין {start}:00 ל-{end}:00. בנוסף, יתבצע איסוף מרוכז בשעות {r1}:00 ו-{r2}:00.",
        "btn_start": "התחלת האזנה אוטומטית מתוזמנת 🚀",
        "btn_stop": "הפסקת ריצת הסוכן 🛑",
        "btn_manual": "הפעל סריקת מיילים ידנית עכשיו 🔍",
        "msg_active": "🤖 מנגנון התזמון הופעל! הסוכן יסרוק את המייל ברקע בכל שעה עגולה.",
        "msg_persistent_active": "🟢 הסוכן פעיל ומאזין ברקע (גם לאחר רענון העמוד)",
        "msg_stopped": "🛑 האוטומציה הופסקה. הסוכן נמצא במצב כבוי.",
        "status_listening": "🟢 **הסוכן מאזין ברקע...** (זמן: {t}). ממתין לשעה עגולה לסריקה.",
        "status_running": "🔄 **מבצע סריקה ועיבוד מיילים כעת...**",
        "logs_hdr": "📋 לוח פעילות ולוגים בזמן אמת (Activity Logs):",
        "no_logs": "אין פעילות עדיין.",
        "toast_success": "הסריקה הסתיימה בהצלחה!",
    },
    "English": {
        "title": "🤖 Autonomous Calendar & Gmail Agent",
        "subtitle": "Smart Scheduling System based on Gemini API - BIU Excellence Project",
        "settings_hdr": "⚙️ Operational & Security Settings",
        "api_label": "Gemini API Key (auto-loaded from environment):",
        "api_error": "Please ensure the API key is provided before starting.",
        "slider_label": "Select continuous operational hours (during workday):",
        "special_hours_hdr": "**🔄 Batch Collection Hours (off-work):**",
        "night_label": "Night Collection Hour:",
        "morning_label": "Morning Collection Hour:",
        "info_msg": "💡 The agent will run every hour between {start}:00 and {end}:00. Additionally, batch collections at {r1}:00 and {r2}:00.",
        "btn_start": "Start Automated Listening 🚀",
        "btn_stop": "Stop Agent Execution 🛑",
        "btn_manual": "Run Manual Email Scan Now 🔍",
        "msg_active": "🤖 Scheduling activated! The agent will scan Gmail automatically every round hour.",
        "msg_persistent_active": "🟢 Agent is active and listening in background (persistent after refresh)",
        "msg_stopped": "🛑 Automation stopped. The agent is currently inactive.",
        "status_listening": "🟢 **Agent is listening in background...** (Time: {t}). Waiting for round hour.",
        "status_running": "🔄 **Executing email scan now...**",
        "logs_hdr": "📋 Activity Logs (Live Logs):",
        "no_logs": "No activity yet.",
        "toast_success": "Scan completed successfully!",
    }
}

t = strings[lang]

# 3. הזרקת CSS מותאם לכיווניות
if lang == "עברית":
    st.markdown("""
    <style>
    h1, h2, h3, p, label, .stMarkdown, div[data-testid="stMarkdownContainer"] p { direction: RTL !important; text-align: right !important; }
    .stTextInput input { text-align: left !important; direction: LTR !important; }
    pre { direction: LTR !important; text-align: left !important; }
    </style>
    """, unsafe_allow_html=True)
else:
    st.markdown("<style>h1, h2, h3, p, label, .stMarkdown { direction: LTR !important; text-align: left !important; }</style>", unsafe_allow_html=True)

# כותרות המערכת
st.title(t["title"])
st.write(t["subtitle"])
st.subheader(t["settings_hdr"])

# מפתח ה-API והגדרות
default_key = os.getenv("GEMINI_API_KEY", "")
gemini_key = st.text_input(t["api_label"], type="password", value=default_key, key=f"api_key_{lang}")
start_hour, end_hour = st.slider(t["slider_label"], 0, 24, (8, 18), key=f"work_hours_slider_{lang}")

# שעות איסוף מיוחדות
st.markdown(t["special_hours_hdr"])
col1, col2 = st.columns(2)
with col1:
    reset_hour_1 = st.number_input(t["night_label"], min_value=0, max_value=23, value=0, key=f"night_input_{lang}")
with col2:
    reset_hour_2 = st.number_input(t["morning_label"], min_value=0, max_value=23, value=7, key=f"morning_input_{lang}")

st.info(t["info_msg"].format(start=start_hour, end=end_hour, r1=reset_hour_1, r2=reset_hour_2))

# ניהול סטייט
if os.path.exists(LOCK_FILE):
    st.session_state.agent_active = True
else:
    st.session_state.agent_active = False

if "last_executed_hour" not in st.session_state:
    st.session_state.last_executed_hour = None

# כפתורי שליטה
col_run, col_stop = st.columns(2)

with col_run:
    if st.session_state.agent_active:
        st.success(t["msg_persistent_active"])
    else:
        if st.button(t["btn_start"], type="primary", use_container_width=True, key=f"btn_start_{lang}"):
            if not gemini_key:
                st.error(t["api_error"])
            else:
                os.environ["GEMINI_API_KEY"] = gemini_key
                with open(LOCK_FILE, "w") as f:
                    f.write(str(datetime.datetime.now()))
                st.session_state.agent_active = True
                st.rerun()

with col_stop:
    if st.button(t["btn_stop"], type="secondary", use_container_width=True, key=f"btn_stop_{lang}"):
        if os.path.exists(LOCK_FILE): os.remove(LOCK_FILE)
        st.session_state.agent_active = False
        st.rerun()

st.markdown("---")

# תצוגת לוגים בזמן אמת (Live Tailing)
st.subheader(t["logs_hdr"])
log_placeholder = st.empty()

def refresh_logs():
    if os.path.exists(RUNTIME_LOG_FILE):
        with open(RUNTIME_LOG_FILE, "r", encoding="utf-8") as f:
            lines = f.read().splitlines()
            
        clean_lines = []
        last_line = None
        for line in lines:
            line = line.strip()
            if not line:
                continue
            # מניעת כפילויות עוקבות של הודעות ואזהרות
            if line == last_line:
                continue
            clean_lines.append(line)
            last_line = line
            
        log_placeholder.code("\n".join(clean_lines), language="text")
    else:
        log_placeholder.caption(t["no_logs"])

refresh_logs()

# כפתור הפעלה ידנית - הזרמה מסונכרנת מקובץ ה-runtime
if st.button(t["btn_manual"], type="secondary", use_container_width=True, key=f"btn_manual_{lang}"):
    if not gemini_key:
        st.error(t["api_error"])
    else:
        os.environ["GEMINI_API_KEY"] = gemini_key
        
        # הרצה בת'רד נפרד כדי שה-UI יישאר פנוי לקריאת הלוגים
        agent_thread = threading.Thread(target=run_agent)
        agent_thread.start()
        
        # לולאת רענון הלוגים עד שהריצה מסתיימת
        while agent_thread.is_alive():
            refresh_logs()
            time.sleep(0.5)
            
        refresh_logs() # עדכון סופי
        st.success(t["toast_success"])

# לולאת ריצה מתוזמנת
if st.session_state.agent_active:
    now = datetime.datetime.now()
    current_hour = now.hour
    
    st.caption(t["status_listening"].format(t=now.strftime('%H:%M:%S')))
    
    is_valid_hour = (start_hour <= current_hour <= end_hour) or (current_hour in [reset_hour_1, reset_hour_2])
    is_trigger = is_valid_hour and (st.session_state.last_executed_hour != current_hour)
    
    if is_trigger:
        # הרצה בת'רד נפרד
        agent_thread = threading.Thread(target=run_agent)
        agent_thread.start()
        
        while agent_thread.is_alive():
            refresh_logs()
            time.sleep(0.5)
            
        # עדכון השעה שבוצעה רק לאחר סיום מוצלח
        st.session_state.last_executed_hour = current_hour
        st.rerun()
            
    time.sleep(2)
    st.rerun()
