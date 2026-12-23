"""Local static preview server that applies the repository's global Pages headers."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import argparse

ROOT = Path(__file__).resolve().parents[1] / "public"
HEADER_FILE = ROOT / "_headers"


def load_global_headers():
    headers = []
    in_global_block = False
    for raw_line in HEADER_FILE.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            if in_global_block:
                break
            continue
        if line == "/*":
            in_global_block = True
            continue
        if in_global_block and ":" in line:
            name, value = line.split(":", 1)
            headers.append((name.strip(), value.strip()))
    return headers


GLOBAL_HEADERS = load_global_headers()


class PagesHeaderHandler(SimpleHTTPRequestHandler):
    def end_headers(self):
        for name, value in GLOBAL_HEADERS:
            self.send_header(name, value)
        super().end_headers()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=4173)
    args = parser.parse_args()
    handler = partial(PagesHeaderHandler, directory=str(ROOT))
    server = ThreadingHTTPServer(("127.0.0.1", args.port), handler)
    print(f"Serving {ROOT} with {len(GLOBAL_HEADERS)} global headers on {args.port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
