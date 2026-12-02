"""The second screen's three tabs (second_base.html) and what tells its pages a fight is on."""
from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

import bunker_text
from web import config

router = APIRouter()
templates = Jinja2Templates(directory=str(config.ROOT / "web" / "templates"))
bunker_text.install(templates)


def page(request: Request, name: str, tab: str, **context):
    return templates.TemplateResponse(request, name, {"tab": tab, **context})


def battle_on() -> bool:
    """Whether a fight is running now: the Battle tab takes the screen while it is."""
    return False


@router.get("/")
async def home():
    return RedirectResponse("/second/map")


@router.get("/second/bunker")
async def bunker(request: Request):
    return page(request, "second_bunker.html", "bunker")


@router.get("/second/map")
async def map_tab(request: Request):
    return page(request, "second_base.html", "map")


@router.get("/second/battle")
async def battle_tab(request: Request):
    return page(request, "second_base.html", "battle")


@router.get("/second/state")
async def state():
    return {"battle": battle_on()}
