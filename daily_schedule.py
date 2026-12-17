"""Decide whether a scheduled run needs arXiv, before installing dependencies."""

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path


def fetch_due(event, last_success, now):
    if event != "schedule" or not last_success:
        return True

    # One window starts at 00:17 UTC (08:17 in Beijing). A delayed evening
    # run after local midnight must not suppress the next morning's fetch.
    now = now.astimezone(timezone.utc)
    start = now.replace(hour=0, minute=17, second=0, microsecond=0)
    if now < start:
        start -= timedelta(days=1)
    last = datetime.fromisoformat(last_success)
    return not (start <= last <= now)


if __name__ == "__main__":
    path = Path("docs/update-status.json")
    status = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    last = status.get("last_successful_fetch")
    due = fetch_due(os.environ["GITHUB_EVENT_NAME"], last, datetime.now(timezone.utc))
    print(f"Previous successful fetch: {last}. Fetch due: {due}.")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        print(f"due={str(due).lower()}", file=output)
