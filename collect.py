"""Collect headline metadata from the two official publisher listings."""

import json
import re
import sys
from datetime import date, datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

SOURCES = {
    "NDIA": (
        "https://www.ndis.gov.au/news/latest",
        re.compile(r"/news/\d+-[^/]+/?"),
    ),
    "NDIS Commission": (
        "https://www.ndiscommission.gov.au/about-us/news-and-events",
        re.compile(
            r"/(?:media-centre/|about-us/news-and-events/(?:(?:news|media-releases)/)?)"
            r"(?!newsletters-and-alerts/?$|news/?$|media-releases/?$)[a-z0-9-]+/?"
        ),
    ),
}
MAX_HTML = 2_000_000
MAX_ITEMS = 12
HEADINGS = {"h2", "h3", "h4"}


def same_publisher(url, listing):
    target = urlsplit(url)
    return (
        target.scheme == "https"
        and target.hostname in {urlsplit(listing).hostname, urlsplit(listing).hostname.removeprefix("www.")}
        and target.port is None
        and target.username is None
        and target.password is None
    )


class PublisherRedirect(HTTPRedirectHandler):
    def __init__(self, listing):
        self.listing = listing

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not same_publisher(newurl, self.listing):
            raise ValueError("Unexpected publisher redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def publication_date(value):
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}(?:T.+)?", value):
            return date.fromisoformat(value[:10]).isoformat()
        return datetime.strptime(value, "%d %B %Y").date().isoformat()
    except ValueError:
        return None


class ListingParser(HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.source = source
        self.listing, self.path_pattern = SOURCES[source]
        self.items = {}
        self.heading = None
        self.link = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in HEADINGS:
            self.heading = tag
            if self.link:
                self.link["heading"] = []
        if tag == "a":
            self.link = None
            href = attrs.get("href")
            if not href:
                return
            try:
                url = urljoin(self.listing, href)
                path = urlsplit(url).path
                if not same_publisher(url, self.listing) or not self.path_pattern.fullmatch(path):
                    return
            except ValueError:
                return
            canonical = urlunsplit(("https", urlsplit(self.listing).netloc, path.rstrip("/"), "", ""))
            self.link = {
                "url": canonical, "text": [], "heading": [] if self.heading else None,
                "time": None, "datetime": "", "in_time": False,
            }
        if tag == "time" and self.link:
            self.link.update(time=[], datetime=attrs.get("datetime") or "", in_time=True)

    def handle_data(self, data):
        if not self.link:
            return
        if self.link["in_time"]:
            self.link["time"].append(data)
            return
        self.link["text"].append(data)
        if self.heading and self.link["heading"] is not None:
            self.link["heading"].append(data)

    def handle_endtag(self, tag):
        if tag == self.heading:
            self.heading = None
        if not self.link:
            return
        if tag == "time":
            self.link["in_time"] = False
        if tag != "a":
            return
        link, self.link = self.link, None
        is_heading = link["heading"] is not None
        title = " ".join("".join(link["heading"] if is_heading else link["text"]).split())
        if not 12 <= len(title) <= 250 or title.lower().startswith(("read more", "learn more", "view more")):
            return
        # Commission listing cards can carry the headline outside a heading element.
        if not is_heading and not link["time"] and self.source != "NDIA" and not urlsplit(link["url"]).path.startswith("/media-centre/"):
            return
        published = publication_date(link["datetime"] or " ".join("".join(link["time"] or []).split()))
        item = {"title": title, "url": link["url"], "source": self.source}
        if published:
            item["publishedAt"] = published
        priority = 2 if is_heading else 1
        if priority > self.items.get(link["url"], (0, None))[0]:
            self.items[link["url"]] = (priority, item)

    def articles(self):
        ranked = sorted(self.items.values(), key=lambda entry: -entry[0])
        return [item for _, item in ranked[:MAX_ITEMS]]


def fetch_articles(source):
    listing, _ = SOURCES[source]
    request = Request(listing, headers={"Accept": "text/html", "User-Agent": "Aurevex-NDIS-news-feed/1.0"})
    with build_opener(PublisherRedirect(listing)).open(request, timeout=15) as response:
        html = response.read(MAX_HTML + 1)
        if response.headers.get_content_type() != "text/html" or len(html) > MAX_HTML:
            raise ValueError("Unexpected publisher response")
        parser = ListingParser(source)
        parser.feed(html.decode(response.headers.get_content_charset() or "utf-8", errors="replace"))
        parser.close()
    items = parser.articles()
    if not items:
        raise ValueError("No recognised announcements")
    return items


def refresh(previous, collect=fetch_articles, clock=lambda: datetime.now(timezone.utc)):
    rows = []
    for source in SOURCES:
        old = next((row for row in previous if row["name"] == source), {})
        try:
            items = collect(source)
        except (ValueError, OSError, URLError) as error:
            print(f"{source}: {error}; retaining {len(old.get('items', []))} prior announcements", file=sys.stderr)
            available = False
            items = old.get("items", [])
        else:
            available = True
            print(f"{source}: collected {len(items)} announcements")
        checked = clock().isoformat(timespec="milliseconds").replace("+00:00", "Z")
        rows.append({
            "name": source, "checkedAt": checked, "successAt": checked if available else old.get("successAt"),
            "available": available, "items": items,
        })
    return {"version": 1, "sources": rows}


def main():
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("feed/ndis-news.json")
    previous = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"version": 1, "sources": []}
    if previous["version"] != 1:
        raise ValueError("Unsupported snapshot version")
    snapshot = refresh(previous["sources"])
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)
    return 0 if all(row["available"] for row in snapshot["sources"]) else 2


if __name__ == "__main__":
    sys.exit(main())
