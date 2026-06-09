import sys

import requests

from src.config import LLM_CONFIG

api_key = LLM_CONFIG["api_key"]
api_url = LLM_CONFIG["api_url"]
model = LLM_CONFIG["model"]

if not api_key:
    print("未配置 API Key，请在 secrets.json 中填写 api_key")
    sys.exit(1)

headers = {
    "Authorization": f"Bearer {api_key}",
    "Content-Type": "application/json",
}

payload = {
    "model": model,
    "messages": [{"role": "user", "content": "OK"}],
    "max_tokens": 5,
    "stream": False,
}

print("Testing API with 180s timeout...")
try:
    response = requests.post(api_url, headers=headers, json=payload, timeout=180)
    print(f"Status Code: {response.status_code}")
    if response.status_code == 200:
        result = response.json()
        content = result.get("choices", [{}])[0].get("message", {}).get("content", "No content")
        print(f"Success: {content}")
    else:
        print(f"Error Response: {response.text[:500]}")
except Exception as e:
    print(f"Error: {type(e).__name__}: {e}")
