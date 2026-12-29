import json
import os
import re
import sqlite3
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlencode
from urllib.request import urlopen, Request

API_KEY = os.getenv("YOUTUBE_API_KEY", "").strip()
QUERY = os.getenv("YOUTUBE_QUERY", "Donut SMP loot drop")
INTERVAL = max(60, int(os.getenv("SCAN_INTERVAL_SECONDS", "300")))
DAILY_BUDGET = max(1, int(os.getenv("DAILY_SEARCH_BUDGET", "90")))
DB_PATH = os.getenv("DB_PATH", "/tmp/loot_hunter.sqlite3")
KEYWORDS = ("loot drop", "lootdrop", "supply drop", "drop event", "drop coordinates", "donut drop")
COORD_RE = re.compile(r"(?<!\\d)(-?\\d{1,6})\\s*[, ]\\s*(-?\\d{1,3})\\s*[, ]\\s*(-?\\d{1,6})(?!\\d)")
lock = threading.Lock()
state = {"status": "starting", "last_scan": None, "next_scan": None, "found": 0, "error": None, "quota_used_today": 0}

def db():
    con = sqlite3.connect(DB_PATH)
    con.execute("""CREATE TABLE IF NOT EXISTS events (
        video_id TEXT PRIMARY KEY, title TEXT, channel TEXT, url TEXT,
        published TEXT, detected_at TEXT, coordinates TEXT, matched_text TEXT
    )""")
    con.commit()
    return con

def utc_day():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")

def quota_count():
    with lock:
        day = state.get("quota_day")
        if day != utc_day():
            state["quota_day"] = utc_day()
            state["quota_used_today"] = 0
        return state["quota_used_today"]

def youtube_search():
    params = {
        "part": "snippet", "type": "video", "eventType": "live",
        "q": QUERY, "maxResults": "50", "order": "date", "key": API_KEY
    }
    req = Request("https://www.googleapis.com/youtube/v3/search?" + urlencode(params),
                  headers={"User-Agent": "TastyGrubLootHunter/0.1"})
    with urlopen(req, timeout=25) as response:
        payload = json.loads(response.read().decode("utf-8"))
    return payload.get("items", [])

def scan_once():
    if not API_KEY:
        raise RuntimeError("Missing YOUTUBE_API_KEY. Add it in Railway service Variables.")
    if quota_count() >= DAILY_BUDGET:
        raise RuntimeError("Daily safe search budget reached; waiting for the UTC quota reset.")
    items = youtube_search()
    with lock:
        state["quota_used_today"] = quota_count() + 1
    now = datetime.now(timezone.utc).isoformat()
    new_count = 0
    con = db()
    try:
        for item in items:
            snippet = item.get("snippet", {})
            video_id = item.get("id", {}).get("videoId")
            if not video_id:
                continue
            title = snippet.get("title", "")
            desc = snippet.get("description", "")
            text = (title + " " + desc).lower()
            matches = [word for word in KEYWORDS if word in text]
            coords = COORD_RE.findall(title + " " + desc)
            if not matches and not coords:
                continue
            cur = con.execute(
                "INSERT OR IGNORE INTO events VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (video_id, title, snippet.get("channelTitle", "Unknown"),
                 "https://www.youtube.com/watch?v=" + video_id,
                 snippet.get("publishedAt", ""), now,
                 json.dumps(coords), ", ".join(matches))
            )
            if cur.rowcount:
                new_count += 1
                print(json.dumps({"event": "possible_loot_drop", "title": title,
                                  "channel": snippet.get("channelTitle"),
                                  "url": "https://www.youtube.com/watch?v=" + video_id,
                                  "coordinates": coords, "matched": matches}), flush=True)
        con.commit()
    finally:
        con.close()
    with lock:
        state.update(status="running", last_scan=now, error=None, found=state["found"] + new_count)
    return new_count

def worker():
    while True:
        with lock:
            state["next_scan"] = datetime.now(timezone.utc).isoformat()
        try:
            scan_once()
        except Exception as exc:
            with lock:
                state["status"] = "waiting_for_config" if not API_KEY else "limited_or_error"
                state["error"] = str(exc)
            print("SCAN:", str(exc), flush=True)
            if "Daily safe search budget reached" in str(exc):
                time.sleep(3600)
                continue
        time.sleep(INTERVAL)

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path not in ("/", "/health", "/events"):
            self.send_error(404)
            return
        if self.path == "/events":
            con = db()
            rows = con.execute("SELECT title, channel, url, published, detected_at, coordinates, matched_text FROM events ORDER BY detected_at DESC LIMIT 100").fetchall()
            con.close()
            body = json.dumps([{"title":r[0],"channel":r[1],"url":r[2],"published":r[3],
                                "detected_at":r[4],"coordinates":json.loads(r[5]),"matched":r[6]} for r in rows], indent=2)
            content_type = "application/json; charset=utf-8"
        else:
            with lock:
                snapshot = dict(state)
            body = ("<!doctype html><meta name='viewport' content='width=device-width'><title>TastyGrub Loot Hunter</title>"
                    "<style>body{font:16px system-ui;max-width:850px;margin:40px auto;padding:0 18px;background:#10151d;color:#edf2f7}a{color:#8ec5ff}.card{padding:18px;border:1px solid #354154;border-radius:12px;margin:14px 0}code{overflow-wrap:anywhere}</style>"
                    "<h1>🍩 TastyGrub Loot Hunter</h1><p>YouTube public live-stream monitor · no automated gameplay</p>"
                    "<div class='card'><h2>Status</h2><pre>" + json.dumps(snapshot, indent=2) + "</pre></div>"
                    "<div class='card'><a href='/events'>View detected candidate events (JSON)</a></div>"
                    "<p>Search: " + QUERY.replace("&","&amp;").replace("<","&lt;") + "</p>")
            content_type = "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.end_headers()
        self.wfile.write(body.encode("utf-8"))
    def log_message(self, *_):
        pass

if __name__ == "__main__":
    threading.Thread(target=worker, daemon=True).start()
    port = int(os.getenv("PORT", "8080"))
    print(f"Dashboard listening on {port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
