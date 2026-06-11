import datetime
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

class CalendarService:
    def __init__(self, credentials):
        self.service = build('calendar', 'v3', credentials=credentials)

    def is_slot_free(self, start_iso, end_iso):
        """Checks if a time slot is free."""
        try:
            body = {
                "timeMin": start_iso,
                "timeMax": end_iso,
                "items": [{"id": "primary"}]
            }
            events_result = self.service.freebusy().query(body=body).execute()
            busy_slots = events_result.get('calendars', {}).get('primary', {}).get('busy', [])
            return len(busy_slots) == 0
        except HttpError as error:
            print(f"An error occurred in Calendar freebusy: {error}")
            return False

    def find_alternative_slot(self, date_str, preferred_start_time):
        """Searches for the next available 1-hour slot on the same day."""
        try:
            # Search from preferred time until end of day
            search_start = datetime.datetime.fromisoformat(f"{date_str}T{preferred_start_time}:00")
            for hour_offset in range(1, 6): # Check next 5 hours
                alt_start = search_start + datetime.timedelta(hours=hour_offset)
                alt_end = alt_start + datetime.timedelta(hours=1)
                
                if self.is_slot_free(alt_start.isoformat() + "Z", alt_end.isoformat() + "Z"):
                    return alt_start.strftime("%H:%M")
            return None
        except Exception as e:
            print(f"Error finding alt slot: {e}")
            return None

    def get_conflicting_event_details(self, start_iso, end_iso):
        """Returns details of the first conflicting event found."""
        try:
            events_result = self.service.events().list(
                calendarId='primary', 
                timeMin=start_iso, 
                timeMax=end_iso, 
                singleEvents=True
            ).execute()
            events = events_result.get('items', [])
            if events:
                event = events[0]
                organizer = event.get('organizer', {}).get('email')
                summary = event.get('summary', 'פגישה ללא כותרת')
                return {"organizer": organizer, "summary": summary}
            return None
        except Exception as e:
            print(f"Error fetching event details: {e}")
            return None

    def create_event(self, summary, location, description, start_iso, end_iso):
        """Creates an event in the primary calendar."""
        try:
            event = {
                'summary': summary,
                'location': location,
                'description': description,
                'start': {'dateTime': start_iso, 'timeZone': 'UTC'},
                'end': {'dateTime': end_iso, 'timeZone': 'UTC'},
            }
            event = self.service.events().insert(calendarId='primary', body=event).execute()
            return event.get('htmlLink')
        except HttpError as error:
            print(f"An error occurred in Calendar creation: {error}")
            return None
