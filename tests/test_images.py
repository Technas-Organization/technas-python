"""``t.images``: FLUX images, the providers list, the limits and the checks made before any call."""

from __future__ import annotations

import json
from typing import Any, Callable, List

import httpx
import pytest

from technas import ImageProvider, Limit, Technas
from technas.images import AIError, Image, ImageProviders

SECRET = "tps_test_pk_demo12345678.whsec_demo"
PNG = b"\x89PNG\r\n\x1a\nimage"


def _client(answer: Callable[[httpx.Request], httpx.Response], seen: List[httpx.Request]) -> Technas:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return answer(request)
    return Technas(SECRET, http_client=httpx.Client(transport=httpx.MockTransport(handler)))


def _answer(request: httpx.Request) -> httpx.Response:
    if request.url.host == "media.technas.fr":
        return httpx.Response(200, content=PNG)
    return httpx.Response(200, json={"id": "img-1", "url": "https://media.technas.fr/x.png?sig", "provider": "flux",
                                     "model": "flux.1-schnell", "width": 1024, "height": 768, "steps": 4, "seed": 7,
                                     "credits_charged": 2})


def test_generate_sends_the_prompt_and_saves_the_png(tmp_path):
    seen: List[httpx.Request] = []
    t = _client(_answer, seen)
    image = t.images.generate("A red bicycle against a blue wall", width=1024, height=768, seed=7)
    assert isinstance(image, Image) and image.credits_charged == 2 and image.provider == ImageProvider.FLUX.value
    request = seen[0]
    assert (request.method, str(request.url)) == ("POST", "https://pay-api.technas.fr/v1/images")
    assert json.loads(request.content) == {"prompt": "A red bicycle against a blue wall", "width": 1024, "height": 768,
                                           "steps": 4, "provider": "flux", "seed": 7}
    path = image.save(tmp_path / "velo.png")
    assert open(path, "rb").read() == PNG
    assert "url" not in repr(image)


def test_providers_say_which_are_open():
    seen: List[httpx.Request] = []
    t = _client(lambda _r: httpx.Response(200, json={
        "providers": [{"id": "flux", "model": "flux.1-schnell", "enabled": True, "credits_per_image_1024": 2}],
        "default": "flux", "limits": {"images_per_day": 200, "images_concurrent": 1}}), seen)
    out = t.images.providers()
    assert isinstance(out, ImageProviders) and out.enabled == ["flux"] and out.images_per_day == 200


@pytest.mark.parametrize("kw", [{"width": 100}, {"width": 1536, "height": 1536}, {"steps": 9}, {"seed": -1},
                                {"provider": ""}])
def test_bad_values_are_refused_before_any_call(kw: Any):
    seen: List[httpx.Request] = []
    t = _client(_answer, seen)
    with pytest.raises(AIError):
        t.images.generate("x", **kw)
    assert seen == []


def test_the_daily_cap_is_a_limit():
    seen: List[httpx.Request] = []
    t = _client(lambda _r: httpx.Response(429, json={"code": "images_per_day", "message": "Daily image limit reached",
                                                    "limit_code": "images_per_day", "limit": 200},
                                          headers={"Retry-After": "3600"}), seen)
    with pytest.raises(AIError) as caught:
        t.images.generate("x")
    assert getattr(caught.value, "limit", None) in (Limit.IMAGES_PER_DAY, "images_per_day") \
        or caught.value.code == "images_per_day"


def test_no_credits():
    t = _client(lambda _r: httpx.Response(402, json={"code": "insufficient_credits", "message": "top up"}), [])
    with pytest.raises(AIError) as caught:
        t.images.generate("x")
    assert caught.value.code == "insufficient_credits"
