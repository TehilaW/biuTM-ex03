#!/usr/bin/env python3
import os
import datetime
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
import base64
from email.message import EmailMessage

# If modifying these scopes, delete the file token.json.
SCOPES = [
    'https://www.googleapis.com/auth/gmail.compose',
    'https://www.googleapis.com/auth/calendar'
]

# Paths
CLIENT_DIR = "/Users/tehila/SafeZone/VibeCodingProjects/BIU/rmi-privet-google-client"
CREDENTIALS_PATH = os.path.join(CLIENT_DIR, "client_secret-my-google.com.json")
TOKEN_PATH = os.path.join(CLIENT_DIR, "token.json")

def get_credentials():
    creds = None
    if os.path.exists(TOKEN_PATH):
        creds = Credentials.from_authorized_user_file(TOKEN_PATH, SCOPES)
    
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_PATH, SCOPES)
            creds = flow.run_local_server(port=0)
        
        # Save the credentials for the next run
        with open(TOKEN_PATH, 'w') as token:
            token.write(creds.to_json())
    
    return creds

def create_gmail_draft(service):
    try:
        message = EmailMessage()
        message.set_content('This is a test draft created by the Google API Agent.')
        message['To'] = 'test@example.com'
        message['From'] = 'me'
        message['Subject'] = 'Test Draft - Connectivity Check'

        # encoded message
        encoded_message = base64.urlsafe_b64encode(message.as_bytes()).decode()

        create_message = {
            'message': {
                'raw': encoded_message
            }
        }
        
        draft = service.users().drafts().create(userId='me', body=create_message).execute()
        print(f"Draft created successfully. ID: {draft['id']}")
    except HttpError as error:
        print(f"An error occurred in Gmail: {error}")

def create_calendar_event(service):
    try:
        # 4 hours from now
        start_time = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=4)
        end_time = start_time + datetime.timedelta(hours=1)
        
        event = {
            'summary': 'Test Event - Connectivity Check',
            'location': 'Virtual / Test Environment',
            'description': 'Event created by the Google API Agent connectivity test.',
            'start': {
                'dateTime': start_time.isoformat(),
                'timeZone': 'UTC',
            },
            'end': {
                'dateTime': end_time.isoformat(),
                'timeZone': 'UTC',
            },
        }

        event = service.events().insert(calendarId='primary', body=event).execute()
        print(f"Event created successfully. Link: {event.get('htmlLink')}")
    except HttpError as error:
        print(f"An error occurred in Calendar: {error}")

def main():
    creds = get_credentials()
    
    gmail_service = build('gmail', 'v1', credentials=creds)
    calendar_service = build('calendar', 'v3', credentials=creds)
    
    print("Checking Gmail...")
    create_gmail_draft(gmail_service)
    
    print("\nChecking Calendar...")
    create_calendar_event(calendar_service)

if __name__ == '__main__':
    main()
