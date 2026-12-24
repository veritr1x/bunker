"""Protect local edits when updating previously prepared sources."""

from types import SimpleNamespace

import pytest
from prepare import digest, validate_update


@pytest.fixture
def prepared(tmp_path):
    target = tmp_path / "desktop_runtime.py"
    target.write_bytes(b"previous")
    previous = {target.name: digest(target)}
    target.write_bytes(b"incoming")
    incoming = {target.name: digest(target)}
    return SimpleNamespace(root=tmp_path, target=target, previous=previous, incoming=incoming)


def test_checkout_already_matches_updated_overlay(prepared):
    validate_update(prepared.root, prepared.previous, prepared.incoming)


def test_previous_copy_can_be_updated_or_removed(prepared):
    prepared.target.write_bytes(b"previous")
    validate_update(prepared.root, prepared.previous, prepared.incoming)
    validate_update(prepared.root, prepared.previous, {})


@pytest.mark.parametrize("incoming_kind", ["updated", "removed"])
def test_edited_copy_cannot_be_overwritten_or_removed(prepared, incoming_kind):
    prepared.target.write_bytes(b"local edit")
    incoming = prepared.incoming if incoming_kind == "updated" else {}
    with pytest.raises(RuntimeError, match="Generated file was edited"):
        validate_update(prepared.root, prepared.previous, incoming)


def test_unrelated_file_is_protected(prepared):
    prepared.target.write_bytes(b"unrelated")
    with pytest.raises(RuntimeError, match="did not make it"):
        validate_update(prepared.root, {}, prepared.incoming)
