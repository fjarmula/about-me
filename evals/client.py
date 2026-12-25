"""Asks a running site one question over POST /chat/stream and times each step."""

import http.client
import json
import os
import time
import urllib.error
import urllib.request
from typing import Any

SILENCE_LIMIT_SECONDS = 120
# Lets the command reach a Vercel preview that is protected from the public.
BYPASS_VARIABLE = "VERCEL_AUTOMATION_BYPASS_SECRET"


def ask(url: str, message: str, history: list[dict[str, str]]) -> dict[str, Any]:
    """Return the route, sources, reply and times, or an error with its status."""
    result: dict[str, Any] = {
        "route": None,
        "sources": [],
        "reply": "",
        "first_step_seconds": None,
        "total_seconds": None,
        "error": None,
    }
    request = urllib.request.Request(
        url.rstrip("/") + "/chat/stream",
        data=json.dumps({"message": message, "history": history}).encode(),
        headers={"Content-Type": "application/json"},
    )
    if secret := os.getenv(BYPASS_VARIABLE):
        request.add_unredirected_header("x-vercel-protection-bypass", secret)
    started = time.monotonic()
    finished = False
    try:
        with urllib.request.urlopen(request, timeout=SILENCE_LIMIT_SECONDS) as response:
            for line in response:
                if not line.strip():
                    continue
                event = json.loads(line)
                if result["first_step_seconds"] is None:
                    result["first_step_seconds"] = round(time.monotonic() - started, 2)
                if event["type"] == "route":
                    result["route"] = event["route"]
                elif event["type"] == "answer":
                    result["reply"] = event["reply"]
                    result["sources"] = [item["kind"] for item in event["sources"]]
                    finished = True
                elif event["type"] == "error":
                    result["error"] = {
                        "status": event["status"],
                        "detail": event["detail"],
                    }
                    finished = True
        if not finished:
            result["error"] = {"status": 0, "detail": "The stream ended too early."}
    except urllib.error.HTTPError as error:
        result["error"] = {"status": error.code, "detail": error.reason}
    except (OSError, ValueError, http.client.HTTPException) as error:
        result["error"] = {"status": 0, "detail": f"{type(error).__name__}: {error}"}
    result["total_seconds"] = round(time.monotonic() - started, 2)
    return result
