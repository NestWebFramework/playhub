"""The guide's pages for the rooms' cards (guide.json), from the game's own files:

    python tools/guide.py ../voievodate/modules/voievodate-content/data/wiki/ro

{"voievodate": {the last word of a page's address: its title}}. Run again when the guide has new pages."""

import html
import json
import re
import sys
from pathlib import Path

NEWS = "99-"  # the news' chapter: itself, without a card for every version

titles = {}
for path in sorted(Path(sys.argv[1]).glob("*.html")):
    text = path.read_text(encoding="utf-8")
    titles[path.stem.partition("-")[2]] = re.search(r'^title: "?([^"\n]+)', text, re.M)[1]
    if not path.name.startswith(NEWS):
        for page, title in re.findall(r'<h3 id="([^"]+)">(.*?)</h3>', text):
            titles[page] = html.unescape(re.sub(r"<[^>]+>", "", title)).strip()
out = Path(__file__).resolve().parents[1] / "guide.json"
out.write_text(json.dumps({"voievodate": titles}, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
print(len(titles), "pages")
