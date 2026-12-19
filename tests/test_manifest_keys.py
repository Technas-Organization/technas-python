"""Every key the Bot writes in its manifest is a key `technas check` and `technas deploy` accept (0.37.2).

0.33.0 to 0.37.0 added `pays`, `mot_anti_abus`, `regroupement` and `parrainage` to the manifest of `Bot` without
adding them to the keys the local check knows: a bot using them could not be deployed."""

import re
from pathlib import Path

from technas import functions

SRC = Path(functions.__file__).parent


def test_each_key_written_by_the_bot_is_known_to_the_check():
    written = set(re.findall(r'manifest\["([a-z_]+)"\] =', (SRC / "bot.py").read_text(encoding="utf-8")))
    assert written, "the Bot writes its manifest with manifest[\"…\"] = …"
    assert written - set(functions._KNOWN_KEYS) == set()
