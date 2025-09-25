from openai import OpenAI

client = OpenAI()

# Define the function (output schema) that the model will use to respond with structured data
functions = [
    {
        "name": "extract_calendar_event",
        "description": "Extract information about a calendar event",
        "parameters": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "The event name"},
                "date": {"type": "string", "description": "The date of the event"},
                "participants": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "List of participants"
                }
            },
            "required": ["name", "date", "participants"],
        },
    }
]

user_input = "Alice and Bob are attending the Science Fair on Friday."

response = client.chat.completions.create(
    model="gpt-4o",
    messages=[
        {"role": "system", "content": "You are an assistant that extracts calendar events."},
        {"role": "user", "content": user_input}
    ],
    functions=functions,
    function_call={"name": "extract_calendar_event"}  # force model to respond with this structure
)

# Extract the function call arguments (the structured data) from the response
reply = response.choices[0].message.function_call
import json

event_data = json.loads(reply.arguments)

print("Extracted calendar event data:")
print(f"Name: {event_data['name']}")
print(f"Date: {event_data['date']}")
print(f"Participants: {', '.join(event_data['participants'])}")
