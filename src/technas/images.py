"""``t.images``: generate images with your Technas secret, paid in the same AI credits as ``t.llm``.

    from technas import Technas, ImageProvider
    t = Technas()                                   # reads TECHNAS_SECRET
    image = t.images.generate("A red bicycle against a blue wall, morning light", width=1024, height=768)
    image.save("velo.png")                          # the URL expires: save or download it now
    print(image.credits_charged)

Today the only provider is ``ImageProvider.FLUX`` (FLUX.1 [schnell], on Technas' own graphics card, open to
every key by default). Other providers will be added to the same list, off by default: your environment
opens them in the Technas Console (app › API access). ``t.images.providers()`` says which ones your key may use.

Write prompts for FLUX:

* describe what you want to SEE. A negative instruction makes the thing appear: "no bicycle" draws a bicycle;
* FLUX renders text poorly (letters, logos, signs) and draws hands badly: add text afterwards, in code;
* ``seed`` makes a result repeatable; ``steps`` (1 to 8, default 4) trades speed for detail.

Limits: one image at a time per environment and a daily cap (``Limit.IMAGES_CONCURRENT``,
``Limit.IMAGES_PER_DAY``, raised as ``LimitReached``). Too few credits: ``AIError`` ``insufficient_credits``.
Server side only: the secret never goes to a browser or a mobile app.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, List, Mapping, Optional, Union

import httpx

from ._ai import DEFAULT_BASE_URL, AIError, Transport, number, refuse
from .names import ImageProvider

__all__ = ["Images", "Image", "ImageProvider", "ImageProviders", "ImageProviderInfo", "AIError"]

SIDE_MIN, SIDE_MAX, PIXELS_MAX = 256, 1536, 1024 * 1024
STEPS_MAX = 8
PROMPT_MAX = 2000


@dataclass(frozen=True)
class ImageProviderInfo:
    provider: str
    model: str
    #: True when your environment may use it (the Technas Console sets the list).
    enabled: bool
    credits_per_image_1024: int = 0


@dataclass(frozen=True)
class ImageProviders:
    providers: List[ImageProviderInfo] = field(default_factory=list)
    default: Optional[str] = None
    images_per_day: int = 0

    @property
    def enabled(self) -> List[str]:
        return [p.provider for p in self.providers if p.enabled]


@dataclass(frozen=True)
class Image:
    """A generated PNG. ``url`` expires within minutes: ``save`` or ``download`` it right away."""

    url: str = field(repr=False)
    id: str = ""
    provider: str = ImageProvider.FLUX.value
    model: str = ""
    width: int = 0
    height: int = 0
    steps: int = 0
    seed: Optional[int] = None
    #: AI credits charged. Credits are not money: there is no price here.
    credits_charged: int = 0
    _http: Any = field(default=None, repr=False, compare=False)

    def download(self) -> bytes:
        """The PNG bytes."""
        try:
            response = (self._http or httpx).get(self.url, timeout=60.0)
        except httpx.HTTPError as exc:
            raise AIError("unavailable", "The image could not be downloaded") from exc
        if response.status_code != 200:
            raise AIError("image_expired" if response.status_code in (403, 404) else "unavailable",
                          "The image URL has expired: generate it again" if response.status_code in (403, 404)
                          else f"HTTP {response.status_code}", response.status_code)
        return response.content

    def save(self, path: Union[str, "os.PathLike[str]"]) -> str:
        """Write the PNG to ``path`` and return the path."""
        data = self.download()
        with open(path, "wb") as handle:
            handle.write(data)
        return os.fspath(path)


class Images:
    """``generate`` and ``providers``. Created by ``Technas().images``, or on its own."""

    def __init__(self, secret: Optional[str] = None, *, base_url: str = DEFAULT_BASE_URL, timeout: float = 150.0,
                 http_client: Optional[httpx.Client] = None) -> None:
        self._transport = Transport(secret, base_url, timeout, http_client)

    def __repr__(self) -> str:
        return f"Images(base_url={self._transport.base_url!r})"

    def providers(self) -> ImageProviders:
        """The image providers, and which ones your environment may use."""
        data = self._transport.json("GET", "/v1/images/providers")
        rows = [ImageProviderInfo(provider=str(p.get("id")), model=str(p.get("model") or ""),
                                  enabled=p.get("enabled") is True,
                                  credits_per_image_1024=int(number(p.get("credits_per_image_1024"))))
                for p in data.get("providers") or [] if isinstance(p, Mapping) and p.get("id")]
        limits = data.get("limits") if isinstance(data.get("limits"), Mapping) else {}
        return ImageProviders(providers=rows, default=data.get("default") if isinstance(data.get("default"), str) else None,
                              images_per_day=int(number(limits.get("images_per_day"))))

    def generate(self, prompt: str, *, width: int = 1024, height: int = 1024, steps: int = 4,
                 seed: Optional[int] = None, provider: Union[ImageProvider, str] = ImageProvider.FLUX) -> Image:
        """One image (PNG). ``width`` and ``height``: 256 to 1536, at most 1024 × 1024 pixels in all.

        Takes about 15 seconds. Charged only when an image comes back.
        """
        if isinstance(provider, Enum):
            provider = provider.value
        if not isinstance(prompt, str) or not 1 <= len(prompt.strip()) <= PROMPT_MAX:
            raise refuse("prompt", f"is a string of 1 to {PROMPT_MAX} characters")
        for name, side in (("width", width), ("height", height)):
            if not isinstance(side, int) or isinstance(side, bool) or not SIDE_MIN <= side <= SIDE_MAX:
                raise refuse(name, f"is a whole number from {SIDE_MIN} to {SIDE_MAX}")
        if width * height > PIXELS_MAX:
            raise refuse("width", "× height is at most 1024 × 1024 pixels")
        if not isinstance(steps, int) or isinstance(steps, bool) or not 1 <= steps <= STEPS_MAX:
            raise refuse("steps", f"is a whole number from 1 to {STEPS_MAX}")
        if seed is not None and (not isinstance(seed, int) or isinstance(seed, bool) or not 0 <= seed < 2**32):
            raise refuse("seed", "is a whole number from 0 to 4294967295")
        if not isinstance(provider, str) or not provider:
            raise refuse("provider", "is an ImageProvider (ImageProvider.FLUX)")
        body: dict = {"prompt": prompt, "width": width, "height": height, "steps": steps, "provider": provider}
        if seed is not None:
            body["seed"] = seed
        data = self._transport.json("POST", "/v1/images", json=body)
        url = data.get("url")
        if not isinstance(url, str) or not url:
            raise AIError("image_failed", "The image could not be generated", 502)
        return Image(url=url, id=str(data.get("id") or ""), provider=str(data.get("provider") or provider),
                     model=str(data.get("model") or ""), width=int(number(data.get("width"))) or width,
                     height=int(number(data.get("height"))) or height, steps=int(number(data.get("steps"))) or steps,
                     seed=data.get("seed") if isinstance(data.get("seed"), int) else seed,
                     credits_charged=int(number(data.get("credits_charged"))), _http=self._transport.http)

    def close(self) -> None:
        self._transport.close()

    def __enter__(self) -> "Images":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()
