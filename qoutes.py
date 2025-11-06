
import os
from datetime import datetime
from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

# =======================
# CONFIGURATION
# =======================
SLACK_BOT_TOKEN = ""     # xoxb-...
SLACK_APP_TOKEN = ""     # xapp-...
SPREADSHEET_ID = "18XSi4NJi8JPVZyP8467kXyp0ctlo721Hhv9cfRovAhY"
SHEET_NAME = "Blad1"
SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]

# =======================
# GOOGLE SHEETS AUTH
# =======================
def get_sheets_service():
    creds = None
    if os.path.exists("token.json"):
        creds = Credentials.from_authorized_user_file("token.json", SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file("credentials.json", SCOPES)
            creds = flow.run_local_server(port=0)
        with open("token.json", "w") as token:
            token.write(creds.to_json())
    return build("sheets", "v4", credentials=creds)


sheets_service = get_sheets_service()

# =======================
# SLACK SETUP
# =======================
app = App(token=SLACK_BOT_TOKEN)

# =======================
# MESSAGE HANDLER
# =======================

CHANNEL_ID = "C1234567890"

@app.event("message")
def handle_message_events(body, logger, client):
    print("Received message event")
    try:
        event = body.get("event", {})
        channel = event.get("channel")

        text = event.get("text", "").strip()


        sheets_service.spreadsheets().values().append(
            spreadsheetId=SPREADSHEET_ID,
            range=f"{SHEET_NAME}!A:A",
            valueInputOption="RAW",
            insertDataOption="INSERT_ROWS",
            body={"values": [[text]]},
        ).execute()

    except HttpError as e:
        logger.error(f"Google Sheets error: {e}")
    except Exception as e:
        logger.error(f"Slack handler error: {e}")


# =======================
# MAIN
# =======================
if __name__ == "__main__":
    print("Slack → Google Sheets logger running...")
    handler = SocketModeHandler(app, SLACK_APP_TOKEN)
    handler.start()
