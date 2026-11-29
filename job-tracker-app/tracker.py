"""Job tracker that keeps your applications in a Notion database.

ONE-TIME SETUP
  1. Go to https://www.notion.so/my-integrations, create an integration,
     and copy its secret (the "Internal Integration Secret").
  2. In Notion, make an empty page (e.g. "Job Search"). Open it, click
     the "..." menu > Connections, and add your integration to that page.
  3. Set your token, then create the database inside that page:
         export NOTION_TOKEN="secret_..."      # PowerShell: $env:NOTION_TOKEN="secret_..."
         python tracker.py setup "<URL of the Notion page>"

DAILY USE
  python tracker.py add "Acme" "Backend Engineer" --status Applied --link https://...
  python tracker.py list
  python tracker.py list --status Interview
  python tracker.py update 1a2b3c4d --status Interview --notes "Phone screen Tue"
  python tracker.py archive 1a2b3c4d
  python tracker.py stats

Notion is the single source of truth, so you can also edit the table in
Notion (or on your phone) and the changes show up here on the next command.
"""
import argparse
import json
import os
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path

import requests

API = "https://api.notion.com/v1"
NOTION_VERSION = "2022-06-28"  # pinned so the API behaves the same over time
CONFIG = Path(__file__).with_name(".jobtracker.json")
STATUSES = {"Wishlist": "gray", "Applied": "blue", "Interview": "yellow",
            "Offer": "green", "Rejected": "red"}


# ---------- Notion API wrapper ----------
class Notion:
    def __init__(self, token):
        self.headers = {
            "Authorization": f"Bearer {token}",
            "Notion-Version": NOTION_VERSION,
            "Content-Type": "application/json",
        }

    def request(self, method, path, body=None):
        r = requests.request(method, API + path, headers=self.headers, json=body, timeout=30)
        if not r.ok:
            try:
                message = r.json().get("message", r.text)
            except ValueError:
                message = r.text
            hint = ""
            if r.status_code == 404:
                hint = "\nTip: make sure the page/database is shared with your integration (… > Connections)."
            sys.exit(f"Notion error {r.status_code}: {message}{hint}")
        return r.json()

    def create_database(self, parent_page_id):
        body = {
            "parent": {"type": "page_id", "page_id": parent_page_id},
            "title": [{"type": "text", "text": {"content": "Job Tracker"}}],
            "properties": {
                "Company": {"title": {}},
                "Role": {"rich_text": {}},
                "Status": {"select": {"options": [{"name": n, "color": c} for n, c in STATUSES.items()]}},
                "Applied": {"date": {}},
                "Link": {"url": {}},
                "Notes": {"rich_text": {}},
            },
        }
        return self.request("POST", "/databases", body)

    def query_all(self, database_id, status=None):
        """Fetch every row, following Notion's pagination (100 rows per request)."""
        body = {"page_size": 100, "sorts": [{"property": "Applied", "direction": "descending"}]}
        if status:
            body["filter"] = {"property": "Status", "select": {"equals": status}}
        pages = []
        while True:
            data = self.request("POST", f"/databases/{database_id}/query", body)
            pages += data["results"]
            if not data.get("has_more"):
                return pages
            body["start_cursor"] = data["next_cursor"]

    def create_page(self, database_id, properties):
        return self.request("POST", "/pages", {"parent": {"database_id": database_id},
                                               "properties": properties})

    def update_page(self, page_id, body):
        return self.request("PATCH", f"/pages/{page_id}", body)


# ---------- Converting between Notion's JSON and plain Python ----------
def rich(text):
    return {"rich_text": [{"text": {"content": text[:2000]}}]}  # Notion limit: 2000 chars


def build_properties(company=None, role=None, status=None, applied=None, link=None, notes=None):
    """Only include the fields that were provided (so updates don't wipe other fields)."""
    props = {}
    if company is not None:
        props["Company"] = {"title": [{"text": {"content": company}}]}
    if role is not None:
        props["Role"] = rich(role)
    if status is not None:
        props["Status"] = {"select": {"name": status}}
    if applied is not None:
        props["Applied"] = {"date": {"start": applied}}
    if link is not None:
        props["Link"] = {"url": link}
    if notes is not None:
        props["Notes"] = rich(notes)
    return props


def plain_text(prop):
    parts = prop.get("title") or prop.get("rich_text") or []
    return "".join(p["plain_text"] for p in parts)


def parse(page):
    p = page["properties"]
    return {
        "id": page["id"],
        "short": page["id"].replace("-", "")[:8],
        "company": plain_text(p["Company"]),
        "role": plain_text(p["Role"]),
        "status": (p["Status"]["select"] or {}).get("name", ""),
        "applied": (p["Applied"]["date"] or {}).get("start", ""),
        "link": p["Link"]["url"] or "",
        "notes": plain_text(p["Notes"]),
    }


def extract_id(text):
    """Accept a raw ID or a full Notion URL and return the 32-character ID."""
    text = text.split("?")[0].replace("-", "")
    found = re.findall(r"[0-9a-fA-F]{32}", text)
    if not found:
        sys.exit("Couldn't find a Notion ID in that text. Paste the page URL.")
    return found[-1]


# ---------- Config ----------
def get_client():
    token = os.getenv("NOTION_TOKEN")
    if not token:
        sys.exit("Set NOTION_TOKEN first (see the instructions at the top of tracker.py).")
    return Notion(token)


def get_database_id():
    db = os.getenv("NOTION_DATABASE_ID")
    if not db and CONFIG.exists():
        db = json.loads(CONFIG.read_text()).get("database_id")
    if not db:
        sys.exit("No database yet. Run:  python tracker.py setup \"<Notion page URL>\"")
    return db


def find_job(notion, db, ref):
    """Match a job by the short ID shown in `list` (or a full ID)."""
    ref = ref.replace("-", "").lower()
    matches = [parse(p) for p in notion.query_all(db) if parse(p)["id"].replace("-", "").startswith(ref)]
    if not matches:
        sys.exit(f"No job found starting with '{ref}'. Run `list` to see IDs.")
    if len(matches) > 1:
        sys.exit(f"'{ref}' matches {len(matches)} jobs. Use more characters.")
    return matches[0]


# ---------- Commands ----------
def cmd_setup(args):
    db = get_client().create_database(extract_id(args.page))
    CONFIG.write_text(json.dumps({"database_id": db["id"]}))
    print(f"Created the 'Job Tracker' database in Notion.\nOpen it here: {db['url']}")


def cmd_add(args):
    props = build_properties(args.company, args.role, args.status,
                             args.date or date.today().isoformat(), args.link, args.notes)
    page = get_client().create_page(get_database_id(), props)
    print(f"Added {args.company} - {args.role} [{page['id'].replace('-', '')[:8]}]")


def cmd_list(args):
    jobs = [parse(p) for p in get_client().query_all(get_database_id(), args.status)]
    if not jobs:
        print("No jobs yet. Add one with:  python tracker.py add \"Company\" \"Role\"")
        return
    cols = [("ID", "short"), ("Company", "company"), ("Role", "role"),
            ("Status", "status"), ("Applied", "applied")]
    widths = [max(len(h), *(len(j[k]) for j in jobs)) for h, k in cols]
    print("  ".join(h.ljust(w) for (h, _), w in zip(cols, widths)))
    print("  ".join("-" * w for w in widths))
    for j in jobs:
        print("  ".join(j[k].ljust(w) for (_, k), w in zip(cols, widths)))
    print(f"\n{len(jobs)} job(s)")


def cmd_update(args):
    notion = get_client()
    job = find_job(notion, get_database_id(), args.id)
    props = build_properties(args.company, args.role, args.status, None, args.link, args.notes)
    if not props:
        sys.exit("Nothing to update. Use --status, --role, --company, --link or --notes.")
    notion.update_page(job["id"], {"properties": props})
    print(f"Updated {job['company']} - {job['role']}")


def cmd_archive(args):
    notion = get_client()
    job = find_job(notion, get_database_id(), args.id)
    notion.update_page(job["id"], {"archived": True})  # moves it to Notion's trash
    print(f"Archived {job['company']} - {job['role']} (restore it from Notion's trash if needed)")


def cmd_stats(args):
    jobs = [parse(p) for p in get_client().query_all(get_database_id())]
    counts = Counter(j["status"] for j in jobs)
    print(f"Total applications tracked: {len(jobs)}")
    for status in STATUSES:
        n = counts.get(status, 0)
        print(f"  {status:<10} {n:>3}  {'#' * n}")
    applied = len(jobs) - counts.get("Wishlist", 0)
    if applied:
        progressed = counts.get("Interview", 0) + counts.get("Offer", 0)
        print(f"\nInterview/offer rate: {progressed / applied:.0%} of {applied} submitted")


def main():
    parser = argparse.ArgumentParser(description="Job tracker backed by Notion.")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("setup", help="create the database inside a Notion page")
    p.add_argument("page", help="URL or ID of the Notion page to create it in")
    p.set_defaults(func=cmd_setup)

    p = sub.add_parser("add", help="add a job")
    p.add_argument("company")
    p.add_argument("role")
    p.add_argument("--status", choices=STATUSES, default="Applied")
    p.add_argument("--date", help="applied date, YYYY-MM-DD (default: today)")
    p.add_argument("--link")
    p.add_argument("--notes")
    p.set_defaults(func=cmd_add)

    p = sub.add_parser("list", help="show your jobs")
    p.add_argument("--status", choices=STATUSES)
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("update", help="change a job")
    p.add_argument("id", help="the ID shown by `list`")
    p.add_argument("--status", choices=STATUSES)
    p.add_argument("--company")
    p.add_argument("--role")
    p.add_argument("--link")
    p.add_argument("--notes")
    p.set_defaults(func=cmd_update)

    p = sub.add_parser("archive", help="remove a job (goes to Notion's trash)")
    p.add_argument("id")
    p.set_defaults(func=cmd_archive)

    p = sub.add_parser("stats", help="counts per status")
    p.set_defaults(func=cmd_stats)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
