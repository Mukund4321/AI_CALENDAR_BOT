from openai import OpenAI

client = OpenAI()

response = client.chat.completions.create(
    model="gpt-4o",
    messages=[
        {"role": "system", "content": "You are a helpful assistant."},
        {"role": "user", "content": "Write a three-sentence bedtime story about a unicorn."}
    ]
)

print(response.choices[0].message.content)
