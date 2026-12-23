"""0.58.0: ``t.social``, a person's own Instagram profile, read with their agreement."""

import json

import httpx
import pytest

from technas import Technas
from technas._ai import AIError
from technas.social import MediaType, NotLinked, SocialOutcome, SocialProvider

PROFILE = {"provider": "instagram", "username": "awa", "name": "Awa", "bio": "Braids", "website": "",
           "picture_url": "https://cdn.example/p.jpg", "url": "https://www.instagram.com/awa/", "posts_count": 2,
           "posts": [
               {"id": "1", "type": "video", "caption": "Before / after", "url": "https://www.instagram.com/reel/1/",
                "published_at": "2026-12-20T10:00:00+0000",
                "media": [{"type": "video", "url": "https://cdn.example/v.mp4", "thumbnail_url": "https://cdn.example/t.jpg"}]},
               {"id": "2", "type": "album", "caption": "", "url": "https://www.instagram.com/p/2/", "published_at": "?",
                "media": [{"type": "image", "url": "javascript:alert(1)"}, {"type": "image", "url": "https://cdn.example/2.jpg"}]}]}


def _social(answer, seen=None):
    def handler(request):
        if seen is not None:
            seen.append(request)
        return httpx.Response(*answer) if isinstance(answer[1], dict) is False else httpx.Response(answer[0], json=answer[1])
    return Technas("tps_test_pk_key.ws_signs", base_url="https://api.example.com",
                   http_client=httpx.Client(transport=httpx.MockTransport(handler))).social


def test_connect_gives_a_link_that_never_prints():
    seen = []
    link = _social((200, {"url": "https://www.instagram.com/oauth/authorize?state=once", "expires_in": 900}), seen) \
        .account("user-42").connect(return_url="https://example.com/back")
    assert link.url.endswith("state=once") and link.expires_in == 900 and "once" not in repr(link)
    assert json.loads(seen[0].content) == {"provider": "instagram", "name": "user-42", "return_url": "https://example.com/back"}
    assert "ws_signs" not in str(seen[0].headers) and "pk_key" not in str(seen[0].url)


def test_a_profile_reads_as_objects():
    seen = []
    profile = _social((200, PROFILE), seen).account("user-42").profile(limit=12)
    assert seen[0].url.path == "/v1/social/links/instagram/user-42/profile" and seen[0].url.params["limit"] == "12"
    assert (profile.provider, profile.username, profile.website, profile.posts_count) == (SocialProvider.INSTAGRAM, "awa", None, 2)
    video, album = profile.posts
    assert video.type is MediaType.VIDEO and video.cover_url == "https://cdn.example/t.jpg" and video.published_at.year == 2026
    assert album.cover_url == "https://cdn.example/2.jpg" and len(album.media) == 1 and album.published_at is None


@pytest.mark.parametrize("code,status,expired", [("not_linked", 404, False), ("relink_required", 409, True)])
def test_no_usable_access_has_its_own_error(code, status, expired):
    account = _social((status, {"code": code, "message": "no"})).account("user-42")
    with pytest.raises(NotLinked) as error:
        account.profile()
    assert error.value.expired is expired and isinstance(error.value, AIError)
    assert account.disconnect() is False


def test_an_expired_access_is_not_linked():
    s = _social((200, {"linked": True, "available": True, "username": "awa", "since": 1797000000, "needs_relink": True})) \
        .account("user-42").status()
    assert not s.linked and s.needs_relink and s.available and s.username == "awa" and s.since.year == 2026


def test_other_refusals_stay_themselves():
    with pytest.raises(AIError) as error:
        _social((403, {"code": "service_disabled", "message": "off"})).account("user-42").status()
    assert error.value.code == "service_disabled" and not isinstance(error.value, NotLinked)


@pytest.mark.parametrize("call", [
    lambda s: s.account("Awa Mensah"), lambda s: s.account("../x"), lambda s: s.account("a").profile(limit=51),
    lambda s: s.account("a").connect(return_url="http://example.com")])
def test_a_mistake_is_said_before_the_network(call):
    with pytest.raises(AIError) as error:
        call(_social((500, {})))
    assert error.value.code == "invalid_request" and error.value.status == 0


def test_the_return_page_reads_how_the_person_came_back():
    assert SocialOutcome.of({"social": "linked"}) is SocialOutcome.LINKED
    assert SocialOutcome.of({"social": "x"}) is None and SocialOutcome.of({}) is None


def test_tiktok_has_the_same_gestures():
    seen = []
    raw = {"provider": "tiktok", "username": "awa", "posts": [
        {"id": "7", "type": "video", "caption": "Before / after", "url": "https://www.tiktok.com/@awa/video/7",
         "published_at": "2026-12-20T10:00:00+0000", "media": [{"type": "image", "url": "https://p16.tiktokcdn.com/7.jpg"}]}]}
    profile = _social((200, raw), seen).account("user-42", SocialProvider.TIKTOK).profile(limit=3)
    assert seen[0].url.path == "/v1/social/links/tiktok/user-42/profile" and profile.provider is SocialProvider.TIKTOK
    assert profile.posts[0].type is MediaType.VIDEO and profile.posts[0].cover_url == "https://p16.tiktokcdn.com/7.jpg"
