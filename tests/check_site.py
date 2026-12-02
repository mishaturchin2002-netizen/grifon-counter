"""Check all built-in page and asset links without opening external sites."""
import json
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1] / "docs"


class Page(HTMLParser):
    def __init__(self, path):
        super().__init__()
        self.ids = []
        self.links = []
        self.feed(path.read_text(encoding="utf-8-sig"))

    def handle_starttag(self, _tag, attributes):
        for key, value in attributes:
            if key == "id":
                self.ids.append(value)
            if key in ("href", "src") and value:
                self.links.append(value)


def main():
    pages = {path: Page(path) for path in ROOT.glob("*.html")}
    for path, page in pages.items():
        assert all(count == 1 for count in Counter(page.ids).values()), f"{path.name}: duplicate IDs"
        for link in page.links:
            url = urlsplit(link)
            if url.scheme or url.netloc:
                continue
            target = (path.parent / unquote(url.path)).resolve() if url.path else path
            if target.is_dir():
                target /= "index.html"
            assert target.is_relative_to(ROOT), f"{path.name}: link escapes site: {link}"
            assert target.is_file(), f"{path.name}: missing target: {link}"
            if url.fragment and target in pages:
                assert unquote(url.fragment) in pages[target].ids, f"{path.name}: invalid anchor: {link}"
    data = json.loads((ROOT / "v3-results.json").read_text(encoding="utf-8"))
    assert len(data["engine_runs"]) == 6
    assert all(row["frames"] == data["clip_frames"] and row["dropped_frames"] == 0 for row in data["engine_runs"])
    print(f"Verified links and assets on {len(pages)} pages.")


if __name__ == "__main__":
    main()
