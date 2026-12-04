"""Live check of failure case 27: a tab keeps working after the lecturer logged out in another tab.

    uv run python scripts/live_logout_check.py [base url]     # default http://127.0.0.1:8000

Signs in as the seeded demo lecturer (password from SLIDESHIFT_DEMO_PASSWORD in .env, never
printed), opens a project like a tab would, logs out as a second tab would, then tries what the
first tab can still do with the access token it holds: read the project, save its title, and renew
the session. The title is saved unchanged, so the project reads the same whatever the answer.
Prints each status code. No model is called.
"""

import os
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/")
API = BASE + "/api/v1"


def demo_password() -> str:
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("SLIDESHIFT_DEMO_PASSWORD="):
            return line.split("=", 1)[1].strip().strip('"')
    return os.environ["SLIDESHIFT_DEMO_PASSWORD"]


def main() -> None:
    origin = {"X-Requested-With": "SlideShift"}  # as the web client sends it
    with httpx.Client(timeout=60) as tab:
        signed = tab.post(
            API + "/auth/login", json={"email": "demo@example.com", "password": demo_password()}
        )
        signed.raise_for_status()
        bearer = {"Authorization": f"Bearer {signed.json()['access_token']}"}
        print("access token lifetime (s):", signed.json()["expires_in"])
        project = tab.get(API + "/projects", headers=bearer, params={"limit": 1}).json()["items"][0]
        url = f"{API}/projects/{project['id']}"
        print("before logout, read project:", tab.get(url, headers=bearer).status_code)

        print(
            "logout in the other tab:", tab.post(API + "/auth/logout", headers=origin).status_code
        )

        print(
            "after logout, renew session:",
            tab.post(API + "/auth/refresh", headers=origin).status_code,
        )
        print(
            "after logout, read project with the old token:",
            tab.get(url, headers=bearer).status_code,
        )
        saved = tab.patch(url, headers=bearer, json={"title": project["title"]})
        print("after logout, save the title with the old token:", saved.status_code)


if __name__ == "__main__":
    main()
