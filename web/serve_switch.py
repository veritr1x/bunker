"""Open an offline, game-free Switch builder on this computer."""

import argparse
import json
import webbrowser
from functools import partial
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class Builder(SimpleHTTPRequestHandler):
    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".mjs": "text/javascript",
        ".js": "text/javascript",
        ".wasm": "application/wasm",
        ".nro": "application/octet-stream",
    }

    def send_head(self):
        if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
            self.send_error(HTTPStatus.BAD_REQUEST)
            return None
        if self.path == "/":
            self.path = "/index.html"
        path = Path(self.translate_path(self.path)).resolve()
        if not path.is_relative_to(self.directory) or not path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return None
        return super().send_head()

    def log_message(self, fmt, *args):
        pass


def local_builder(directory: Path):
    root = directory.resolve(strict=True)
    info = json.loads((root / "version.json").read_text(encoding="utf-8"))
    if not info.get("switchOnly") or not (root / "index.html").is_file():
        raise ValueError("Choose the output directory of build_site.py --switch-only")
    return ThreadingHTTPServer(("127.0.0.1", 0), partial(Builder, directory=str(root)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--no-open", action="store_true", help="print the local URL without opening a tab")
    args = parser.parse_args()
    with local_builder(args.directory) as http:
        url = f"http://127.0.0.1:{http.server_port}/"
        print(f"Bunker Switch builder at {url}", flush=True)
        print("Keep this window open while building. Press Ctrl+C to stop.", flush=True)
        if not args.no_open:
            webbrowser.open(url)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
