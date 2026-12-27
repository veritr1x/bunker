"""A mod pack's control program states which frame it reads (external_mods.game)."""

import pytest
from external_mods.game import GameProgram
from pydantic.v1 import ValidationError


@pytest.mark.parametrize("abi", [1, 2, 3])
def test_each_frame_version_is_accepted(abi):
    assert GameProgram(file="control.wasm", abi=abi).abi == abi


def test_an_unknown_frame_version_is_refused():
    with pytest.raises(ValidationError):
        GameProgram(file="control.wasm", abi=4)


@pytest.mark.parametrize("abi", [2, 3])
def test_overlay_images_need_the_second_frame_or_later(abi):
    assert GameProgram(file="control.wasm", abi=abi, images=["mark.png"]).images == ["mark.png"]
    with pytest.raises(ValidationError, match="2 or 3"):
        GameProgram(file="control.wasm", images=["mark.png"])
