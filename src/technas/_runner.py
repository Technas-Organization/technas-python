"""Started by the ``technas`` command, in its own process, on the developer's machine: loads the entry
file of a bot, then prints its manifest or plays one event. Not part of the public API.

The request comes as JSON on standard input (secrets never travel as arguments). Whatever the code
prints is kept apart: the answer is ONE marked line on standard output.
"""

import importlib.util
import io
import json
import os
import sys
import time
import traceback

MARK = "@@technas-runner@@"


class _Refused(Exception):
    pass


class _Context:
    def __init__(self, request):
        self.function = request.get("function") or "local"
        self.version = "local"
        self.secrets = dict(request.get("secrets") or {})
        self.deadline = time.time() + float(request.get("timeout") or 3)

    def log(self, *parts):
        print(*parts, flush=True)

    def __repr__(self):  # never the secrets
        return f"Context(function={self.function!r}, version={self.version!r}, secrets=<{len(self.secrets)} hidden>)"


def _is_bot(value):
    return getattr(type(value), "__technas_bot__", False) is True and callable(getattr(value, "manifest", None))


def _load(request):
    directory, entry = request["directory"], request["entry"]
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path[:] = [p for p in sys.path if os.path.abspath(p or ".") != here]
    sys.path.insert(0, directory)
    if request.get("sdk"):
        sys.path.append(request["sdk"])      # last: the folder and the environment come first
    spec = importlib.util.spec_from_file_location("bot", os.path.join(directory, entry))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    handle = getattr(module, "handle", None)
    bot = getattr(handle, "__self__", None)
    if not _is_bot(bot):
        bot = next((value for value in vars(module).values() if _is_bot(value)), None)
    if not callable(handle):
        if bot is not None and getattr(type(bot), "__technas_web__", False) is True:
            raise _Refused(f"{entry} creates an App but does not hand it to Technas: end the file with "
                           "`handle = app.handle`.")
        if bot is not None:
            raise _Refused(f"{entry} creates a Bot but does not hand it to Technas: end the file with "
                           "`handle = bot.handle`.")
        raise _Refused(f"{entry} defines neither a Bot nor handle(event, ctx): start from `technas init`.")
    return handle, bot


def _database(request):
    """``ctx.db`` on this machine, or ``None`` when the bot runs with an older ``technas`` of its own."""
    if not request.get("db"):
        return None
    try:
        from technas._local_db import LocalDatabase
    except ImportError:
        return None
    return LocalDatabase(request["db"], str(request["event"].get("from") or request["event"].get("schedule") or ""))


def _serve(request):
    handle, bot = _load(request)
    if request["mode"] == "manifest":
        return {"ok": True, "manifest": bot.manifest() if bot is not None else None,
                "sdk": bool(getattr(bot, "sdk", False))}
    if request["mode"] == "menus":           # what `technas menus record` records: [language, words]
        tree = getattr(bot, "_tree", None)
        return {"ok": True, "sentences": None if tree is None else [list(one) for one in tree.sentences()]}
    context, database = _Context(request), _database(request)
    if database is not None:
        context.documents = database.view
    start = time.monotonic()
    try:
        response = handle(request["event"], context)
    finally:
        if database is not None:
            database.keep()
    ms = int((time.monotonic() - start) * 1000)
    response = {} if response is None else response
    try:
        json.dumps(response)
    except (TypeError, ValueError) as error:
        raise _Refused(f"handle returned something that is not JSON: {error}") from None
    return {"ok": True, "response": response, "ms": ms}


def _where(directory):
    """The last line of the developer's own code in the traceback: ``bot.py, line 12``."""
    frames = traceback.extract_tb(sys.exc_info()[2])
    own = [f for f in frames if os.path.abspath(f.filename).startswith(os.path.abspath(directory) + os.sep)]
    return f"{os.path.basename(own[-1].filename)}, line {own[-1].lineno}" if own else ""


def main():
    request = json.loads(sys.stdin.read())
    real, captured = sys.stdout, io.StringIO()
    sys.stdout = captured
    try:
        answer = _serve(request)
    except BaseException as error:  # SystemExit and KeyboardInterrupt included: the command must get an answer
        answer = {"ok": False, "error": {"type": type(error).__name__, "message": str(error),
                                         "where": _where(request.get("directory", "")),
                                         "trace": "" if isinstance(error, _Refused) else traceback.format_exc()}}
    finally:
        sys.stdout = real
    answer["logs"] = captured.getvalue()
    real.write(MARK + json.dumps(answer) + "\n")
    real.flush()


if __name__ == "__main__":
    main()
