"""DEV/TEST ONLY: serve WB public files from a folder of captured responses instead of the network.

Enabled with WB_REPLAY_DIR (refused when ENV=prod). Lets the full website be exercised offline on real-shaped
data (see tests/fixtures/wb/README.md). Unknown files answer 404, like WB does for missing price history."""

import json
import re
from pathlib import Path

import httpx

_ROUTES = [
    (re.compile(r"/vol\d+/part\d+/(\d+)/info/ru/card\.json$"), "card_{}.json"),
    (re.compile(r"/vol\d+/part\d+/(\d+)/info/sellers\.json$"), "sellers_{}.json"),
    (re.compile(r"/vol\d+/part\d+/(\d+)/info/price-history\.json$"), "price_history_{}.json"),
    (re.compile(r"/feedbacks/v\d+/(\d+)$"), "feedbacks_{}.json"),
]


class ReplayTransport(httpx.BaseTransport):
    def __init__(self, folder: str | Path):
        self.folder = Path(folder)

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        for pattern, name in _ROUTES:
            m = pattern.search(request.url.path)
            if m:
                f = self.folder / name.format(m.group(1))
                if f.exists():
                    return httpx.Response(200, json=json.loads(f.read_text(encoding="utf-8")), request=request)
                break
        return httpx.Response(404, text="Not Found", request=request)
