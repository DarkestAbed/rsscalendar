"""Build a single combined RSS 2.0 feed from stored upcoming events."""
from __future__ import annotations

from datetime import datetime, timezone

from feedgen.feed import FeedGenerator


def _parse_dt(s: str) -> datetime:
    dt = datetime.fromisoformat(s)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def build_rss(events: list, base_url: str, title: str = "Combined Calendar") -> str:
    fg = FeedGenerator()
    fg.title(title)
    fg.link(href=base_url, rel="self")
    fg.link(href=base_url)
    fg.description("Combined upcoming calendar events from multiple ICS feeds")
    fg.language("en")

    for ev in events:
        fe = fg.add_entry()
        fe.title(ev["summary"] or "(no title)")
        link = ev["url"] or base_url
        fe.link(href=link)

        desc_parts = []
        if ev["location"]:
            desc_parts.append(f"📍 {ev['location']}")
        if ev["description"]:
            desc_parts.append(ev["description"])
        desc_parts.append(
            f"Source feed: {ev['feed_name']}\n"
            f"Start: {ev['start_dt']}\n"
            f"End: {ev['end_dt'] or 'n/a'}"
        )
        fe.description("\n\n".join(desc_parts))

        fe.id(f"{ev['feed_id']}:{ev['uid']}:{ev['start_dt']}")
        fe.published(_parse_dt(ev["start_dt"]))

    return fg.rss_str(pretty=True)