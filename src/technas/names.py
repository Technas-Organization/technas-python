"""The names Technas gives to its models and voices. Every call goes through Technas: you never need a provider's key.

    from technas import Model, Voice
    t.llm.chat(model=Model.BALANCED, messages=[...])
    t.speech.synthesize("Bonjour", voice=Voice.NINA)

Two kinds of names for a model. ``FAST``, ``BALANCED`` and ``EXPERT`` say what you need: Technas picks the model and
may change it, your code does not move. ``CLAUDE_SONNET_4_6`` names ONE model: it answers, or you get the error
``model_unavailable``; Technas never puts another one in its place.

The price in AI credits belongs to the name (``t.llm.catalog()`` gives it). Leave ``model`` or ``voice``
out and Technas uses its default (``Model.FAST``, ``Voice.ALBA``). The plain string works too:
``model="technas-fast"``.
"""

from __future__ import annotations

from enum import Enum

__all__ = ["Model", "Voice", "ImageProvider", "ResponseFormat", "Role", "FinishReason", "AudioFormat", "ErrorCode"]


class _Name(str, Enum):
    def __str__(self) -> str:  # the same text on every Python version
        return str(self.value)


class Model(_Name):
    """A text model of ``t.llm``."""

    #: Short answers, classification, extraction: the quickest and the cheapest. The default.
    FAST = "technas-fast"
    #: Writing, summaries, conversations that need judgement.
    BALANCED = "technas-balanced"
    #: Hard reasoning and long, careful work. The most credits.
    EXPERT = "technas-expert"

    #: One exact model, served by Technas: this one answers, or ``AIError`` ``model_unavailable``.
    CLAUDE_HAIKU_4_5 = "technas/claude-haiku-4-5"
    CLAUDE_SONNET_4_6 = "technas/claude-sonnet-4-6"
    CLAUDE_OPUS_4_7 = "technas/claude-opus-4-7"
    #: These two think before they answer: their thinking is counted in the tokens of the answer.
    CLAUDE_HAIKU_5_5 = "technas/claude-haiku-5-5"
    CLAUDE_SONNET_5_6 = "technas/claude-sonnet-5-6"


class Voice(_Name):
    """A voice of ``t.speech`` (``synthesize`` and voice to voice)."""

    ALBA = "alba"  # the default
    ELIOTT = "eliott"
    FLORE = "flore"
    NINA = "nina"
    OSCAR = "oscar"
    SOPHIE = "sophie"
    #: The voice of the calls: record a call menu (``Menu(audio=…)``) that sounds like the rest of the call.
    MARIN = "marin"
    CEDAR = "cedar"
    CALL = "marin"


class ImageProvider(str, Enum):
    """The image providers of ``t.images``. Only FLUX today (on Technas' own graphics card, open by default);
    the others will be added here, off by default until your environment opens them in the Technas Console."""

    FLUX = "flux"

    def __str__(self) -> str:  # the same text on every Python version
        return str(self.value)


class ResponseFormat(_Name):
    """The form of an answer of ``t.llm.chat`` (``response_format``)."""

    #: Plain text. The default.
    TEXT = "text"
    #: One JSON object, alone, ready for your JSON parser. Say in the message which fields you want.
    JSON = "json_object"


class Role(_Name):
    """Who says a message given to ``t.llm``."""

    #: Your instructions to the model.
    SYSTEM = "system"
    #: The person.
    USER = "user"
    #: An earlier answer of the model.
    ASSISTANT = "assistant"


class FinishReason(_Name):
    """Why an answer of ``t.llm`` stopped (``finish_reason``). A model may give another text: compare, never
    assume."""

    #: The answer is complete.
    STOP = "stop"
    #: Cut at ``max_tokens``: ask for more, or for a shorter answer.
    LENGTH = "length"
    #: The model refused to go on.
    CONTENT_FILTER = "content_filter"


class AudioFormat(_Name):
    """The file ``t.speech.synthesize`` gives (``format``)."""

    #: The default.
    MP3 = "mp3"
    WAV = "wav"
    #: The format of a WhatsApp voice note.
    OPUS = "opus"
    #: Raw sound, without a header.
    PCM = "pcm"


class ErrorCode(_Name):
    """What went wrong (``error.code``), the same in every product. The server may send a newer code: it stays a
    text, handle it like any other error."""

    #: No AI credits left: nothing was called nor charged. Never retry in a loop.
    INSUFFICIENT_CREDITS = "insufficient_credits"
    NO_CREDITS = "no_credits"
    #: This model does not exist: use a ``Model`` constant.
    UNKNOWN_MODEL = "unknown_model"
    #: The exact model you named does not answer. Nothing is charged, no other one answers for it.
    MODEL_UNAVAILABLE = "model_unavailable"
    #: This voice does not exist: use a ``Voice`` constant.
    UNKNOWN_VOICE = "unknown_voice"
    #: Your key is not attached to an app that may use the AI.
    AI_NOT_AVAILABLE = "ai_not_available"
    #: The key is missing or refused.
    MISSING_API_KEY = "missing_api_key"
    INVALID_API_KEY = "invalid_api_key"
    INVALID_SECRET = "invalid_secret"
    UNAUTHORIZED = "unauthorized"
    #: A field is wrong: read ``error.errors``. Checked before any call when the status is 0.
    INVALID_REQUEST = "invalid_request"
    #: Too many calls: slow down, then try again.
    RATE_LIMITED = "rate_limited"
    #: A limit of your account is reached.
    LIMIT_REACHED = "limit_reached"
    QUOTA_EXCEEDED = "quota_exceeded"
    #: A passing failure: make the same call again, a little later.
    UNAVAILABLE = "unavailable"
    TIMEOUT = "timeout"
    SALE_NOT_FOUND = "sale_not_found"
    STAR_SALE_NOT_FOUND = "star_sale_not_found"
    NOT_FOUND = "not_found"
    NOT_AVAILABLE = "not_available"
    FORBIDDEN = "forbidden"
    CONFLICT = "conflict"
    #: The code or its manifest is refused: read ``error.defects``.
    INVALID_FUNCTION = "invalid_function"
    #: WhatsApp flows (``t.whatsapp``).
    INVALID_FLOW = "invalid_flow"
    INVALID_CONNECTOR = "invalid_connector"
    LINE_TAKEN = "line_taken"
    REQUEST_REFUSED = "request_refused"
    #: Too big, or of a kind Technas does not take.
    TOO_LARGE = "too_large"
    FILE_TOO_LARGE = "file_too_large"
    DOCUMENT_TOO_LARGE = "document_too_large"
    REQUEST_TOO_LARGE = "request_too_large"
    AUDIO_TOO_LARGE = "audio_too_large"
    UNSUPPORTED_TYPE = "unsupported_type"
    #: A file sent by a person cannot be read any more, or not now.
    MEDIA_EXPIRED = "media_expired"
    MEDIA_UNAVAILABLE = "media_unavailable"
    #: Technas Identity.
    IDENTITY_NOT_AVAILABLE = "identity_not_available"
    IDENTITY_DISABLED = "identity_disabled"
    IDENTITY_UNAVAILABLE = "identity_unavailable"
    LIVE_NOT_OPEN = "live_not_open"
    SERVICE_DISABLED = "service_disabled"
