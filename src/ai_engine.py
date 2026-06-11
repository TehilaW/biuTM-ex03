#!/usr/bin/env python3
import os
import json
import google.generativeai as genai
from dotenv import load_dotenv

# Load API Key from .env file
load_dotenv()
api_key = os.getenv("GOOGLE_API_KEY")

if api_key:
    genai.configure(api_key=api_key)

def analyze_email_ai(email_content):
    """
    Uses Google Generative AI SDK to analyze email content.
    """
    if not api_key:
        return {"is_meeting": False, "error": "API Key missing. Please set GOOGLE_API_KEY in .env file."}

    model = genai.GenerativeModel('gemini-1.5-flash')
    
    today_info = os.popen('date "+%Y-%m-%d (%A)"').read().strip()
    
    prompt = f"""
    You are a high-precision Calendar Assistant. Analyze this email and extract meeting details.
    
    CRITICAL INTENT DETECTION:
    - MEETING REQUEST (TRUE): 
        * "Let's meet tomorrow"
        * "Can we sync at 10?"
        * "I'm scheduling a meeting for Monday"
        * "נוכל להיפגש?"
        * "אני קובע לנו פגישה"
        * "אני מזמין אותך לישיבה"
        * "בוא ניפגש"
        * "ניפגש ב..."
    
    - NOT A MEETING REQUEST (FALSE): 
        * "I am leaving at 5" (Just info)
        * "I will be busy tomorrow" (Status update)
        * "The office is closing at 13:00" (Information)
        * "מעדכנת שמחר ב-12 אני לא אהיה" (Status update)
        * "הטיסה שלי בשעה 10" (Information)
        * "רק לעדכן"

    DATE RULES:
    - If only a weekday is mentioned (e.g. "Monday", "יום שני"), assume the NEXT upcoming occurrence relative to {today_info}.
    
    MISSING TIME:
    - If a date is mentioned but NO hour is specified, set 'missing_time' to true.

    OUTPUT FORMAT:
    Return ONLY a JSON object:
    {{
      "is_meeting": boolean,
      "subject": "string",
      "date": "YYYY-MM-DD",
      "start_time": "HH:MM or null",
      "end_time": "HH:MM or null",
      "location": "string (Zoom/Meet/Physical address/Office)",
      "is_urgent": boolean,
      "missing_time": boolean
    }}

    EMAIL CONTENT:
    \"\"\"{email_content}\"\"\"
    """
    
    try:
        response = model.generate_content(
            prompt,
            generation_config=genai.types.GenerationConfig(
                response_mime_type="application/json",
            ),
        )
        
        text = response.text.strip()
        # Handle markdown blocks if Gemini returns them
        if "```json" in text:
            text = text.split("```json")[1].split("```")[0].strip()
        elif "```" in text:
            text = text.split("```")[1].split("```")[0].strip()
            
        return json.loads(text)
    except Exception as e:
        print(f"Error in AI analysis: {e}")
        return {"is_meeting": False, "error": str(e)}

if __name__ == "__main__":
    # Test with a tricky case
    print(analyze_email_ai("היי, בוא ניפגש ביום שני במשרד. זה דחוף!"))
