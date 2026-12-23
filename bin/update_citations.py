"""Refresh _data/citations.json with OpenAlex counts for every `openalex` id in papers.bib."""

import datetime
import json
import os
import re
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ids = re.findall(r"openalex=\{(W\d+)\}", (ROOT / "_bibliography/papers.bib").read_text())

params = {"filter": "openalex:" + "|".join(ids), "select": "id,cited_by_count", "per-page": 100}
if os.environ.get("OPENALEX_API_KEY"):
    params["api_key"] = os.environ["OPENALEX_API_KEY"]
with urllib.request.urlopen("https://api.openalex.org/works?" + urllib.parse.urlencode(params), timeout=30) as r:
    results = json.load(r)["results"]

counts = {w["id"].rsplit("/", 1)[1]: w["cited_by_count"] for w in results}
data = {"updated": datetime.date.today().isoformat(), "counts": {i: counts[i] for i in ids}}
(ROOT / "_data/citations.json").write_text(json.dumps(data, indent=2) + "\n")
print(data)
