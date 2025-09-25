from fastapi import FastAPI
from pydantic import BaseModel
from typing import Optional
from fastapi.middleware.cors import CORSMiddleware
from ai_calender_agent import process_calendar_request  # Import your AI agent

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # adjust as needed for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class ChatRequest(BaseModel):
    user_id: Optional[str] = "default"
    message: str

class ChatResponse(BaseModel):
    reply: str

# In-memory storage for user conversation histories
user_histories = {}

@app.post("/chat", response_model=ChatResponse)
async def chat(req: ChatRequest):
    user_id = req.user_id or "default"
    user_message = req.message

    # Load or create message history for user
    history = user_histories.get(user_id, [])
    # Append current user message
    history.append({"role": "user", "content": user_message})

    # Call AI calendar agent with both user_id and full message history
    reply = process_calendar_request(user_id, history)

    # Append assistant reply to history
    history.append({"role": "assistant", "content": reply})

    # Save updated history
    user_histories[user_id] = history

    return ChatResponse(reply=reply)
