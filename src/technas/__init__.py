"""Technas: every Technas product behind one client and one secret.

    from technas import Technas
    t = Technas()                                   # reads TECHNAS_SECRET
    payment = t.pay.payments.create(amount=Money(5000, Currency.XOF), reference="order-42",     # from technas.pay
                                    customer=Customer(email="awa@example.com", name="Awa"),
                                    return_url="https://example.com/thanks")
    user = t.accounts.users.resolve(phone="+22890123456", proof="verified")
    t.whatsapp.flows.put("1234567890", flow)        # the conversation a WhatsApp number plays
    t.functions.deploy("./my_bot")                  # your own code behind the bot, hosted by Technas
    answer = t.llm.chat(model=Model.FAST, messages=[{"role": "user", "content": "Bonjour"}])
    heard = t.speech.transcribe(open("note.ogg", "rb"))  # speech-to-text, text-to-speech, voice-to-voice
    v = t.identity.start(person="wa:22890000000", declared_name="Kossi Agbeko")   # the name on an ID document
    link = t.social.account("user-42").connect(return_url="https://example.com/profile")   # their Instagram
    numbers = t.phone.numbers.list().numbers        # the real phone numbers your bot answers calls on

This is the FULL package: it depends on the thin ones (``technas-pay``, ``technas-accounts``) and
adds this entry point, plus ``t.whatsapp``, ``t.functions``, ``t.llm`` and ``t.speech`` (no thin package yet). A product
module is imported the first time you touch it: using ``t.accounts`` only never loads the payment
code. If you want one product and nothing else,
install its thin package instead.
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING, Any, Optional

from ._version import __version__
from .limits import (AutoTopUp, EnvelopeAlert, Allowed, Autorises, Blocked, Country, CountryMessage, MessageDePays, Interdits, MaxPricePerMessage, Pays, PrixMaxParMessage, Limit, LimitMessage, LimitReached, MessageDeLimite, PerUser, Period,
                     RechargeAuto, Seuil, Threshold, TopUpMethod, BurstGrouping, Regroupement,
                     AlerteDeLimite, DureeMaxDAppel, LimitAlert, LimitScope, MaxCallDuration, MaxPricePerMinute, ParBot,
                     ParPersonne, PerBot, Periode, Portee, PrixMaxParMinute)
from .names import AudioFormat, ErrorCode, FinishReason, ImageProvider, Model, ResponseFormat, Role, Voice

if TYPE_CHECKING:
    from .functions import Functions
    from .identity import Identity
    from .images import Images
    from .llm import Llm
    from .pay import Pay
    from .phone import Phone
    from .social import Social
    from .speech import Speech
    from .whatsapp import WhatsApp

__all__ = ["Technas", "Model", "Voice", "ImageProvider", "ResponseFormat", "Role", "FinishReason", "AudioFormat", "ErrorCode",
           "Limit", "LimitReached", "Period", "PerUser", "Threshold", "Seuil", "AutoTopUp",
           "RechargeAuto", "TopUpMethod", "LimitMessage", "MessageDeLimite", "EnvelopeAlert",
           "Country", "CountryMessage", "MessageDePays", "Pays", "Allowed", "Autorises", "Blocked", "Interdits", "MaxPricePerMessage", "PrixMaxParMessage",
           "BurstGrouping", "Regroupement",
           "PerBot", "ParBot", "ParPersonne", "Periode", "LimitScope", "Portee", "MaxCallDuration", "DureeMaxDAppel",
           "LimitAlert", "AlerteDeLimite", "MaxPricePerMinute", "PrixMaxParMinute", "CallLabel", "labelled", "__version__"]


def __getattr__(name: str) -> Any:
    # ``technas.labelled`` and ``technas.CallLabel`` load the HTTP layer only when read.
    if name in ("CallLabel", "labelled"):
        from . import _ai
        return getattr(_ai, name)
    raise AttributeError(f"module 'technas' has no attribute {name!r}")

_SECRET_ENVS = ("TECHNAS_SECRET", "TECHNAS_PAY_SECRET")


class Technas:
    """One secret, every product. ``t.pay``, ``t.accounts``, ``t.whatsapp``, ``t.functions``, ``t.llm``, ``t.speech``, ``t.images``, ``t.identity``, ``t.social`` and ``t.phone`` are created on first use."""

    def __init__(self, secret: Optional[str] = None, *, base_url: Optional[str] = None, timeout: Optional[float] = None,
                 http_client: Any = None, model: Any = None) -> None:
        """``http_client``: your own ``httpx.Client`` (proxy, tests), shared by every product. ``model``: the ``Model`` of
        every ``t.llm.chat`` and ``t.llm.stream`` that names none (left out: ``Model.FAST``)."""
        self._model = model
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
        self._functions: Any = None
        self._llm: Any = None
        self._speech: Any = None
        self._images: Any = None
        self._identity: Any = None
        self._social: Any = None
        self._phone: Any = None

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
    def functions(self) -> "Functions":
        """The code of your WhatsApp bot, hosted by Technas: ``deploy``, ``invoke``, ``logs``, ``rollback``, ``secrets``."""
        if self._functions is None:
            from .functions import Functions  # imported here: loads neither payments nor accounts

            self._functions = Functions(self._resolved_secret(), **self._options)
        return self._functions

    @property
    def llm(self) -> "Llm":
        """AI answers paid in AI credits: ``models()``, ``balance()``, ``chat()``, ``stream()``."""
        if self._llm is None:
            from .llm import Llm  # imported here: loads neither payments nor accounts

            self._llm = Llm(self._resolved_secret(), model=self._model, **self._options)
        return self._llm

    @property
    def speech(self) -> "Speech":
        """Voice: ``transcribe()``, ``synthesize()``, ``voices()`` and ``realtime()`` (voice to voice)."""
        if self._speech is None:
            from .speech import Speech  # imported here: loads neither payments nor accounts

            self._speech = Speech(self._resolved_secret(), **self._options)
        return self._speech

    @property
    def images(self) -> "Images":
        """Images: ``generate()`` (FLUX on Technas' own graphics card) and ``providers()``."""
        if self._images is None:
            from .images import Images  # imported here: loads neither payments nor accounts

            self._images = Images(self._resolved_secret(), **self._options)
        return self._images

    @property
    def identity(self) -> "Identity":
        """Technas Identity: ``start()`` a verification (the name on an identity document), read its ``status()``."""
        if self._identity is None:
            from .identity import Identity  # imported here: loads neither payments nor accounts

            self._identity = Identity(self._resolved_secret(), **self._options)
        return self._identity

    @property
    def social(self) -> "Social":
        """Social accounts: ``account(name)`` connects a person's Instagram or TikTok and reads their profile and posts."""
        if self._social is None:
            from .social import Social  # imported here: loads neither payments nor accounts

            self._social = Social(self._resolved_secret(), **self._options)
        return self._social

    @property
    def phone(self) -> "Phone":
        """Phone: ``numbers`` (the real phone numbers your bot answers calls on)."""
        if self._phone is None:
            from .phone import Phone  # imported here: loads neither payments nor accounts

            self._phone = Phone(self._resolved_secret(), **self._options)
        return self._phone

    def close(self) -> None:
        for product in (self._pay, self._accounts, self._whatsapp, self._functions, self._llm, self._speech, self._images,
                        self._identity, self._social, self._phone):
            if product is not None:
                product.close()

    def __enter__(self) -> "Technas":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()
