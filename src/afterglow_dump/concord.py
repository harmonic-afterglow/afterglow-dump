"""The few libconcord calls a dump needs: find the remote, say what it is, read it.

Every call runs on one long-lived thread. hidapi ties its macOS device manager to the
thread that first initialised it and libconcord never releases it, so calls from
short-lived threads crash on Apple Silicon.
"""
from __future__ import annotations

import contextlib
import ctypes
import ctypes.util
import os
import queue
import re
import shutil
import sys
import tempfile
import threading
import time
from concurrent.futures import Future
from pathlib import Path

LIBRARY_NAMES = (
    "libconcord.so.6", "libconcord.so",
    "libconcord.6.dylib", "libconcord.dylib",
    "libconcord-6.dll", "libconcord.dll",
)
LC_CALLBACK = ctypes.CFUNCTYPE(
    None, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32,
    ctypes.c_uint32, ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32))
STAGES = {7: "Identifying the remote", 14: "Reading the configuration"}

LC_ERROR_CONNECT = 11
LC_ERROR_UNSUPP = 15
LC_ERROR_INVALID_CONFIG = 16
LC_ERROR_CANCELLED = 19             # lc_cancel() stopped get_identity while it waited

# Some remotes - a Monster AV-100 (an 880) so far - take requests only in the moment
# after they are plugged in, and ignore everything after. So when a remote does not
# answer, the person is asked to plug it in again, and it is asked the moment it is back:
# the same as Afterglow does (its concord.py).
REPLUG_HINT_AFTER_S = 5
REPLUG_WAIT_S = 180
REPLUG_REMIND_EVERY_S = 30
REPLUG_HINT = "The remote has not answered yet. Still trying..."
REPLUG_ASK = ("The remote did not answer. Some remotes only listen for a moment after "
              "they are plugged in: unplug it and plug it back in, and Afterglow Dump will "
              "connect as soon as it appears.")
REPLUG_BACK = ("The remote was unplugged. Plug it back in, and Afterglow Dump will connect "
               "as soon as it appears.")
REPLUG_REMIND_UNPLUG = "Still waiting: unplug the remote and plug it back in ({left} left)."
REPLUG_REMIND_PLUG = "Still waiting: plug the remote back in ({left} left)."
ASK_UNPLUG = "Unplug the remote and plug it back in"
ASK_PLUG = "Plug the remote back in"


def replug_ask(text: str) -> str | None:
    """What a wait asks the person to do, in a few words, for a window to set apart
    from its ordinary status lines; None for a wait that asks nothing of them."""
    if text == REPLUG_ASK or text.startswith(REPLUG_REMIND_UNPLUG.split("(")[0]):
        return ASK_UNPLUG
    if text == REPLUG_BACK or text.startswith(REPLUG_REMIND_PLUG.split("(")[0]):
        return ASK_PLUG
    return None


NOT_CONNECTED = ("If the remote is plugged in, it has most likely not finished connecting "
                 "yet. Wait a few seconds and try again; if it still will not connect after "
                 "20 seconds, unplug it and plug it back in.")
DAMAGED = ("The remote has no configuration that can be read: it is missing or damaged, "
           "so there is nothing to back up. Nothing on it was changed.")
UNREADABLE = ("This remote does not let its configuration be read back over USB, so it "
              "cannot be backed up this way. Nothing on it was changed.")


class NotAvailable(RuntimeError):
    pass


class RemoteError(RuntimeError):
    pass


class Cancelled(RemoteError):
    pass


def _candidates():
    bundled = getattr(sys, "_MEIPASS", None)
    if bundled:
        for pattern in ("libconcord*.so*", "libconcord*.dylib", "*concord*.dll"):
            yield from sorted(Path(bundled).glob(pattern))
    yield from LIBRARY_NAMES
    found = ctypes.util.find_library("concord")
    if found:
        yield found


def _load():
    for candidate in _candidates():
        try:
            return ctypes.CDLL(str(candidate))
        except OSError:
            continue
    raise NotAvailable("libconcord was not found. Use the download from the releases "
                       "page, which includes it.")


class _LibraryThread:
    """Calls into the library, each made on the one thread libconcord runs on.

    A daemon, so it outlives interpreter shutdown: libconcord releases hidapi from a C
    atexit handler, which must still find the thread hidapi was scheduled on.
    """

    NAME = "libconcord"
    _queue = None
    _lock = threading.Lock()

    @classmethod
    def _serve(cls, jobs):
        while True:
            future, function, args = jobs.get()
            try:
                future.set_result(function(*args))
            except BaseException as exc:                           # noqa: BLE001
                future.set_exception(exc)

    @classmethod
    def call(cls, function, *args):
        if threading.current_thread().name == cls.NAME:
            return function(*args)
        with cls._lock:
            if cls._queue is None:
                cls._queue = queue.SimpleQueue()
                threading.Thread(target=cls._serve, args=(cls._queue,), name=cls.NAME,
                                 daemon=True).start()
        future = Future()
        cls._queue.put((future, function, args))
        return future.result()


_lib = None


def _library():
    global _lib
    if _lib is None:
        lib = _load()
        for name, restype, argtypes in (
            ("init_concord", ctypes.c_int, []),
            ("deinit_concord", ctypes.c_int, []),
            ("lc_strerror", ctypes.c_char_p, [ctypes.c_int]),
            ("get_mfg", ctypes.c_char_p, []),
            ("get_model", ctypes.c_char_p, []),
            ("get_skin", ctypes.c_int, []),
            ("get_arch", ctypes.c_int, []),
            ("get_fw_ver_maj", ctypes.c_int, []),
            ("get_fw_ver_min", ctypes.c_int, []),
            ("is_config_dump_supported", ctypes.c_int, []),
            ("get_identity", ctypes.c_int, [LC_CALLBACK, ctypes.c_void_p]),
            ("read_config_from_remote", ctypes.c_int,
             [ctypes.POINTER(ctypes.POINTER(ctypes.c_uint8)),
              ctypes.POINTER(ctypes.c_uint32), LC_CALLBACK, ctypes.c_void_p]),
            ("delete_blob", None, [ctypes.POINTER(ctypes.c_uint8)]),
            ("write_config_to_file", ctypes.c_int,
             [ctypes.POINTER(ctypes.c_uint8), ctypes.c_uint32, ctypes.c_char_p,
              ctypes.c_int]),
        ):
            function = getattr(lib, name)
            function.restype, function.argtypes = restype, argtypes
        # newer builds only: waiting for a remote to be plugged in again, and stopping
        for name, restype, argtypes in (("lc_remote_present", ctypes.c_int, []),
                                        ("lc_cancel", None, [ctypes.c_int])):
            function = getattr(lib, name, None)
            if function is not None:
                function.restype, function.argtypes = restype, argtypes
        _lib = lib
    return _lib


_cancelled = threading.Event()


def cancel():
    """Stop waiting for a remote that has not answered. Safe from any thread: it calls
    the library directly, not through its thread, where it would wait behind the call it
    is meant to stop."""
    _cancelled.set()
    lib = _lib
    if lib is not None and hasattr(lib, "lc_cancel"):
        lib.lc_cancel(1)


def available() -> bool:
    try:
        _library()
        return True
    except NotAvailable:
        return False


def _callback(on_progress):
    def relay(stage, _count, current, total, _kind, _arg, _stages):
        if on_progress:
            with contextlib.suppress(Exception):   # a failing window must not stop a read
                on_progress(STAGES.get(stage, "Working"), current, total)
    return LC_CALLBACK(relay)


def _native(path) -> bytes:
    """A path as libconcord's C `fopen` reads it: the ANSI code page on Windows."""
    if os.name == "nt":
        return str(path).encode("mbcs", "strict")
    return os.fsencode(str(path))


@contextlib.contextmanager
def _staged():
    """A file path libconcord can open; the user's own path may not be one."""
    parents = [tempfile.gettempdir()] + [os.environ[name] for name in ("PUBLIC", "ProgramData")
                                         if os.environ.get(name)]
    for parent in parents:
        try:
            _native(parent)
            folder = Path(tempfile.mkdtemp(prefix="afterglow-dump-", dir=parent))
        except (UnicodeEncodeError, OSError):
            continue
        try:
            yield folder / "remote.ezhex"
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        return
    raise RemoteError("No temporary folder libconcord can open; set TMP to a plain "
                      "folder such as C:\\Temp.")


def flowing(text: str) -> str:
    """Text as a window can wrap it. libconcord breaks its longer messages into lines
    for a terminal; in an alert those breaks landed in the middle of sentences, at a
    width that is not the box's. The lines of a paragraph are joined; a blank line
    still parts two paragraphs, and so does a line that opens with a label of its own
    ("NOTE: ..."), which is a new thought with no full stop before it."""
    text = re.sub(r"\n(?=[A-Z]{3,}: )", "\n\n", text.replace("\r\n", "\n").strip())
    paragraphs = re.split(r"\n[ \t]*\n", text)
    return "\n\n".join(" ".join(paragraph.split()) for paragraph in paragraphs)


def _said(lib, err) -> str:
    """What libconcord says about an error, or its number when it says nothing."""
    message = lib.lc_strerror(err)
    return flowing(message.decode(errors="replace")) if message else f"error {err}"


def _check(lib, err, what):
    if err:
        raise RemoteError(f"{what}: {_said(lib, err)}")


class _Session:
    """One connection: init_concord, get_identity and, if the remote does not answer,
    waiting for it to be plugged in again."""

    def __init__(self, lib, callback, on_wait):
        self.lib, self.callback, self.on_wait = lib, callback, on_wait
        self.open = False
        self._next_reminder = 0.0

    def connect(self):
        err = self.lib.init_concord()
        if err:
            raise RemoteError(f"Could not find the remote: {_said(self.lib, err)}"
                              f"\n\n{NOT_CONNECTED}")
        self.open = True

    def close(self):
        if self.open:
            self.lib.deinit_concord()
            self.open = False

    def identify(self) -> int:
        lib = self.lib
        # Only for a remote on HID: the USB network remotes (900, 1000, 1100) are slow to
        # answer for reasons of their own, and lc_remote_present does not see them.
        waiting = (self.on_wait is not None and hasattr(lib, "lc_remote_present")
                   and bool(lib.lc_remote_present()))
        hint = threading.Timer(REPLUG_HINT_AFTER_S, self.on_wait, (REPLUG_HINT,))
        if waiting:
            hint.daemon = True
            hint.start()
        try:
            err = lib.get_identity(self.callback, None)
        finally:
            hint.cancel()
        if err not in (0, LC_ERROR_INVALID_CONFIG, LC_ERROR_CANCELLED) and waiting \
                and not _cancelled.is_set():
            err = self._after_replug(err)
        if err == LC_ERROR_CANCELLED or (err and _cancelled.is_set()):
            raise Cancelled("Cancelled.")
        return err

    def _pause(self, deadline, reminder):
        if _cancelled.is_set():
            raise Cancelled("Cancelled.")
        now = time.monotonic()
        if now > deadline:
            raise RemoteError(f"The remote was not plugged back in within "
                              f"{REPLUG_WAIT_S // 60} minutes.")
        if now >= self._next_reminder:
            self._next_reminder = now + REPLUG_REMIND_EVERY_S
            left = round(deadline - now)
            self.on_wait(reminder.format(left=f"{left // 60}:{left % 60:02d}"))
        time.sleep(0.2)

    def _after_replug(self, err) -> int:
        """Wait for the person to plug the remote in again, and ask it the moment it is
        back: the moment after a remote appears is when it listens."""
        lib = self.lib
        unplugged = err == LC_ERROR_CONNECT      # pulled out while libconcord waited
        self.on_wait(REPLUG_BACK if unplugged else REPLUG_ASK)
        self.close()
        deadline = time.monotonic() + REPLUG_WAIT_S
        self._next_reminder = time.monotonic() + REPLUG_REMIND_EVERY_S
        if not unplugged:
            while lib.lc_remote_present():
                self._pause(deadline, REPLUG_REMIND_UNPLUG)
        while not lib.lc_remote_present():
            self._pause(deadline, REPLUG_REMIND_PLUG)
        err = lib.init_concord()
        if err:
            return err
        self.open = True
        return lib.get_identity(self.callback, None)


def _dump(path: Path, on_progress, on_wait=None) -> dict:
    lib = _library()
    _cancelled.clear()
    if hasattr(lib, "lc_cancel"):
        lib.lc_cancel(0)
    callback = _callback(on_progress)
    session = _Session(lib, callback, on_wait)
    session.connect()
    try:
        err = session.identify()
        if err != LC_ERROR_INVALID_CONFIG:
            _check(lib, err, "Could not identify the remote")

        def text(value):
            return value.decode(errors="replace") if value else ""
        identity = {
            "mfg": text(lib.get_mfg()), "model": text(lib.get_model()),
            "skin": lib.get_skin(), "arch": lib.get_arch(),
            "firmware": f"{lib.get_fw_ver_maj()}.{lib.get_fw_ver_min()}",
        }
        if not identity["model"] or identity["model"] == "Unknown":
            identity["model"] = model_name(identity["skin"]) or "Harmony remote"
        if path is None:
            return identity
        if err == LC_ERROR_INVALID_CONFIG:
            raise RemoteError(DAMAGED)
        if lib.is_config_dump_supported() != 0:
            raise RemoteError(UNREADABLE)
        blob = ctypes.POINTER(ctypes.c_uint8)()
        size = ctypes.c_uint32()
        err = lib.read_config_from_remote(ctypes.byref(blob), ctypes.byref(size),
                                          callback, None)
        if err == LC_ERROR_UNSUPP:
            raise RemoteError(UNREADABLE)
        _check(lib, err, "Could not read the configuration")
        try:
            with _staged() as staged:
                # write_config_to_file adds the header the file needs to be read back.
                _check(lib, lib.write_config_to_file(blob, size.value, _native(staged), 0),
                       "Could not save the configuration")
                shutil.move(str(staged), str(path))
        finally:
            lib.delete_blob(blob)
        identity["bytes"] = size.value
        return identity
    finally:
        session.close()


# The names Logitech gave the skins libconcord has no name for, as Afterglow's
# library/remotes/models.json lists them: what the window says it backed up.
SKIN_NAMES = {
    9: "Harmony 659", 44: "Harmony 720", 46: "Harmony 522", 58: "Harmony 620",
    60: "Harmony 900", 61: "Harmony 900", 62: "Harmony 1100", 63: "Harmony 1100",
    64: "Harmony 1100",
}


def model_name(skin) -> str | None:
    return SKIN_NAMES.get(skin)


def identify(on_progress=None, on_wait=None) -> dict:
    """What remote is plugged in: `{"mfg", "model", "skin", "arch", "firmware"}`."""
    return _LibraryThread.call(_dump, None, on_progress, on_wait)


def dump(path, on_progress=None, on_wait=None) -> dict:
    """Read the remote's configuration into `path`; returns its identity and size.
    ``on_wait(text)`` is told what to say while waiting for the remote; without it
    nothing waits for a remote to be plugged in again."""
    return _LibraryThread.call(_dump, Path(path), on_progress, on_wait)
