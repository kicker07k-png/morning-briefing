import json
import os
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

FEEDS = [
    "https://feeds.bbci.co.uk/news/world/rss.xml",
    "https://feeds.bbci.co.uk/news/business/rss.xml",
    "https://www.tagesschau.de/xml/rss2/",
]

MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
]


def fetch_headlines():
  items = []
  for url in FEEDS:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
      with urllib.request.urlopen(req, timeout=15) as resp:
        root = ET.fromstring(resp.read())
        for item in root.findall(".//item")[:8]:
          title = item.findtext("title", "").strip()
          desc = item.findtext("description", "").strip()[:200]
          if title:
            items.append(f"- {title}: {desc}")
    except urllib.error.HTTPError as e:
      print(f"Skipping feed {url} -> HTTP {e.code}")
  return "\n".join(items)


def summarize(headlines):
  api_key = os.environ["GEMINI_API_KEY"]
  prompt = (
      "Create a concise morning briefing from these headlines.\n"
      "Format with two sections: POLITICS and ECONOMY.\n"
      "Max 4 bullet points per section. Focus on policy shifts, central banks,"
      " inflation, markets, and major geopolitical moves. Skip fluff.\n"
      "Keep total output under 1,500 characters in plain text.\n\n"
      f"Headlines:\n{headlines}"
  )
  payload = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode()

  for model in MODELS:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    for attempt in range(3):
      req = urllib.request.Request(
          url, data=payload, headers={"Content-Type": "application/json"}
      )
      try:
        with urllib.request.urlopen(req, timeout=30) as resp:
          data = json.loads(resp.read().decode())
        return data["candidates"][0]["content"]["parts"][0]["text"]
      except urllib.error.HTTPError as e:
        body = e.read().decode()
        print(f"{model} attempt {attempt + 1} -> HTTP {e.code}: {body}")
        if e.code in (429, 500, 503):
          time.sleep(5 * (attempt + 1))
          continue
        if e.code == 404:
          break
        raise
  raise RuntimeError("No supported Gemini model succeeded.")


def send_telegram(text):
  token = os.environ["TELEGRAM_BOT_TOKEN"]
  chat_id = os.environ["TELEGRAM_CHAT_ID"]
  url = f"https://api.telegram.org/bot{token}/sendMessage"
  payload = json.dumps({"chat_id": chat_id, "text": text}).encode()
  req = urllib.request.Request(
      url, data=payload, headers={"Content-Type": "application/json"}
  )
  try:
    urllib.request.urlopen(req, timeout=15)
  except urllib.error.HTTPError as e:
    print(f"Telegram error on {url} -> HTTP {e.code}: {e.read().decode()}")
    raise


if __name__ == "__main__":
  raw_news = fetch_headlines()
  brief = summarize(raw_news)
  send_telegram(brief)
