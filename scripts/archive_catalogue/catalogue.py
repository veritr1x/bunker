"""Refresh the Archive's numeric lookups against a prepared Bunker checkout.

Run this offline with both original masters when updating the server pin.
Only IDs, slot conditions and banner lookup keys go into the player.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
OUTPUT = HERE.parents[1] / "app/archive/draws.json"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def export(server, master, folder, go):
    folder.mkdir()
    overlay = folder / "overlay.json"
    target = server / "internal/service/archive_draws_test.go"
    overlay.write_text(json.dumps({"Replace": {str(target): str(HERE / "draws_test.go")}}), encoding="utf-8")
    subprocess.run([go, "test", "-overlay=" + str(overlay), "-count=1", "-run", "^TestArchiveDraws$",
                    "./internal/service"], check=True, cwd=server,
                   env={**os.environ, "CGO_ENABLED": "0", "BUNKER_TEST_MASTER": str(master.resolve()),
                        "ARCHIVE_DRAW_DIR": str(folder)})
    return collect(folder, server)


def collect(folder, server):
    source = read(folder / "draws.json")
    details = read(folder / "summon-details.json")
    listing = read(folder / "summon-list.json")
    extra = {row["id"]: row for row in listing["summons"]}
    paid = set(listing.get("paid", ()))
    standard = set(map(int, source["Since"]))
    optional = {(x["id"], x["asset"]): x["title"] for x in
                read(server / "internal/masterdata/japanese_campaigns.json")}
    banners = {}
    for key in sorted(source["Banners"], key=int):
        source_row = source["Banners"][key]
        detail = details.get(key, {})
        row = {"asset": source_row["Asset"]}
        if int(key) in paid:
            row["paid"] = True
        if source_row["Optional"]:
            row["optional"] = optional[int(key), row["asset"]]
        if source_row["Ticket"]:
            row["ticket"] = source_row["Ticket"]
        for field in ("start", "follows"):
            value = extra.get(int(key), {}).get(field)
            if value:
                row[field] = value

        featured = set(source_row["Featured"] or ())
        selected = set(source_row["Selection"] or ())
        general = set(source_row["General"] or ())
        # A restricted lineup can include a costume without a pickup rate.
        # Conversely, shared shops often include costumes with no draw slot.
        selected.update(general - standard)
        if detail.get("only"):
            selected.update(featured)
            # A restricted pool can contain regular costumes at ordinary
            # odds. They still belong to this volume's selection.
            selected.update(general.intersection(detail.get("costumes", ())))
            featured.clear()
        selected.difference_update(featured)
        general.difference_update(featured | selected)
        if not set(detail.get("costumes", ())) <= featured | selected | general:
            raise ValueError(f"Unresolved lineup for {key}")
        if featured:
            row["featured"] = sorted(featured)
        if selected:
            row["selection"] = sorted(selected)
            if source_row["Unowned"]:
                row["unowned"] = source_row["Unowned"]
            if source_row["Steps"]:
                row["steps"] = source_row["Steps"]
        if general:
            # Most banners share the regular pool. A featured item always
            # wins on lookup, so the shared pool may include those items.
            if general | ((featured | selected) & standard) == standard:
                row["pool"] = True
            else:
                row["pool"] = sorted(general)
        if featured or selected or general:
            banners[key] = row
    return source["Pairs"], {"since": source["Since"], "banners": banners}


def combine(global_data, japan_data):
    pairs, gl = global_data
    jp_pairs, jp = japan_data
    if pairs != jp_pairs:
        raise ValueError("Mismatched costume weapon IDs")
    # One row per banner keeps pin updates reviewable. Resolve the Japan
    # differences at load time, never mix the two regions' campaigns.
    changes = {k: jp["banners"].get(k) for k in sorted(gl["banners"].keys() | jp["banners"].keys(), key=int)
               if jp["banners"].get(k) != gl["banners"].get(k)}
    def dump(value):
        return json.dumps(value, separators=(",", ":"))

    def records(rows):
        return "{\n" + ",\n".join(f'    "{k}":{dump(v)}' for k, v in rows.items()) + "\n  }"

    return ('{\n  "pairs":' + dump(pairs) + ',\n  "global_since":' + dump(gl["since"]) +
            ',\n  "jp_since":' + dump(jp["since"]) + ',\n  "global":' + records(gl["banners"]) +
            ',\n  "jp_changes":' + records(changes) + '\n}\n')


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", type=Path, required=True)
    parser.add_argument("--global-master", type=Path, required=True)
    parser.add_argument("--jp-master", type=Path, required=True)
    parser.add_argument("--go", default="go")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        data = combine(*(export(args.server.resolve(), path, Path(temp) / name, args.go)
                         for name, path in (("global", args.global_master), ("jp", args.jp_master))))
    if args.check:
        if OUTPUT.read_text(encoding="utf-8") != data:
            raise SystemExit("Archive draws.json is out of date")
    else:
        OUTPUT.write_text(data, encoding="utf-8", newline="\n")
