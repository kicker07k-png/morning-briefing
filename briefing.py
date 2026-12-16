from datetime import datetime
import json
import os
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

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
        for item in root.findall(".//item")[:10]:
          title = item.findtext("title", "").strip()
          desc = item.findtext("description", "").strip()[:300]
          link = item.findtext("link", "").strip()
          if title:
            items.append(f"- Title: {title}\n  Summary: {desc}\n  URL: {link}")
    except urllib.error.HTTPError as e:
      print(f"Skipping feed {url} -> HTTP {e.code}")
  return "\n".join(items)


def summarize(headlines):
  api_key = os.environ["GEMINI_API_KEY"].strip()
  prompt = (
      "Create a detailed morning briefing from the news items below.\n"
      "Format with two clear sections: POLITICS and ECONOMY.\n"
      "Include exactly 5 bullet points per section (10 total).\n"
      "For each bullet point, write 2-3 informative sentences explaining what"
      " happened, why it matters, and the key context or numbers, followed on"
      " the next line by 'Source: <exact URL from the item>'.\n"
      "Focus on policy shifts, central banks, inflation, markets, and major"
      " geopolitical developments. Skip celebrity/opinion fluff.\n"
      "Use clean plain text (no Markdown asterisks or brackets around URLs) and"
      " keep total output under 3,500 characters.\n\n"
      f"News items:\n{headlines}"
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
  token = os.environ["TELEGRAM_BOT_TOKEN"].strip()
  chat_id = os.environ["TELEGRAM_CHAT_ID"].strip()
  url = f"https://api.telegram.org/bot{token}/sendMessage"

  chunks = []
  current = ""
  for line in text.splitlines(keepends=True):
    if len(current) + len(line) > 3900:
      chunks.append(current)
      current = line
    else:
      current += line
  if current:
    chunks.append(current)

  for chunk in chunks:
    payload = json.dumps({
        "chat_id": chat_id,
        "text": chunk,
        "link_preview_options": {"is_disabled": True},
    }).encode()
    req = urllib.request.Request(
        url, data=payload, headers={"Content-Type": "application/json"}
    )
    try:
      urllib.request.urlopen(req, timeout=15)
    except urllib.error.HTTPError as e:
      print(f"Telegram error -> HTTP {e.code}: {e.read().decode()}")
      raise


def should_run_now():
  # Always allow manual "Run workflow" clicks regardless of the hour
  if os.environ.get("GITHUB_EVENT_NAME") != "schedule":
    return True
  berlin_now = datetime.now(ZoneInfo("Europe/Berlin"))
  if berlin_now.hour in (5, 6):
    return True
  print(f"Skipping: Berlin time is {berlin_now.strftime('%H:%M')} (not 05:00 or 06:00).")
  return False


if __name__ == "__main__":
  if should_run_now():
    raw_news = fetch_headlines()
    brief = summarize(raw_news)
    send_telegram(brief)
