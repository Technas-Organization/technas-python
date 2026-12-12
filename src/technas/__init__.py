"""Technas: every Technas product behind one client and one secret.

    from technas import Technas
    t = Technas()                                   # reads TECHNAS_SECRET
    payment = t.pay.payments.create(amount=5000, reference="order-42",
                                    customer={"email": "awa@example.com"}, return_url="https://shop.example/thanks")
    user = t.accounts.users.resolve(phone="+22890123456", proof="verified")
    t.whatsapp.flows.put("1234567890", flow)        # the conversation a WhatsApp number plays
    answer = t.llm.chat(model=t.llm.models()[0], messages=[{"role": "user", "content": "Bonjour"}])
    heard = t.speech.transcribe(open("note.ogg", "rb"))  # speech-to-text, text-to-speech, voice-to-voice

This is the FULL package: it depends on the thin ones (``technas-pay``, ``technas-accounts``) and
adds this entry point, plus ``t.whatsapp``, ``t.llm`` and ``t.speech`` (no thin package yet). A product
module is imported the first time you touch it: using ``t.accounts`` only never loads the payment
code. If you want one product and nothing else,
install its thin package instead.
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING, Any, Optional

from ._version import __version__

if TYPE_CHECKING:
    from .llm import Llm, LlmProvider
    from .pay import Pay
    from .speech import Speech, SpeechProvider
    from .whatsapp import WhatsApp

__all__ = ["Technas", "__version__"]

_SECRET_ENVS = ("TECHNAS_SECRET", "TECHNAS_PAY_SECRET")


class Technas:
    """One secret, every product. ``t.pay``, ``t.accounts``, ``t.whatsapp``, ``t.llm`` and ``t.speech`` are created on first use."""

    def __init__(self, secret: Optional[str] = None, *, base_url: Optional[str] = None, timeout: Optional[float] = None,
                 http_client: Any = None, llm: Optional["LlmProvider"] = None,
                 speech: Optional["SpeechProvider"] = None) -> None:
        """``http_client``: your own ``httpx.Client`` (proxy, tests), shared by every product.

        ``llm`` and ``speech``: your own AI provider instead of the Technas gateway (the default, with
        no setting). See ``technas.llm.LlmProvider`` and ``technas.speech.SpeechProvider``.
        """
        self.__secret = secret
        self._options: dict[str, Any] = {}
        if base_url is not None:
            self._options["base_url"] = base_url
        if timeout is not None:
            self._options["timeout"] = timeout
        if http_client is not None:
            self._options["http_client"] = http_client
        self._pay: Any = None
        self._accounts: Any = None
        self._whatsapp: Any = None
        self._llm: Any = None
        self._speech: Any = None
        self._llm_provider = llm
        self._speech_provider = speech

    def __repr__(self) -> str:
        return "Technas()"

    def _resolved_secret(self) -> Optional[str]:
        if self.__secret is not None:
            return self.__secret
        return next((os.environ[name] for name in _SECRET_ENVS if os.environ.get(name)), None)

    @property
    def pay(self) -> "Pay":
        """Payments: mobile money and card."""
        if self._pay is None:
            from .pay import Pay  # imported here: accounts-only code never loads it

            self._pay = Pay(self._resolved_secret(), **self._options)
        return self._pay

    @property
    def accounts(self) -> Any:
        """Your app's users: ``users``, ``roles``, ``tokens``, ``config()``."""
        if self._accounts is None:
            from technas_accounts import TechnasAccounts

            self._accounts = TechnasAccounts(self._resolved_secret(), **self._options)
        return self._accounts

    @property
    def whatsapp(self) -> "WhatsApp":
        """WhatsApp: ``lines`` (your numbers) and ``flows`` (the conversation each one plays)."""
        if self._whatsapp is None:
            from .whatsapp import WhatsApp  # imported here: loads neither payments nor accounts

            self._whatsapp = WhatsApp(self._resolved_secret(), **self._options)
        return self._whatsapp

    @property
    def llm(self) -> "Llm":
        """AI answers paid in AI credits: ``models()``, ``balance()``, ``chat()``, ``stream()``."""
        if self._llm is None:
            from .llm import Llm  # imported here: loads neither payments nor accounts

            self._llm = Llm(self._resolved_secret(), provider=self._llm_provider, **self._options)
        return self._llm

    @property
    def speech(self) -> "Speech":
        """Voice: ``transcribe()``, ``synthesize()``, ``voices()`` and ``realtime()`` (voice to voice)."""
        if self._speech is None:
            from .speech import Speech  # imported here: loads neither payments nor accounts

            self._speech = Speech(self._resolved_secret(), provider=self._speech_provider, **self._options)
        return self._speech

    def close(self) -> None:
        for product in (self._pay, self._accounts, self._whatsapp, self._llm, self._speech):
            if product is not None:
                product.close()

    def __enter__(self) -> "Technas":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()
