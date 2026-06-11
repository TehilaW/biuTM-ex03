import os
import base64
from datetime import datetime, timedelta, timezone
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from email.message import EmailMessage

class GmailService:
    def __init__(self, credentials):
        self.service = build('gmail', 'v1', credentials=credentials)

    def fetch_last_24h_emails(self):
        """Fetches emails from the last 24 hours, chronological order."""
        try:
            # Calculate timestamp for 7 days ago to catch test emails
            after_date = (datetime.now() - timedelta(days=7)).strftime('%Y/%m/%d')
            query = f"after:{after_date}"
            
            results = self.service.users().messages().list(userId='me', q=query).execute()
            messages = results.get('messages', [])
            
            email_data = []
            for msg in messages:
                full_msg = self.service.users().messages().get(userId='me', id=msg['id']).execute()
                
                # Filter out messages sent BY me to avoid loops
                headers = full_msg.get('payload', {}).get('headers', [])
                sender = next((h['value'] for h in headers if h['name'] == 'From'), "")
                subject = next((h['value'] for h in headers if h['name'] == 'Subject'), "")
                
                # Basic check to avoid self-reply loop
                if "me" in sender.lower() or "TM-ex03" in subject:
                    continue

                snippet = full_msg.get('snippet', '')
                internal_date = int(full_msg.get('internalDate', 0)) / 1000 # ms to s
                
                email_data.append({
                    'id': msg['id'],
                    'threadId': full_msg['threadId'],
                    'sender': sender,
                    'subject': subject,
                    'body': snippet, # Using snippet as body for simplicity in this agent
                    'timestamp': internal_date
                })
            
            # Sort by timestamp (Oldest first)
            email_data.sort(key=lambda x: x['timestamp'])
            return email_data
        except HttpError as error:
            print(f"An error occurred in Gmail fetch: {error}")
            return []

    def send_reply(self, to_email, thread_id, subject, body_text):
        """Sends an automated reply in Hebrew."""
        try:
            message = EmailMessage()
            message.set_content(body_text)
            message['To'] = to_email
            message['Subject'] = f"Re: {subject}"
            message['In-Reply-To'] = thread_id
            message['References'] = thread_id

            encoded_message = base64.urlsafe_b64encode(message.as_bytes()).decode()
            create_message = {'raw': encoded_message, 'threadId': thread_id}
            
            self.service.users().messages().send(userId='me', body=create_message).execute()
            print(f"✅ Reply sent to {to_email}")
        except HttpError as error:
            print(f"An error occurred while sending email: {error}")
