import os
import sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo
from fastapi import FastAPI
from pydantic import BaseModel
from typing import Optional, List
from fastapi.middleware.cors import CORSMiddleware
from openai import OpenAI
import json

# === OpenAI Client ===
client = OpenAI()

SYSTEM_PROMPT = """
You are an intelligent and friendly AI calendar assistant specialized in creating, listing, and updating calendar events.
You always communicate clearly, referencing times in IST (India Standard Time, UTC+5:30).
"""

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "calendar.db")
IST_ZONE = ZoneInfo("Asia/Kolkata")

# SQLite setup
conn = sqlite3.connect(DB_PATH, check_same_thread=False)
cursor = conn.cursor()
cursor.execute("""
CREATE TABLE IF NOT EXISTS meetings (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT,
    name TEXT,
    event_datetime TEXT,
    duration INTEGER,
    participants TEXT
)
""")
conn.commit()

def save_meeting(user_id: str, event: dict):
    participants = ','.join(event['participants'])
    dt_ist = datetime.fromisoformat(event['date']).replace(tzinfo=IST_ZONE)
    dt_utc = dt_ist.astimezone(ZoneInfo("UTC"))
    dt_utc_str = dt_utc.isoformat()
    cursor.execute("""
        INSERT INTO meetings (user_id, name, event_datetime, duration, participants) 
        VALUES (?, ?, ?, ?, ?)
    """, (user_id, event['name'], dt_utc_str, event['duration_minutes'], participants))
    conn.commit()

def get_upcoming_meetings_page(user_id: str, page: int, page_size: int) -> List[dict]:
    offset = page * page_size
    cursor.execute('''
        SELECT name, event_datetime, duration, participants FROM meetings
        WHERE user_id = ?
        ORDER BY event_datetime ASC
        LIMIT ? OFFSET ?
    ''', (user_id, page_size, offset))
    rows = cursor.fetchall()
    meetings = []
    for name, dt_utc_str, dur, parts in rows:
        dt_utc = datetime.fromisoformat(dt_utc_str).replace(tzinfo=ZoneInfo("UTC"))
        dt_ist = dt_utc.astimezone(IST_ZONE)
        meetings.append({
            "name": name,
            "date_ist": dt_ist.strftime("%Y-%m-%d %H:%M %Z"),
            "duration_minutes": dur,
            "participants": parts.split(',')
        })
    return meetings

def count_meetings(user_id: str) -> int:
    cursor.execute('SELECT COUNT(*) FROM meetings WHERE user_id = ?', (user_id,))
    return cursor.fetchone()[0]

def update_meeting_time(user_id: str, event_name: str, new_date_str: str) -> bool:
    # Handle "now" keyword to set meeting time as current IST time
    if new_date_str.strip().lower() == "now":
        dt_ist = datetime.now(tz=IST_ZONE)
    else:
        dt_ist = datetime.fromisoformat(new_date_str).replace(tzinfo=IST_ZONE)
    dt_utc = dt_ist.astimezone(ZoneInfo("UTC"))
    dt_utc_str = dt_utc.isoformat()
    cursor.execute("""
        UPDATE meetings SET event_datetime = ? WHERE user_id = ? AND name = ?
    """, (dt_utc_str, user_id, event_name))
    conn.commit()
    return cursor.rowcount > 0

# FastAPI Setup
app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Adjust restrictiveness for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# API Models
class ChatRequest(BaseModel):
    user_id: Optional[str] = "default"
    message: str
    page: Optional[int] = 0
    page_size: Optional[int] = 5

class ChatResponse(BaseModel):
    reply: str

# Intent extraction
def extract_intent(messages: List[dict]) -> dict:
    system_msg = (
        "You are a calendar assistant. Given this conversation, "
        "return a JSON with keys: intent (one of create, list, update, unknown), confidence (0 to 1)."
    )
    full = [{"role": "system", "content": system_msg}] + messages
    resp = client.chat.completions.create(model="gpt-4o", messages=full)
    try:
        return json.loads(resp.choices[0].message.content)
    except Exception:
        return {"intent": "unknown", "confidence": 0}

# Parse event creation details
def parse_event_details(messages: List[dict]) -> dict:
    functions = [{
        "name": "extract_calendar_event",
        "description": "Extract event details",
        "parameters": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "date": {"type": "string"},
                "duration_minutes": {"type": "integer"},
                "participants": {"type": "array", "items": {"type": "string"}}
            },
            "required": ["name", "date", "duration_minutes", "participants"]
        }
    }]
    resp = client.chat.completions.create(model="gpt-4o", messages=messages,
                                          functions=functions,
                                          function_call={"name": "extract_calendar_event"})
    return json.loads(resp.choices[0].message.function_call.arguments)

# Parse meeting update details
def parse_update_details(messages: List[dict]) -> dict:
    functions = [{
        "name": "extract_update_event",
        "description": "Extract update event details",
        "parameters": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "new_date": {"type": "string"}
            },
            "required": ["name", "new_date"]
        }
    }]
    resp = client.chat.completions.create(model="gpt-4o", messages=messages,
                                          functions=functions,
                                          function_call={"name": "extract_update_event"})
    return json.loads(resp.choices[0].message.function_call.arguments)

# Main processing
def process_calendar_request(user_id: str, messages: List[dict], page: int=0, page_size: int=5) -> str:
    if not messages or messages[0].get("role") != "system":
        messages.insert(0, {"role": "system", "content": SYSTEM_PROMPT})

    intent_data = extract_intent(messages)
    intent = intent_data.get("intent")
    confidence = intent_data.get("confidence", 0)

    if confidence < 0.6:
        return "Sorry, I couldn't understand your request clearly. Please rephrase."

    if intent == "create":
        event = parse_event_details(messages)
        save_meeting(user_id, event)
        return f"Got it! Your meeting '{event['name']}' is scheduled on {event['date']} IST for {event['duration_minutes']} minutes with {', '.join(event['participants'])}."

    elif intent == "list":
        total = count_meetings(user_id)
        meetings = get_upcoming_meetings_page(user_id, page, page_size)
        if not meetings:
            return "You have no upcoming meetings."
        lines = []
        for m in meetings:
            parts_str = ", ".join(m["participants"])
            lines.append(f"• '{m['name']}' on {m['date_ist']} for {m['duration_minutes']} minutes with {parts_str}")

        msg = f"Showing meetings page {page + 1}:\n" + "\n".join(lines)
        if (page + 1) * page_size < total:
            msg += "\nType 'next' to see more."
        if page > 0:
            msg += "\nType 'previous' to see earlier."
        return msg

    elif intent == "update":
        update_data = parse_update_details(messages)
        success = update_meeting_time(user_id, update_data['name'], update_data['new_date'])
        if success:
            return f"Your meeting '{update_data['name']}' has been updated to {update_data['new_date']} IST."
        else:
            return f"Sorry, no meeting named '{update_data['name']}' was found to update."

    else:
        return "Sorry, I can assist with scheduling, listing, and updating meetings. Please ask accordingly."

# Per-user conversation histories
user_histories = {}

@app.post("/chat", response_model=ChatResponse)
async def chat_endpoint(req: ChatRequest):
    user_id = req.user_id or "default"
    message = req.message
    page = req.page or 0
    page_size = req.page_size or 5

    history = user_histories.get(user_id, [])
    history.append({"role": "user", "content": message})

    try:
        reply = process_calendar_request(user_id, history, page, page_size)
    except Exception as e:
        reply = f"Error processing request: {e}"

    history.append({"role": "assistant", "content": reply})
    user_histories[user_id] = history

    return ChatResponse(reply=reply)
