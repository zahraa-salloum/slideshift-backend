"""Start a real run through the API and report what the lecturer sees: live failure cases 6 and 33.

    uv run python scripts/live_run_case.py start <deck file>    # upload it, start a 3 slide run
    uv run python scripts/live_run_case.py watch <project id>   # poll the run until it ends

`start` signs in as the seeded demo lecturer (password from .env, never printed), reads the setup
of a finished Slides project (the smallest one when no id is given), and creates a new project with
the same deck and settings, as the wizard would. `watch` prints the run's status and message as the
project page shows them, every few seconds, until the run is no longer queued or running.
"""

import os
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
API = os.environ.get("SLIDESHIFT_LIVE_API", "http://127.0.0.1:8000") + "/api/v1"


def demo_password() -> str:
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("SLIDESHIFT_DEMO_PASSWORD="):
            return line.split("=", 1)[1].strip().strip('"')
    return os.environ["SLIDESHIFT_DEMO_PASSWORD"]


def session() -> tuple[httpx.Client, dict[str, str]]:
    client = httpx.Client(timeout=120)
    signed = client.post(
        API + "/auth/login", json={"email": "demo@example.com", "password": demo_password()}
    )
    signed.raise_for_status()
    return client, {"Authorization": f"Bearer {signed.json()['access_token']}"}


def start(client: httpx.Client, bearer: dict[str, str], deck: Path) -> None:
    """Upload `deck` as the wizard would and start a Slides run of its first 3 slides, with the
    course and look of the lecturer's most recent project whose setup can still be read."""
    page = client.get(API + "/projects", headers=bearer, params={"limit": 100}).json()
    body = None
    for item in page["items"]:
        setup = client.get(f"{API}/projects/{item['id']}/setup", headers=bearer)
        if setup.status_code == 200:
            body = setup.json()
            break
    if body is None:
        raise SystemExit("No project with a saved setup to take the course and look from.")
    with deck.open("rb") as handle:
        uploaded = client.post(
            API + "/decks",
            headers=bearer,
            files={"file": (deck.name, handle)},
            data={"consent": "true", "mode": "slides"},
        )
    print("upload:", uploaded.status_code)
    uploaded.raise_for_status()
    numbers = [s["number"] for s in uploaded.json()["slides"]][:3]
    body.update(
        deck_id=uploaded.json()["id"],
        mode="slides",
        slides=numbers,
        title="Live failure case " + time.strftime("%H:%M"),
        save_as_course_default=False,
    )
    created = client.post(API + "/projects", headers=bearer, json=body)
    print("create:", created.status_code, created.text[:300] if created.status_code >= 400 else "")
    created.raise_for_status()
    print("project:", created.json()["project"]["id"], "run:", created.json()["run_id"])


def watch(client: httpx.Client, bearer: dict[str, str], project_id: str) -> None:
    last = None
    while True:
        run = client.get(f"{API}/projects/{project_id}/run", headers=bearer).json()
        seen = (run.get("status"), run.get("message") or run.get("error"))
        if seen != last:
            print(
                time.strftime("%H:%M:%S"), {k: run.get(k) for k in ("status", "message", "error")}
            )
            last = seen
        if run.get("status") not in ("queued", "running"):
            project = client.get(f"{API}/projects/{project_id}", headers=bearer).json()
            print("project status shown to the lecturer:", project.get("status"))
            return
        time.sleep(3)


def main() -> None:
    client, bearer = session()
    if sys.argv[1] == "start":
        start(client, bearer, Path(sys.argv[2]))
    else:
        watch(client, bearer, sys.argv[2])


if __name__ == "__main__":
    main()
