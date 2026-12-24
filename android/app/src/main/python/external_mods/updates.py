"""Reversible changes to the local source library. Only Apply changes the player."""

import hashlib
import json
import re
import tempfile
from pathlib import Path


class ReviewError(ValueError):
    def __init__(self, info):
        self.info = info
        super().__init__(f"{info['id']} is already installed. Review the replacement first.")


def info(mod, digest, platform):
    """Return the summary metadata recorded for an installed or incoming mod."""
    return {
        "name": mod.name,
        "author": mod.author,
        "version": mod.version,
        "digest": digest,
        "native": mod.native.get(platform),
        "revision": mod.campaign.revision if mod.campaign else None,
    }


def exact(folder, mod, platform):
    """Require a managed mod folder to contain only its manifest and declared files."""
    if {p.name for p in folder.iterdir()} != {"mod.json", *mod.files(platform)}:
        raise ValueError("This folder contains other files. Move it aside manually to keep them.")


def previous(root, key, platform, verify=False):
    """Find and validate the previous installation backup for a mod."""
    from . import MAX_MANIFEST, parse, read_pack, regular  # noqa: PLC0415 - avoids circular import with package __init__

    prefix = ".previous-" + key + "-"
    matches = [p for p in root.glob(prefix + "?" * 64) if re.fullmatch("[0-9a-f]{64}", p.name[len(prefix) :])]
    if not matches:
        return None
    if len(matches) != 1:
        raise ValueError(f"Several backups found for {key}. Keep only one previous version.")
    folder = matches[0]
    if folder.is_symlink() or folder.resolve().parent != root.resolve():
        raise ValueError(f"Linked backup for {key}")
    digest = folder.name[len(prefix) :]
    if verify:
        mod, actual, _ = read_pack(folder, platform=platform, existing=True)
        if digest != actual:
            raise ValueError(f"The backup for {key} changed. No files were replaced.")
        exact(folder, mod, platform)
    else:
        # Refresh need not rehash hundreds of MiB of inactive files.
        with regular(folder / "mod.json").open("rb") as f:
            mod = parse(f.read(MAX_MANIFEST + 1), platform)
    if mod.id != key:
        raise ValueError(f"Wrong mod in backup for {key}")
    return info(mod, digest, platform)


def backup(root, key, digest):
    """Return the backup path for a mod and digest."""
    return root / f".previous-{key}-{digest}"


def exchange(root, installed, incoming, old, platform):
    """Swap an installed mod folder with an incoming update, restoring on failure."""
    mod, digest, target = installed
    if target != root / mod.id:
        raise ValueError(f"Update {mod.id} in its original folder instead.")
    exact(target, mod, platform)
    held = backup(root, mod.id, digest)
    if held.exists() or held.is_symlink():
        raise ValueError(f"Backup already exists for this copy of {mod.id}.")
    # Directories stay on the same volume. A failed rename cannot destroy
    # the previous installation, including if the user has a file open.
    target.rename(held)
    try:
        incoming.rename(target)
    except BaseException:
        held.rename(target)
        raise
    if old:
        path = backup(root, mod.id, old["digest"])
        if path != incoming:
            try:
                with tempfile.TemporaryDirectory(dir=root, prefix=".retired-") as tmp:
                    path.rename(Path(tmp) / "pack")
            except OSError:
                if path.exists():
                    target.rename(incoming)
                    held.rename(target)
                    raise


def install(tools, root, folder, mod, digest, platform, review):
    """Install a new mod or replace an existing one after the reviewed digest check."""
    from . import scan, state  # noqa: PLC0415 - avoids circular import with package __init__

    installed = scan(tools, platform)[0].get(mod.id)
    target = root / mod.id
    if not installed:
        if target.exists() or target.is_symlink() or review:
            raise ValueError(f"Cannot replace {mod.id}. Refresh and check its folder.")
        folder.rename(target)
        return mod.id
    current, was, path = installed
    if was == digest and not review:
        raise ValueError(f"{mod.name} v{mod.version} is already installed and identical to this ZIP.")
    if path != target:
        raise ValueError(f"{mod.id} is already installed in {path.name}. Update that folder manually.")
    exact(path, current, platform)
    old = previous(root, mod.id, platform, verify=True)
    active = next((row["digest"] for row in state(tools)["active"] if row["id"] == mod.id), None)
    if active and active not in (was, digest):
        raise ValueError("Apply or restore the pending version before importing another update.")
    details = {
        "id": mod.id,
        "current": info(current, was, platform),
        "incoming": info(mod, digest, platform),
        "previous": old,
        "active": active,
    }
    token = hashlib.sha256(json.dumps(details, sort_keys=True).encode()).hexdigest()
    if not review:
        raise ReviewError(dict(details, review=token))
    if review != token or was == digest:
        raise ValueError("The pack or library changed. Import again to review it.")
    exchange(root, installed, folder, old, platform)
    return mod.id


def restore(tools, key, digest, prior, platform):
    """Restore a previously backed-up version after verifying the installed and prior digests."""
    from . import library, scan  # noqa: PLC0415 - avoids circular import with package __init__

    root = library(tools, platform)
    installed = scan(tools, platform)[0].get(key)
    if not installed or installed[1] != digest:
        raise ValueError("The installed mod changed. Refresh before restoring it.")
    old = previous(root, key, platform, verify=True)
    if not old or old["digest"] != prior:
        raise ValueError("The previous version changed. Refresh before restoring it.")
    exchange(root, installed, backup(root, key, prior), old, platform)
