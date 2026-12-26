"""The second screen's three tabs (second_base.html) and what tells its pages a fight is on."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse
from pod_template_cache import page_templates as templates

router = APIRouter()


def page(request: Request, name: str, tab: str, **context):
    """Render a second-screen page template with its active tab and context."""
    return templates.TemplateResponse(request, name, {"tab": tab, **context})


def battle_on() -> bool:
    """Whether a fight is running now: the Battle tab takes the screen while it is."""
    import second_battle  # noqa: PLC0415 - deferred until status check; avoids circular import with second_battle

    return second_battle.battle_on()


@router.get("/")
async def home():
    """Redirect the second screen root to its map page."""
    return RedirectResponse("/second/map")


@router.get("/second/bunker")
async def bunker(request: Request):
    """Show the second screen's Bunker tab."""
    return page(request, "second_bunker.html", "bunker")


@router.get("/second/state")
async def state():
    """Report whether the Battle tab should be active."""
    return {"battle": battle_on()}
