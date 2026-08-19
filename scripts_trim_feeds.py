"""One-time script: trim frozen feed XML down to the first N entries with
usable bodies (>= 300 chars), re-serialized as minimal valid RSS/Atom so the
fixture set stays small and the repo doesn't ship 500KB+ XML blobs for
entries never actually used by the demo. Run once; not part of the app."""

import xml.etree.ElementTree as ET
from pathlib import Path

import feedparser

FEEDS_DIR = Path(__file__).parent / "fixtures" / "feeds"
KEEP_PER_FEED = 8
MIN_BODY_LEN = 300


def entry_body(entry) -> str:
    if hasattr(entry, "content") and entry.content:
        return entry.content[0].value
    return getattr(entry, "summary", "") or ""


for path in sorted(FEEDS_DIR.glob("*.xml")):
    data = path.read_bytes()
    parsed = feedparser.parse(data)
    kept = [e for e in parsed.entries if len(entry_body(e)) >= MIN_BODY_LEN][:KEEP_PER_FEED]

    rss = ET.Element("rss", version="2.0")
    channel = ET.SubElement(rss, "channel")
    ET.SubElement(channel, "title").text = parsed.feed.get("title", path.stem)
    ET.SubElement(channel, "link").text = parsed.feed.get("link", "")
    ET.SubElement(channel, "description").text = "frozen fixture, trimmed"

    for e in kept:
        item = ET.SubElement(channel, "item")
        ET.SubElement(item, "title").text = e.get("title", "")
        ET.SubElement(item, "link").text = e.get("link", "")
        ET.SubElement(item, "description").text = entry_body(e)
        if e.get("published"):
            ET.SubElement(item, "pubDate").text = e.get("published")

    ET.ElementTree(rss).write(path, encoding="utf-8", xml_declaration=True)
    print(f"{path.name}: kept {len(kept)} entries, {path.stat().st_size} bytes")
