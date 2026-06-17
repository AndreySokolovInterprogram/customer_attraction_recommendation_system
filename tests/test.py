import requests
import json

url = "https://openrouter.ai/api/v1/chat/completions"
headers = {
    "Authorization": f"Bearer {'your_openrouter_api_key'}",
    "Content-Type": "application/json"
}

messages = [
    {
        "role": "user",
        "content": [
            {
                "type": "text",
                "text": "What's in this image?"
            },
            {
                "type": "image_url",
                "image_url": {
                    "url": "https://sun9-10.userapi.com/s/v1/ig2/VtS4daGj8--SbDP7wEUWKp4QRu-jvx_c-sHFJ2OT2AjgA5kaVf1zAzAmuOrjEEunKzDGadduSizXfGFlJwZ4p2D6.jpg?quality=95&as=32x45,48x68,72x101,108x152,160x225,240x338,360x507,480x676,540x760,640x901,720x1013,1080x1520&from=bu&u=Y1BdQNts83sTucl3Bun8zsY1J9NwI4GA-KJtTjArdWA&cs=1080x0"
                }
            }
        ]
    }
]

payload = {
    "model": "qwen/qwen3.6-plus:free",
    "messages": messages
}

response = requests.post(url, headers=headers, json=payload)
print(response.json())
