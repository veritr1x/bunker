"""Open the standalone Switch builder or preview both generated Pages projects locally."""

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
        if self.path.split("?", 1)[0] == self.server.start_path:
            self.path = self.server.start_path + "index.html"
        path = Path(self.translate_path(self.path)).resolve()
        if not any(path.is_relative_to(root) for root in self.server.roots) or not path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return None
        return super().send_head()

    def log_message(self, fmt, *args):
        pass


def local_builder(directory: Path, *, full=False):
    root = directory.resolve(strict=True)
    site = root / "bunker" if full else root
    info = json.loads((site / "version.json").read_text(encoding="utf-8"))
    if full:
        companion = root / "reincomp"
        roots = (site, companion)
        required = (site / "index.html", site / "switch/global.nro.pack", companion / "switch/jp.nro.pack",
                    *(site / "bundles" / name for name in ("android.zip", "ios-framework.zip", "ios-python.zip")))
        if (info.get("switchOnly") or not info.get("jp", {}).get("separateSite")
                or any(folder.resolve() != folder for folder in roots)
                or any(not path.is_file() for path in required)):
            raise ValueError("Choose the parent of the two complete --pages projects, bunker and reincomp")
    elif not info.get("switchOnly") or not (site / "index.html").is_file():
        raise ValueError("Choose the output directory of build_site.py --switch-only")
    else:
        roots = (site,)
    http = ThreadingHTTPServer(("127.0.0.1", 0), partial(Builder, directory=str(root)))
    http.start_path = "/bunker/" if full else "/"
    http.roots = roots
    return http


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--full", action="store_true", help="serve the bunker/ and reincomp/ projects together")
    parser.add_argument("--no-open", action="store_true", help="print the local URL without opening a tab")
    args = parser.parse_args()
    with local_builder(args.directory, full=args.full) as http:
        url = f"http://127.0.0.1:{http.server_port}{http.start_path}"
        print(f"Bunker {'web' if args.full else 'Switch'} builder at {url}", flush=True)
        print("Keep this window open while building. Press Ctrl+C to stop.", flush=True)
        if not args.no_open:
            webbrowser.open(url)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
