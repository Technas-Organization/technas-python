"""``python -m technas``: the same as the ``technas`` command."""

import sys

from .cli import main

sys.exit(main())
