"""RSSCalendar — combine multiple ICS feeds into one RSS feed.

FastHTML app: serves a dark-themed UI for managing ICS sources and exposes a
single combined RSS feed at /feed.xml. A background thread refreshes feeds on a
schedule.
"""
from __future__ import annotations

import os
import threading
import time
from datetime import datetime, timedelta, timezone

from fasthtml.common import (
    A,
    Button,
    Div,
    Form,
    H1,
    H2,
    Input,
    Label,
    Main,
    P,
    Span,
    Style,
    Table,
    Td,
    Th,
    Title,
    Tr,
    Titled,
    fast_app,
)
from starlette.responses import Response

from . import db
from .ics import fetch_ics, parse_events
from .rss import build_rss

REFRESH_MINUTES = int(os.environ.get("REFRESH_MINUTES", "30"))
WINDOW_DAYS = int(os.environ.get("WINDOW_DAYS", "30"))
BASE_URL = os.environ.get("BASE_URL", "http://localhost:8000")

_refresh_lock = threading.Lock()

CSS = """
:root {
  --bg: #0f1115;
  --panel: #171a21;
  --panel-2: #1f232c;
  --border: #2a2f3a;
  --text: #e6e8eb;
  --muted: #9aa3ad;
  --accent: #7c9cff;
  --accent-2: #5b6cff;
  --danger: #ff6b6b;
  --ok: #5dd39e;
}
* { box-sizing: border-box; }
body {
  margin: 0; font-family: ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
  background: var(--bg); color: var(--text); line-height: 1.5;
}
a { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; }
.container { max-width: 880px; margin: 0 auto; padding: 2rem 1.25rem; }
h1 { font-size: 1.6rem; margin: 0; }
h2 { font-size: 1.1rem; margin: 1.5rem 0 0.75rem; color: var(--muted); font-weight: 600; }
.muted { color: var(--muted); }
.panel {
  background: var(--panel); border: 1px solid var(--border);
  border-radius: 12px; padding: 1.1rem 1.25rem; margin-bottom: 1.25rem;
}
.form-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 0.75rem; }
.form-grid .full { grid-column: 1 / -1; }
label { display: block; font-size: 0.8rem; color: var(--muted); margin-bottom: 0.25rem; }
input[type=text], input[type=password], input[type=url] {
  width: 100%; background: var(--panel-2); border: 1px solid var(--border);
  color: var(--text); border-radius: 8px; padding: 0.5rem 0.6rem; font-size: 0.95rem;
}
input:focus { outline: none; border-color: var(--accent); }
.btn {
  background: var(--accent-2); color: #fff; border: none; border-radius: 8px;
  padding: 0.55rem 1rem; font-size: 0.95rem; cursor: pointer; font-weight: 600;
}
.btn:hover { background: var(--accent); }
.btn.ghost { background: transparent; border: 1px solid var(--border); color: var(--text); }
.btn.ghost:hover { border-color: var(--accent); color: var(--accent); }
.btn.danger { background: transparent; border: 1px solid var(--border); color: var(--danger);
  padding: 0.3rem 0.6rem; font-size: 0.85rem; }
.btn.danger:hover { border-color: var(--danger); }
.row { display: flex; align-items: flex-start; justify-content: space-between; gap: 1rem;
  padding: 0.6rem 0; border-bottom: 1px solid var(--border); }
.row:last-child { border-bottom: none; }
.row .name { font-weight: 600; }
.row .url { font-size: 0.85rem; color: var(--muted); word-break: break-all; }
.badge { font-size: 0.72rem; padding: 0.1rem 0.45rem; border-radius: 999px;
  border: 1px solid var(--border); }
.badge.ok { color: var(--ok); border-color: var(--ok); }
.badge.err { color: var(--danger); border-color: var(--danger); }
.badge.pending { color: var(--muted); }
table { width: 100%; border-collapse: collapse; }
th, td { text-align: left; padding: 0.55rem 0.4rem; border-bottom: 1px solid var(--border);
  font-size: 0.9rem; }
th { color: var(--muted); font-weight: 600; font-size: 0.78rem; text-transform: uppercase;
  letter-spacing: 0.04em; }
.feed-link { display: inline-block; margin-top: 0.75rem; padding: 0.5rem 0.85rem;
  background: var(--panel-2); border: 1px dashed var(--accent); border-radius: 8px;
  color: var(--accent); font-family: ui-monospace, monospace; font-size: 0.85rem; }
.actions { display: flex; gap: 0.5rem; align-items: center; margin-top: 1rem; }
.empty { color: var(--muted); font-style: italic; padding: 0.5rem 0; }
.hint { font-size: 0.78rem; color: var(--muted); margin-top: 0.25rem; }
"""


def _fmt_dt(s: str) -> str:
    try:
        dt = datetime.fromisoformat(s)
    except (ValueError, TypeError):
        return s or "—"
    return dt.astimezone().strftime("%a %d %b %Y, %H:%M")


def _badge(feed) -> tuple[str, str]:
    if feed["last_error"]:
        return ("err", "error")
    if feed["last_fetched"]:
        return ("ok", "ok")
    return ("pending", "pending")


def feed_list():
    feeds = db.list_feeds()
    if not feeds:
        return Div("No ICS feeds yet. Add one above.", id="feed-list", cls="empty")
    rows = []
    for f in feeds:
        cls, label = _badge(f)
        status = Span(label, cls=f"badge {cls}")
        if f["last_error"]:
            status = Span(status, " ", f["last_error"], cls="muted")
        rows.append(
            Div(
                Div(
                    Div(f["name"], cls="name"),
                    Div(f["url"], cls="url"),
                    Div(status),
                    style="flex:1; min-width:0;",
                ),
                Form(
                    Button("Remove", cls="btn danger"),
                    hx_delete=f"/feeds/{f['id']}",
                    hx_target="#feed-list",
                    hx_swap="outerHTML",
                    hx_confirm=f"Remove feed '{f['name']}'?",
                ),
                cls="row",
            )
        )
    return Div(*rows, id="feed-list")


def events_table():
    now = datetime.now(timezone.utc)
    end = now + timedelta(days=WINDOW_DAYS)
    events = db.list_upcoming_events(now, end)
    if not events:
        return Div(
            f"No upcoming events in the next {WINDOW_DAYS} days.",
            id="events-list",
            cls="empty",
        )
    rows = [
        Tr(
            Td(_fmt_dt(e["start_dt"])),
            Td(e["summary"]),
            Td(e["feed_name"], cls="muted"),
            Td(e["location"] or "—", cls="muted"),
        )
        for e in events
    ]
    return Div(
        Table(Tr(Th("Start"), Th("Summary"), Th("Feed"), Th("Location")), *rows),
        id="events-list",
    )


def body() -> Main:
    return Main(
        Div(
            H1("📅 RSSCalendar"),
            Div(
                A("Subscribe: /feed.xml", href="/feed.xml", cls="feed-link"),
                cls="muted",
            ),
            H2("Add ICS feed"),
            Form(
                Div(
                    Label("Name"),
                    Input(type="text", name="name", placeholder="Work calendar", required=True),
                    cls="full",
                ),
                Div(
                    Label("ICS URL"),
                    Input(type="url", name="url", placeholder="https://.../calendar.ics",
                          required=True),
                    cls="full",
                ),
                Div(
                    Label("Username (optional)"),
                    Input(type="text", name="username", placeholder="HTTP basic auth user"),
                ),
                Div(
                    Label("Password (optional)"),
                    Input(type="password", name="password", placeholder="HTTP basic auth pass"),
                ),
                Div(
                    Button("Add feed", cls="btn"),
                    cls="full actions",
                    style="padding-top:0.25rem;",
                ),
                Div(
                    "Credentials are stored locally and used only to fetch the ICS URL.",
                    cls="hint full",
                ),
                hx_post="/feeds",
                hx_target="#feed-list",
                hx_swap="outerHTML",
                cls="form-grid panel",
            ),
            H2("Configured feeds"),
            feed_list(),
            Div(
                Form(
                    Button("Refresh now", cls="btn ghost"),
                    hx_post="/refresh",
                    hx_target="#events-list",
                    hx_swap="outerHTML",
                ),
                Div(
                    f"Auto-refreshes every {REFRESH_MINUTES} min · "
                    f"Window: next {WINDOW_DAYS} days",
                    cls="hint",
                ),
                cls="actions",
            ),
            H2("Upcoming events"),
            events_table(),
            cls="container",
        )
    )


# --- background refresh ----------------------------------------------------


def refresh_all() -> None:
    """Fetch every configured feed and replace its cached events."""
    if not _refresh_lock.acquire(blocking=False):
        return
    try:
        now = datetime.now(timezone.utc)
        end = now + timedelta(days=WINDOW_DAYS)
        for f in db.list_feeds():
            try:
                text = fetch_ics(f["url"], f["username"], f["password"])
                events = parse_events(text, now, end)
                db.replace_events_for_feed(f["id"], events)
                db.update_feed_status(f["id"], now.isoformat(), None)
            except Exception as ex:  # noqa: BLE001 - keep other feeds alive
                db.update_feed_status(f["id"], now.isoformat(), str(ex))
    finally:
        _refresh_lock.release()


def _scheduler_loop() -> None:
    refresh_all()
    while True:
        time.sleep(REFRESH_MINUTES * 60)
        refresh_all()


def start_scheduler() -> None:
    threading.Thread(target=_scheduler_loop, daemon=True).start()


# --- app -------------------------------------------------------------------

app, rt = fast_app(hdrs=(Style(CSS),))


@rt("/")
def get():
    return Titled("RSSCalendar", body())


@rt("/feeds", methods=["POST"])
def post(name: str, url: str, username: str = "", password: str = ""):
    db.add_feed(name, url, username, password)
    threading.Thread(target=refresh_all, daemon=True).start()
    return feed_list()


@rt("/feeds/{feed_id}", methods=["DELETE"])
def delete(feed_id: int):
    db.delete_feed(feed_id)
    return feed_list()


@rt("/refresh", methods=["POST"])
def refresh():
    threading.Thread(target=refresh_all, daemon=True).start()
    time.sleep(1.5)  # give the background fetch a moment
    return events_table()


@rt("/feed.xml")
def feed():
    now = datetime.now(timezone.utc)
    end = now + timedelta(days=WINDOW_DAYS)
    events = db.list_upcoming_events(now, end)
    xml = build_rss(events, f"{BASE_URL}/feed.xml")
    return Response(content=xml, media_type="application/rss+xml; charset=utf-8")


# FastHTML registers a static-file catch-all (/{fname:path}.{ext:static}) that
# would shadow /feed.xml. Move our explicit route ahead of it.
_routes = list(app.router.routes)
_feed_route = [r for r in _routes if getattr(r, "path", None) == "/feed.xml"]
_rest = [r for r in _routes if getattr(r, "path", None) != "/feed.xml"]
app.router.routes = _feed_route + _rest

db.init_db()
start_scheduler()