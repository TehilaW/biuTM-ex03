# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "google-genai>=0.1.0",
#     "google-auth-oauthlib>=1.2.0",
#     "google-auth-httplib2>=0.2.0",
#     "google-api-python-client>=2.120.0",
#     "python-dotenv>=1.0.1",
#     "pydantic>=2.6.0"
# ]
# ///
#!/usr/bin/env python3
import os
import time
import datetime
import base64
from dotenv import load_dotenv
from pydantic import BaseModel, Field
from typing import Literal, Optional

# Google & Gemini Libraries
from google import genai
from google.genai import types
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from email.message import EmailMessage

# Load environment variables
load_dotenv()

# Scopes
SCOPES = [
    'https://www.googleapis.com/auth/gmail.modify',
    'https://www.googleapis.com/auth/calendar'
]

# ---------------------------------------------------------------------------
# Structured AI Model (Pydantic)
# ---------------------------------------------------------------------------
class EmailAnalysis(BaseModel):
    classification: Literal["MEETING_REQUEST", "GENERAL", "MISSING_TIME", "CONFLICT", "URGENT_CONFLICT", "ESCALATION_APPROVAL"]
    summary_of_intent: str = Field(description="Brief explanation in Hebrew of what the agent understood")
    sender_name: str = Field(description="Sender name")
    is_urgent: bool = Field(description="Whether the email is urgent")
    extracted_date: Optional[str] = Field(None, description="Date in YYYY-MM-DD format")
    start_time: Optional[str] = Field(None, description="Start time in HH:MM format")
    end_time: Optional[str] = Field(None, description="End time in HH:MM format")
    location_type: Literal["Google Meet", "Zoom", "Physical", "Unknown"]

# ---------------------------------------------------------------------------
# Service Initialization
# ---------------------------------------------------------------------------
def get_google_services():
    creds = None
    # נתיב יחסי שלא חושף שום פרט אישי ועובד בכל מחשב
    # מניח שתיקיית rmi-privet-google-client נמצאת באותה רמה של תיקיית הפרויקט
    token_path = os.path.join('..', 'rmi-privet-google-client', 'token.json')
    creds_path = os.path.join('..', 'rmi-privet-google-client', 'credentials.json')
    
    if os.path.exists(token_path):
        creds = Credentials.from_authorized_user_file(token_path, SCOPES)
        
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(creds_path, SCOPES)
            creds = flow.run_local_server(port=0)
        with open(token_path, 'w') as token:
            token.write(creds.to_json())
            
    gmail = build('gmail', 'v1', credentials=creds)
    calendar = build('calendar', 'v3', credentials=creds)
    return gmail, calendar

# ---------------------------------------------------------------------------
# Logic Helpers
# ---------------------------------------------------------------------------
RUNTIME_LOG_FILE = "agent_runtime.log"
ESCALATIONS_FILE = "active_escalations.json"
import json

def log_message(message):
    """Prints to terminal and appends to a local runtime log file for UI sync."""
    print(message, flush=True)
    try:
        with open(RUNTIME_LOG_FILE, "a", encoding="utf-8") as f:
            f.write(message + "\n")
            f.flush()
            os.fsync(f.fileno())
    except:
        pass

def save_escalation(thread_id, target_email, original_summary, original_event_id, urgent_sender, urgent_subject, start_iso, end_iso, location_type, original_start_time):
    try:
        escalations = {}
        if os.path.exists(ESCALATIONS_FILE):
            with open(ESCALATIONS_FILE, "r", encoding="utf-8") as f:
                escalations = json.load(f)
        escalations[target_email] = { # מפתח לפי אימייל המאשר או מזהה שרשור
            "thread_id": thread_id,
            "original_summary": original_summary,
            "original_event_id": original_event_id,
            "urgent_sender": urgent_sender,
            "urgent_subject": urgent_subject,
            "start_iso": start_iso,
            "end_iso": end_iso,
            "location_type": location_type,
            "original_start_time": original_start_time,
            "date_added": datetime.datetime.now().isoformat()
        }
        with open(ESCALATIONS_FILE, "w", encoding="utf-8") as f:
            json.dump(escalations, f, ensure_ascii=False, indent=2)
    except Exception as e:
        log_message(f"❌ שגיאה בשמירת מעקב הסלמה: {e}")

def get_escalation(sender_email):
    try:
        if os.path.exists(ESCALATIONS_FILE):
            with open(ESCALATIONS_FILE, "r", encoding="utf-8") as f:
                escalations = json.load(f)
                return escalations.get(sender_email)
    except: pass
    return None

def clear_escalation(sender_email):
    try:
        if os.path.exists(ESCALATIONS_FILE):
            with open(ESCALATIONS_FILE, "r", encoding="utf-8") as f:
                escalations = json.load(f)
            if sender_email in escalations:
                del escalations[sender_email]
                with open(ESCALATIONS_FILE, "w", encoding="utf-8") as f:
                    json.dump(escalations, f, ensure_ascii=False, indent=2)
    except: pass

# ---------------------------------------------------------------------------
# פונקציות עזר לניהול המיילים
# ---------------------------------------------------------------------------
def fetch_last_24h_emails(gmail_service, user_email):
    unprocessed_emails = []
    
    # 1. יצירת התווית המיוחדת ב-Gmail אם היא עדיין לא קיימת
    LABEL_NAME = "Processed_By_Agent"
    labels_results = gmail_service.users().labels().list(userId='me').execute()
    labels = labels_results.get('labels', [])
    agent_label_id = next((l['id'] for l in labels if l['name'] == LABEL_NAME), None)
    
    if not agent_label_id:
        label_body = {
            "name": LABEL_NAME,
            "labelListVisibility": "labelShow",
            "messageListVisibility": "show"
        }
        created_label = gmail_service.users().labels().create(userId='me', body=label_body).execute()
        agent_label_id = created_label['id']

    # 2. שליפת כל המיילים מהיממה האחרונה, תוך סינון מיילים שכבר יש להם את התווית שלנו
    query = f"newer_than:1d -label:{LABEL_NAME}"
    results = gmail_service.users().messages().list(userId='me', q=query).execute()
    messages = results.get('messages', [])
    
    import re
    
    for msg in messages:
        m_meta = gmail_service.users().messages().get(userId='me', id=msg['id'], format='full').execute()
        headers = m_meta['payload']['headers']
        subject = next((h['value'] for h in headers if h['name'] == 'Subject'), "No Subject")
        sender_raw = next((h['value'] for h in headers if h['name'] == 'From'), "Unknown")
        
        # חילוץ כתובת האימייל הנקייה בלבד
        match = re.search(r'<([^>]+)>', sender_raw)
        sender = match.group(1) if match else sender_raw
        
        snippet = m_meta['snippet']
        
        # Don't process our own replies
        if user_email.lower() in sender.lower() or "TM-ex03" in subject:
            continue

        unprocessed_emails.append({
            'id': msg['id'],
            'threadId': m_meta['threadId'],
            'subject': subject,
            'sender': sender,
            'body': snippet,
            'internalDate': int(m_meta['internalDate']),
            'label_id_to_add': agent_label_id
        })
    
    # מיון מהישן ביותר לחדש ביותר (כרונולוגי)
    unprocessed_emails.sort(key=lambda x: x['internalDate'])
    return unprocessed_emails

def mark_as_processed(gmail_service, msg_id, label_id):
    # הפונקציה הזו מסמנת את המייל כנקרא וגם מוסיפה לו את התווית הקבועה
    gmail_service.users().messages().batchModify(
        userId='me',
        body={
            'ids': [msg_id],
            'removeLabelIds': ['UNREAD'],
            'addLabelIds': [label_id]
        }
    ).execute()

def send_reply(gmail_service, to_email, thread_id, subject, body_text):
    """Sends a Hebrew reply."""
    try:
        message = EmailMessage()
        message.set_content(body_text)
        message['To'] = to_email
        message['Subject'] = f"Re: {subject}"
        if thread_id:
            message['In-Reply-To'] = thread_id
            message['References'] = thread_id

        encoded_message = base64.urlsafe_b64encode(message.as_bytes()).decode()
        body = {'raw': encoded_message}
        if thread_id:
            body['threadId'] = thread_id
            
        gmail_service.users().messages().send(userId='me', body=body).execute()
        log_message(f"📤 נשלח מייל תשובה אל {to_email}")
    except Exception as e:
        log_message(f"❌ שגיאה בשליחת מייל: {e}")

def is_slot_free(calendar_service, start_iso, end_iso):
    body = {"timeMin": start_iso, "timeMax": end_iso, "items": [{"id": "primary"}]}
    res = calendar_service.freebusy().query(body=body).execute()
    busy = res.get('calendars', {}).get('primary', {}).get('busy', [])
    return len(busy) == 0

def find_alt_slot(calendar_service, date_str, start_time):
    search_start = datetime.datetime.fromisoformat(f"{date_str}T{start_time}:00")
    for offset in range(1, 6):
        alt_start = search_start + datetime.timedelta(hours=offset)
        alt_end = alt_start + datetime.timedelta(hours=1)
        if is_slot_free(calendar_service, alt_start.isoformat() + "Z", alt_end.isoformat() + "Z"):
            return alt_start.strftime("%H:%M")
    return None

def get_conflict_details(calendar_service, start_iso, end_iso):
    res = calendar_service.events().list(calendarId='primary', timeMin=start_iso, timeMax=end_iso, singleEvents=True).execute()
    items = res.get('items', [])
    if items:
        ev = items[0]
        
        # זיהוי אימייל יוזם הפגישה האמיתי (הימנעות משליחה לסוכן עצמו)
        target_email = None
        for att in ev.get('attendees', []):
            email = att.get('email', '')
            if not att.get('self') and "tm.ex03" not in email:
                target_email = email
                break
        
        # אם אין משתתפים אחרים, נשתמש ביוצר האירוע (בתנאי שזה לא אנחנו)
        if not target_email:
            creator_email = ev.get('creator', {}).get('email', '')
            organizer_email = ev.get('organizer', {}).get('email', '')
            if "tm.ex03" not in creator_email:
                target_email = creator_email
            else:
                target_email = organizer_email
                
        # חילוץ זמן מדויק של הפגישה המתנגשת (ללא אזורי זמן מבלבלים)
        ev_start = ev.get('start', {}).get('dateTime')
        ev_start_time = "לא ידוע"
        if ev_start:
            try:
                ev_start_time = datetime.datetime.fromisoformat(ev_start).strftime("%H:%M")
            except ValueError:
                # אם הפורמט לא נתמך, חילוץ פשוט של השעות מתוך המחרוזת YYYY-MM-DDTHH:MM
                if len(ev_start) >= 16:
                    ev_start_time = ev_start[11:16]
                    
        return {"email": target_email, "summary": ev.get('summary', 'פגישה'), "start_time": ev_start_time, "event_id": ev.get('id')}
    return None

def get_available_gemini_models(ai_client):
    """שואבת וממיינת את כל הדגמים הזמינים מגוגל בזמן אמת"""
    try:
        available_models = []
        for model in ai_client.models.list():
            model_name = getattr(model, 'name', '')
            if not model_name: 
                continue
                
            # ניקוי מוחלט של הקידומת כדי למנוע שגיאות 404
            clean_name = model_name.replace("models/", "")
            
            # וידוא שזה מודל ג'מיני תקין ותומך טקסט, ללא מודלי אודיו או פריוויו שבורים
            if 'gemini' in clean_name.lower() and 'tts' not in clean_name.lower() and 'preview' not in clean_name.lower():
                available_models.append(clean_name)
        
        if not available_models:
            raise Exception("לא נמצאו מודלים זמינים דרך ה-API")
            
        # מיון חכם: שולח את דור 2.0+ להתחלה, ואת 1.5 לסוף כגיבוי (Fallback) במקרה של 429
        available_models.sort(key=lambda x: ("2.0" in x or "2.5" in x or "3.0" in x), reverse=True)
        return available_models[:3] # הגבלה ל-3 דגמים מובילים בלבד
    except Exception as e:
        # במקרה חירום של תקלה, נחזיר את הרשימה הדיפולטית התקינה
        return ["gemini-2.0-flash", "gemini-1.5-flash", "gemini-1.5-pro"]

# ---------------------------------------------------------------------------
# Main Orchestrator
# ---------------------------------------------------------------------------
def run_agent():
    # ניקוי קובץ הלוג בתחילת ריצה
    with open(RUNTIME_LOG_FILE, "w", encoding="utf-8") as f:
        f.write("")

    log_message("🤖 מתניע את סוכן ניהול היומן האוטומטי (BIU TM Ex03)...")
    gmail, calendar = get_google_services()
    ai_client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
    
    # שליפה דינמית של המודלים הזמינים
    models_pool = get_available_gemini_models(ai_client)
    log_message(f"📡 זיהוי מודלים דינמי: נמצאו {len(models_pool)} דגמים זמינים. סדר עדיפות: {', '.join(models_pool[:3])}...")

    # שליפה דינמית של כתובת המייל של המשתמש המחובר
    user_profile = gmail.users().getProfile(userId='me').execute()
    user_email = user_profile.get('emailAddress')
    log_message(f"👤 מחובר כ- {user_email}")

    # שליפת המיילים
    emails = fetch_last_24h_emails(gmail, user_email)
    log_message(f"📥 נמצאו {len(emails)} מיילים חדשים לעיבוד מהיממה האחרונה.\n")

    for idx, email in enumerate(emails, 1):

        log_message(f"\n{'='*60}")
        log_message(f"📧 מעבד מייל {idx} מתוך {len(emails)}")
        log_message(f"👤 מאת: {email['sender']}")
        log_message(f"📝 תוכן: {email['body']}...")
        log_message(f"{'-'*60}")
        
        today_info = datetime.date.today().strftime('%Y-%m-%d (%A)')
        prompt = f"""
        Analyze this email in Hebrew:
        Subject: {email['subject']}
        Body: {email['body']}
        
        Today is: {today_info}
        """
        
        # מנגנון ניסיונות חוזרים וגיבוי מודלים אוטומטי
        analysis = None
        current_model_idx = 0
        attempts = 0
        max_attempts = len(models_pool) # ננסה כל מודל בדיוק פעם אחת בסיבוב הזה
        
        while attempts < max_attempts:
            attempts += 1
            model_name = models_pool[current_model_idx]
            try:
                # קריאה מובנית ל-Gemini
                response = ai_client.models.generate_content(
                    model=model_name, 
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        system_instruction="""You are a strict office assistant. Analyze incoming emails in Hebrew.
CLASSIFICATION RULES:
- "MEETING_REQUEST": Explicit requests to meet the user. Note: If it's a request to meet but the time is NOT specified, STILL classify it as MEETING_REQUEST (or MISSING_TIME) so the system will ask for a time!
- "GENERAL": General updates, conferences, or events.
- "ESCALATION_APPROVAL": An email replying and approving to move/reschedule an existing meeting (e.g., "בסדר", "אפשר להזיז ל-10", "מאשר"). Extract the NEW alternative time they suggested as start_time if provided.

CRITICAL DATE/TIME RULES:
- If the email is an invitation to a corporate/HR event, conference, or toast (הרמת כוסית, כנס, משאבי אנוש) that the user (Yoram) is expected to attend, EXTRACT the date and time. Furthermore, ALWAYS set is_urgent to true for corporate events, as they cannot be declined!
- If the email is merely an update about SOMEONE ELSE being unavailable, out of office, or doing their own activity (e.g., "Tirza is in Machane Yehuda"), DO NOT extract times (leave start_time and end_time as null). Treat it as a routine update.
- If it's a meeting request ("ניפגש לקפה ביום שני") but no specific hour is given, set classification to "MISSING_TIME" so we can ask the user.

- If urgency keywords ('דחוף', 'בהול', 'כנס מנהלים') appear and the user's time is requested, flag is_urgent as true.""",
                        response_mime_type="application/json",
                        response_schema=EmailAnalysis,
                    ),
                )
                analysis = EmailAnalysis.model_validate_json(response.text)
                break
            except Exception as e:
                err_str = str(e)
                if "429" in err_str or "RESOURCE_EXHAUSTED" in err_str:
                    if current_model_idx < len(models_pool) - 1:
                        next_model = models_pool[current_model_idx + 1]
                        log_message(f"⚠️ מכסת המודל {model_name} הסתיימה. מעבר למודל הגיבוי {next_model}...")
                        current_model_idx += 1
                    else:
                        log_message(f"⚠️ כל {len(models_pool)} המודלים המובילים חסומים זמנית במכסה (429). מדלג כרגע על המייל, הוא יעובד שוב בשעה הבאה.")
                        break # יציאה מהלולאה, analysis יישאר None ונדלג
                elif "503" in err_str:
                    log_message(f"⚠️ שרתי גוגל בעומס (שגיאה 503). ממתין 5 שניות...")
                    time.sleep(5)
                else:
                    log_message(f"❌ שגיאה בניתוח ה-AI: {e}")
                    break

        # אם הניתוח נכשל לחלוטין (למשל מכל מכסות נגמרו), נדלג למייל הבא בלי לסמן אותו כנקרא/מעובד
        if not analysis:
            log_message("⏭️ מדלג על המייל הנוכחי. יטופל בריצה הבאה.")
            continue

        log_message(f"🔍 ניתוח AI: {analysis.classification}")
        log_message(f"📝 מה הובן: {analysis.summary_of_intent}")
        
        if analysis.classification == "MISSING_TIME":
            log_message("📩 פעולה: חסרה שעה. שולח מייל בירור...")
            send_reply(gmail, email['sender'], email['threadId'], email['subject'], 
                       f"שלום,\nקיבלתי את בקשתך בנושא '{analysis.summary_of_intent}'.\nלא צוינו שעות בבקשה - אשמח לדעת מה השעות הרצויות כדי שאוכל לתאם זאת ביומן.\n\nבברכה,\nהסוכן החכם (TM-ex03)")

        elif analysis.classification == "ESCALATION_APPROVAL":
            log_message("✅ פעולה: התקבל אישור הזזה! מעבד את שינוי הלו״ז...")
            # שלב 2: אישור והחלפה אקטיבית
            # 1. נמצא את נתוני ההסלמה השמורים לפי השולח
            escalation_data = get_escalation(email['sender'])
            if escalation_data:
                # א. עדכון הפגישה המקורית של מר שלום
                new_start_time = analysis.start_time
                date_str = analysis.extracted_date or escalation_data['start_iso'][:10]
                
                if new_start_time:
                    try:
                        from zoneinfo import ZoneInfo
                        tz = ZoneInfo("Asia/Jerusalem")
                    except ImportError:
                        tz = datetime.timezone(datetime.timedelta(hours=3))
                        
                    s_dt_new = datetime.datetime.strptime(f"{date_str} {new_start_time}", "%Y-%m-%d %H:%M").replace(tzinfo=tz)
                    e_dt_new = s_dt_new + datetime.timedelta(hours=1)
                    
                    try:
                        event = calendar.events().get(calendarId='primary', eventId=escalation_data['original_event_id']).execute()
                        event['start'] = {'dateTime': s_dt_new.isoformat(), 'timeZone': 'Asia/Jerusalem'}
                        event['end'] = {'dateTime': e_dt_new.isoformat(), 'timeZone': 'Asia/Jerusalem'}
                        calendar.events().update(calendarId='primary', eventId=escalation_data['original_event_id'], body=event).execute()
                        log_message(f"🔄 הפגישה המקורית ({escalation_data['original_summary']}) הוזזה בהצלחה לשעה {new_start_time}.")
                    except Exception as e:
                        log_message(f"❌ שגיאה בהזזת הפגישה המקורית: {e}")
                else:
                    # אם לא ציין שעה מדויקת, פשוט נזיז שעה קדימה לצורך ההדגמה
                    try:
                        event = calendar.events().get(calendarId='primary', eventId=escalation_data['original_event_id']).execute()
                        curr_start = datetime.datetime.fromisoformat(event['start']['dateTime'])
                        new_s = curr_start + datetime.timedelta(hours=1)
                        new_e = new_s + datetime.timedelta(hours=1)
                        event['start'] = {'dateTime': new_s.isoformat(), 'timeZone': 'Asia/Jerusalem'}
                        event['end'] = {'dateTime': new_e.isoformat(), 'timeZone': 'Asia/Jerusalem'}
                        calendar.events().update(calendarId='primary', eventId=escalation_data['original_event_id'], body=event).execute()
                        log_message(f"🔄 הפגישה המקורית ({escalation_data['original_summary']}) הוזזה בהצלחה ל-{new_s.strftime('%H:%M')}.")
                    except Exception as e:
                        log_message(f"❌ שגיאה בהזזת הפגישה המקורית: {e}")
                        
                # ב. לאחר שהתפנתה, ניצור את הפגישה הדחופה של מיכה
                log_message(f"🟢 קובע רשמית את הפגישה הדחופה של {escalation_data['urgent_sender']}...")
                link = calendar.events().insert(calendarId='primary', body={
                    'summary': escalation_data['urgent_subject'],
                    'location': escalation_data['location_type'],
                    'description': "נקבע אוטומטית לאחר אישור הזזה.",
                    'start': {'dateTime': escalation_data['start_iso'], 'timeZone': 'Asia/Jerusalem'},
                    'end': {'dateTime': escalation_data['end_iso'], 'timeZone': 'Asia/Jerusalem'},
                    'attendees': [{'email': escalation_data['urgent_sender']}]
                }).execute().get('htmlLink')
                log_message(f"✨ פגישה דחופה נקבעה בהצלחה: {link}")
                
                send_reply(gmail, escalation_data['urgent_sender'], escalation_data['thread_id'], escalation_data['urgent_subject'], 
                           f"שלום,\nהפגישה הדחופה שביקשת נקבעה בהצלחה למועד המבוקש.\nתודה.")
                
                # ננקה את ההסלמה
                clear_escalation(email['sender'])
            else:
                log_message("⚠️ התקבל אישור אך לא נמצאה בקשת הסלמה פתוחה עבור שולח זה.")
            
        else:
            date_str = analysis.extracted_date
            start_time = analysis.start_time
            end_time = analysis.end_time
            
            if not end_time and start_time:
                try:
                    s_dt = datetime.datetime.strptime(start_time, "%H:%M")
                    end_time = (s_dt + datetime.timedelta(hours=1)).strftime("%H:%M")
                except: pass

            if date_str and start_time:
                # שימוש בשעון ישראל (UTC+2/3) כדי למנוע שיבוץ של השעה 00:00 או 'כל היום'
                try:
                    try:
                        from zoneinfo import ZoneInfo
                        tz = ZoneInfo("Asia/Jerusalem")
                    except ImportError:
                        tz = datetime.timezone(datetime.timedelta(hours=3))
                        
                    s_dt = datetime.datetime.strptime(f"{date_str} {start_time}", "%Y-%m-%d %H:%M").replace(tzinfo=tz)
                    e_dt = datetime.datetime.strptime(f"{date_str} {end_time}", "%Y-%m-%d %H:%M").replace(tzinfo=tz)
                    start_iso = s_dt.isoformat()
                    end_iso = e_dt.isoformat()
                except Exception as e:
                    log_message(f"❌ שגיאה בהמרת תאריך/שעה: {e}")
                    continue
                
                log_message(f"📅 בודק זמינות: {date_str} {start_time}-{end_time}")
                if is_slot_free(calendar, start_iso, end_iso):
                    log_message("🟢 המועד פנוי! קובע פגישה...")
                    link = calendar.events().insert(calendarId='primary', body={
                        'summary': email['subject'],
                        'location': analysis.location_type,
                        'description': f"נקבע אוטומטית. מקור: {email['body']}",
                        'start': {'dateTime': start_iso, 'timeZone': 'Asia/Jerusalem'},
                        'end': {'dateTime': end_iso, 'timeZone': 'Asia/Jerusalem'},
                        'attendees': [{'email': email['sender']}] # צירוף יוזם הפגישה
                    }).execute().get('htmlLink')
                    log_message(f"✨ פגישה נקבעה: {link}")
                else:
                    log_message("🔴 המועד תפוס.")
                    if analysis.is_urgent:
                        log_message("🚨 דחוף! פונה לבעלי הפגישה המקורית...")
                        conflict = get_conflict_details(calendar, start_iso, end_iso)
                        
                        send_reply(gmail, email['sender'], email['threadId'], email['subject'], 
                                   f"שלום,\nהבקשה שלך דחופה. המועד שביקשת ({start_time}) תפוס, אך אני בודק אם ניתן להזיז את הפגישה המקורית. אעדכן.")
                                   
                        if conflict and conflict.get('email'):
                            original_time = conflict.get('start_time', 'לא ידוע')
                            # הבאג תוקן: הסוכן שולח את השעה של הפגישה המקורית ולא את בקשת ההזזה המבוקשת!
                            escalation_msg = f"שלום,\nקיימת לנו פגישה '{conflict['summary']}' ב- {date_str} בשעה {original_time}.\nקיבלתי בקשה דחופה מאוד למועד זה. האם ניתן להזיז אותנו?"
                            
                            send_reply(gmail, conflict['email'], None, f"בקשה להזזה: {conflict['summary']}", escalation_msg)
                            
                            # שמירה למנגנון ניהול ההסלמות שלנו כדי לזהות תשובה בהמשך
                            save_escalation(
                                thread_id=email['threadId'], 
                                target_email=conflict['email'], 
                                original_summary=conflict['summary'], 
                                original_event_id=conflict.get('event_id'), 
                                urgent_sender=email['sender'], 
                                urgent_subject=email['subject'], 
                                start_iso=start_iso, 
                                end_iso=end_iso, 
                                location_type=analysis.location_type, 
                                original_start_time=original_time
                            )
                    else:
                        alt = find_alt_slot(calendar, date_str, start_time)
                        msg = f"שלום,\nהמועד שביקשת תפוס. " + (f"אוכל להציע בשעה {alt}?" if alt else "אין לי חלון חלופי היום.")
                        send_reply(gmail, email['sender'], email['threadId'], email['subject'], msg)
            else:
                log_message("➡️ פעולה: שגרה. מייל עדכון בלבד (לא זוהו שעות לשיבוץ).")

        mark_as_processed(gmail, email['id'], email['label_id_to_add'])
        log_message("✅ המייל סומן כ'נקרא' ונוספה לו תווית Processed_By_Agent.")
        
        if idx < len(emails):
            log_message("⏳ המתנה של 30 שניות כנדרש...")
            time.sleep(30)

    log_message("\n✅ הסריקה הסתיימה.")

if __name__ == "__main__":
    run_agent()
