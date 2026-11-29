"""Connecting the way Afterglow does: a remote that does not answer is asked to be
plugged in again, and is asked the moment it is back."""
import pytest

from afterglow_dump import concord


class FakeLib:
    """libconcord, as far as connecting goes. `answers` is what each get_identity
    returns; `present` is what each lc_remote_present returns, in turn."""

    def __init__(self, answers, present=()):
        self.answers, self.present = list(answers), list(present)
        self.calls = []

    def init_concord(self):
        self.calls.append("init")
        return 0

    def deinit_concord(self):
        self.calls.append("deinit")
        return 0

    def get_identity(self, _callback, _arg):
        self.calls.append("identify")
        return self.answers.pop(0)

    def lc_remote_present(self):
        return self.present.pop(0) if self.present else 1

    def lc_strerror(self, err):
        return f"error {err}".encode()


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(concord.time, "sleep", lambda _s: None)
    monkeypatch.setattr(concord, "REPLUG_HINT_AFTER_S", 60)
    concord._cancelled.clear()


def test_a_remote_that_does_not_answer_is_asked_again_once_plugged_back_in():
    # present at first; then unplugged (0, 0), then back (1)
    lib = FakeLib(answers=[1, 0], present=[1, 1, 0, 0, 1])
    told = []
    session = concord._Session(lib, None, told.append)
    session.connect()
    assert session.identify() == 0
    assert told[0] == concord.REPLUG_ASK
    assert lib.calls == ["init", "identify", "deinit", "init", "identify"]


def test_a_remote_pulled_out_while_waiting_is_only_waited_for_to_come_back():
    lib = FakeLib(answers=[concord.LC_ERROR_CONNECT, 0], present=[1, 0, 1])
    told = []
    session = concord._Session(lib, None, told.append)
    session.connect()
    assert session.identify() == 0
    assert told[0] == concord.REPLUG_BACK


def test_waiting_can_be_cancelled():
    lib = FakeLib(answers=[1], present=[1] + [1] * 50)
    session = concord._Session(lib, None, lambda _text: concord._cancelled.set())
    session.connect()
    with pytest.raises(concord.Cancelled):
        session.identify()


def test_without_someone_to_tell_nothing_waits():
    lib = FakeLib(answers=[1], present=[1])
    session = concord._Session(lib, None, None)
    session.connect()
    assert session.identify() == 1
    assert lib.calls == ["init", "identify"]


def test_a_damaged_configuration_is_said_plainly(monkeypatch, tmp_path):
    lib = FakeLib(answers=[concord.LC_ERROR_INVALID_CONFIG])
    for name, value in (("get_mfg", b"Logitech"), ("get_model", b"Harmony 650"),
                        ("get_skin", 72), ("get_arch", 14), ("get_fw_ver_maj", 1),
                        ("get_fw_ver_min", 2)):
        setattr(lib, name, lambda value=value: value)
    monkeypatch.setattr(concord, "_library", lambda: lib)
    with pytest.raises(concord.RemoteError, match="missing or damaged"):
        concord._dump(tmp_path / "x.ezhex", None)


def test_a_remote_libconcord_cannot_name_is_named_by_its_skin():
    assert concord.model_name(58) == "Harmony 620"
    assert concord.model_name(250) is None
