# TastyGrub Loot Hunter

A YouTube-only monitor for publicly discoverable live Donut SMP streams and loot-drop announcements. It reports candidate streams and coordinates; it does not join servers or automate gameplay.

## Setup

1. Create a YouTube Data API v3 key in Google Cloud Console and enable **YouTube Data API v3**.
2. Add the key as the Railway service variable `YOUTUBE_API_KEY`. Never commit the key.
3. Deploy this repository as a Railway service.

## Configuration

- `SCAN_INTERVAL_SECONDS`: desired scan interval (default 300).
- `DAILY_SEARCH_BUDGET`: maximum YouTube Search API requests per UTC day (default 90).
- `YOUTUBE_QUERY`: search phrase (default `Donut SMP loot drop`).
- `PORT`: HTTP status page port (default 8080).

**Quota note:** YouTube Data API's `search.list` method commonly costs 100 quota units per request. A five-minute scan would require about 28,800 units/day, far above the typical 10,000-unit daily project quota. The default budget of 90 requests/day protects the project quota, so scans will be spaced out after that limit. A higher quota requires Google approval.

## Local run

```bash
pip install -r requirements.txt
YOUTUBE_API_KEY=your_key python app.py
```
