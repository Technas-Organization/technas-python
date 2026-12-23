"""``t.social``: read a person's own Instagram or TikTok profile and posts, once they agreed. Read only.

One link per person of your app, under YOUR identifier. The access token never leaves Technas::

    from technas import Technas
    from technas.social import SocialOutcome

    t = Technas()                                             # reads TECHNAS_SECRET
    awa = t.social.account("user-42")                         # SocialProvider.INSTAGRAM, the default

    link = awa.connect(return_url="https://example.com/profile")
    redirect_to(link.url)                                     # the person agrees on Instagram, then comes back

    # back on your page: ?social=linked&provider=instagram&link=user-42
    if SocialOutcome.of(request.query) is SocialOutcome.LINKED:
        profile = awa.profile(limit=12)
        print(profile.username, profile.bio)
        for post in profile.posts:
            print(post.caption, post.cover_url)               # copy the image: Instagram's address expires

    awa.disconnect()                                          # forget the access

    awa_tiktok = t.social.account("user-42", SocialProvider.TIKTOK)    # the same four gestures

On TikTok, a post is a video and ``post.cover_url`` its cover: TikTok never gives the video file.

``return_url`` is declared first in the Technas Console (app, API access, return URLs), and the ``social`` service is
switched on there. Errors are the ``AIError`` of every product; one has its own class because your code acts on
it: ``NotLinked`` (nobody linked, or access removed or expired: ``connect`` again).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, Mapping, Optional, Tuple

from ._ai import DEFAULT_BASE_URL, AIError, Transport

__all__ = ["Social", "SocialAccount", "SocialProvider", "SocialLink", "SocialStatus", "SocialProfile", "SocialPost",
           "SocialMedia", "MediaType", "SocialOutcome", "NotLinked"]

_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
MAX_POSTS = 50


class _Constant(str, Enum):
    def __str__(self) -> str:
        return str(self.value)


class SocialProvider(_Constant):
    #: A professional account (business or creator).
    INSTAGRAM = "instagram"
    #: Any account. Covers and captions, never the video file.
    TIKTOK = "tiktok"


class MediaType(_Constant):
    IMAGE = "image"
    VIDEO = "video"
    ALBUM = "album"


class SocialOutcome(_Constant):
    """How the person came back to your ``return_url``."""

    LINKED = "linked"
    #: The person said no.
    REFUSED = "refused"
    #: The person agreed, but unticked what is needed to read the profile.
    MISSING_PERMISSION = "missing_permission"
    ERROR = "error"

    @staticmethod
    def of(query: Mapping[str, Any]) -> Optional["SocialOutcome"]:
        """Read from the query of your return page; ``None`` when the person did not come from a connection.
        It says what to SHOW: what is linked is read with ``status()``, never trusted from the address."""
        try:
            return SocialOutcome(str(query.get("social")))
        except ValueError:
            return None


class NotLinked(AIError):
    """No usable access under this name. ``expired``: there was one, removed on the network or out of date."""

    @property
    def expired(self) -> bool:
        return self.code == "relink_required"


@dataclass(frozen=True)
class SocialLink:
    #: Send the person here. It works once: never store it, never log it.
    url: str = field(repr=False)
    #: Seconds before it stops working.
    expires_in: Optional[int] = None


@dataclass(frozen=True)
class SocialStatus:
    #: An access that works now: ``profile()`` can be read.
    linked: bool
    #: The provider can be connected at all.
    available: bool
    username: Optional[str] = None
    since: Optional[datetime] = None
    #: There was an access, and the person must agree again.
    needs_relink: bool = False


@dataclass(frozen=True)
class SocialMedia:
    type: MediaType
    url: str
    thumbnail_url: Optional[str] = None

    @property
    def still_url(self) -> Optional[str]:
        """An image in every case: the picture itself, or the thumbnail of a video."""
        return self.thumbnail_url if self.type is MediaType.VIDEO else self.url


@dataclass(frozen=True)
class SocialPost:
    id: str
    type: MediaType
    caption: str
    url: str
    published_at: Optional[datetime]
    media: Tuple[SocialMedia, ...]

    @property
    def cover_url(self) -> Optional[str]:
        """The first image of the post. It expires (hours on TikTok, days on Instagram): copy it, do not store the address."""
        return next((m.still_url for m in self.media if m.still_url), None)


@dataclass(frozen=True)
class SocialProfile:
    provider: SocialProvider
    username: str
    name: str
    bio: str
    website: Optional[str]
    picture_url: Optional[str]
    url: str
    posts_count: int
    posts: Tuple[SocialPost, ...]


def _https(value: Any) -> Optional[str]:
    return value if isinstance(value, str) and value.startswith("https://") else None


def _text(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _type(value: Any) -> MediaType:
    try:
        return MediaType(value)
    except ValueError:
        return MediaType.IMAGE


def _published(value: Any) -> Optional[datetime]:
    # Instagram writes +0000, which fromisoformat refuses before Python 3.11.
    try:
        return datetime.strptime(_text(value).replace("Z", "+0000"), "%Y-%m-%dT%H:%M:%S%z")
    except ValueError:
        return None


def _dicts(value: Any) -> Tuple[Dict[str, Any], ...]:
    return tuple(x for x in value if isinstance(x, dict)) if isinstance(value, list) else ()


def _post(raw: Dict[str, Any]) -> SocialPost:
    media = tuple(SocialMedia(_type(m.get("type")), m["url"], _https(m.get("thumbnail_url")))
                  for m in _dicts(raw.get("media")) if _https(m.get("url")))
    return SocialPost(_text(raw.get("id")), _type(raw.get("type")), _text(raw.get("caption")), _text(raw.get("url")),
                      _published(raw.get("published_at")), media)


class SocialAccount:
    """One person's account on one network: ``connect``, ``status``, ``profile``, ``disconnect``."""

    def __init__(self, transport: Transport, name: str, provider: SocialProvider) -> None:
        if not isinstance(name, str) or not _NAME.match(name):
            raise AIError("invalid_request", "account(name): your identifier for the person, lowercase letters, "
                                             "digits, - and _, 64 at most")
        self._transport = transport
        self.name = name
        self.provider = SocialProvider(provider)
        self._path = f"/v1/social/links/{self.provider}/{name}"

    def __repr__(self) -> str:
        return f"SocialAccount({self.name!r}, {self.provider.value!r})"

    def _ask(self, method: str, path: str, **options: Any) -> Dict[str, Any]:
        try:
            return self._transport.json(method, path, **options)
        except AIError as error:
            if error.code in ("not_linked", "relink_required"):
                raise NotLinked(error.code, error.message, error.status) from None
            raise

    def connect(self, *, return_url: str, expires_in: Optional[int] = None) -> SocialLink:
        """The address where the person agrees. ``expires_in``: seconds, 300 to 172800 (two days)."""
        if _https(return_url) is None:
            raise AIError("invalid_request", "return_url: an https:// address declared in the Technas Console")
        body: Dict[str, Any] = {"provider": self.provider.value, "name": self.name, "return_url": return_url}
        if expires_in is not None:
            body["expires_in"] = expires_in
        raw = self._ask("POST", "/v1/social/links", json=body)
        url = _https(raw.get("url"))
        if url is None:
            raise AIError("unavailable", "Technas returned no connection link: try again")
        seconds = raw.get("expires_in")
        return SocialLink(url, seconds if isinstance(seconds, int) else None)

    def status(self) -> SocialStatus:
        raw = self._ask("GET", self._path)
        since, relink = raw.get("since"), raw.get("needs_relink") is True
        return SocialStatus(linked=raw.get("linked") is True and not relink, available=raw.get("available") is True,
                            username=_text(raw.get("username")) or None, needs_relink=relink,
                            since=datetime.fromtimestamp(since, timezone.utc) if isinstance(since, int) and since else None)

    def profile(self, *, limit: int = 25) -> SocialProfile:
        """The profile and the latest posts (``limit``: 1 to 50). ``NotLinked`` when there is no usable access."""
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_POSTS:
            raise AIError("invalid_request", f"limit: a whole number from 1 to {MAX_POSTS}")
        raw = self._ask("GET", f"{self._path}/profile", params={"limit": limit})
        count = raw.get("posts_count")
        return SocialProfile(provider=self.provider, username=_text(raw.get("username")), name=_text(raw.get("name")),
                             bio=_text(raw.get("bio")), website=_text(raw.get("website")) or None,
                             picture_url=_https(raw.get("picture_url")), url=_text(raw.get("url")),
                             posts_count=count if isinstance(count, int) else 0,
                             posts=tuple(_post(p) for p in _dicts(raw.get("posts"))))

    def disconnect(self) -> bool:
        """Technas forgets the access. False when nothing was linked."""
        try:
            self._ask("DELETE", self._path)
        except NotLinked:
            return False
        return True


class Social:
    """``t.social``: ``account(name)`` is one person's account, under your own identifier."""

    def __init__(self, secret: Optional[str] = None, *, base_url: Optional[str] = None, timeout: float = 60.0,
                 http_client: Any = None) -> None:
        self._transport = Transport(secret, base_url or DEFAULT_BASE_URL, timeout, http_client)

    def __repr__(self) -> str:
        return f"Social(base_url={self._transport.base_url!r})"

    def account(self, name: str, provider: SocialProvider = SocialProvider.INSTAGRAM) -> SocialAccount:
        """``name``: YOUR stable identifier for the person (never a phone number or an e-mail)."""
        return SocialAccount(self._transport, name, provider)

    def close(self) -> None:
        if self._transport._owns_http:
            self._transport.http.close()

    def __enter__(self) -> "Social":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()
