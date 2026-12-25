"""Wait for the published build before sending any test orders to Render."""
import os
import re
import time
from pathlib import Path

import httpx


ROOT = Path(__file__).resolve().parents[1]


def verify(client, version):
    response = client.get("/health")
    if response.status_code in (502, 503, 504):
        return f"gateway returned {response.status_code}"
    response.raise_for_status()
    if response.headers.get("x-twiggy-version") != version:
        return "waiting for the new server"
    if response.json().get("status") != "ok" or "no-store" not in response.headers.get("cache-control", ""):
        raise RuntimeError("Invalid health response")
    for name in ("index.html", "store.js", "voice.js", "api.js"):
        asset = client.get("/" if name == "index.html" else "/" + name)
        if asset.status_code in (502, 503, 504):
            return f"asset unavailable ({asset.status_code})"
        if asset.raise_for_status().content != (ROOT / "frontend" / name).read_bytes():
            return f"waiting for {name}"
        if name == "index.html" and "frame-ancestors 'none'" not in asset.headers.get("content-security-policy", ""):
            raise RuntimeError("Missing framing protection")
    return None


def main():
    source = (ROOT / "backend/app/main.py").read_text(encoding="utf-8")
    version = re.search(r'FastAPI\(.*?version="([^"]+)"', source)[1]
    start = time.monotonic()
    with httpx.Client(base_url=os.environ["TWIGGY_TEST_ORIGIN"], timeout=65, trust_env=False) as client:
        while time.monotonic() - start < 480:
            try:
                reason = verify(client, version)
            except httpx.TransportError as error:
                reason = type(error).__name__
            if not reason:
                print(f"Verified Twiggy {version} and four frontend files after {time.monotonic()-start:.1f}s")
                return
            print(reason, flush=True)
            time.sleep(15)
    raise SystemExit("Timed out waiting for the release")


if __name__ == "__main__":
    main()
