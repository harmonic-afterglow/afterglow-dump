"""Keeping a HID remote awake on Windows: everything around the Windows calls.

The registry value and the device restart were proven by hand against a Harmony 688 on
Windows 10. Here the registry, the device list, the restart and the elevation are
stand-ins, and what is pinned is which device is touched, what is written, what is put
back, and when the user is asked.
"""
import json
from typing import ClassVar

import pytest

from afterglow_dump import access, concord, windows_awake, windows_driver

A_688 = r"USB\VID_0400&PID_C359\5&1487BDB9&0&2"
SAME_REMOTE_OTHER_PORT = r"USB\VID_0400&PID_C359\5&1487BDB9&0&3"
A_900 = r"USB\VID_046D&PID_C11F\5&1487BDB9&0&4"
A_MOUSE = r"USB\VID_046D&PID_C52B\5&1487BDB9&0&5"


class Windows:
    """A PC: the devices plugged in and each one's own registry key."""

    def __init__(self, monkeypatch, plugged, values=None):
        self.plugged = list(plugged)
        self.keys = {instance: {} for instance in plugged}
        for instance, held in (values or {}).items():
            self.keys[instance].update(held)
        self.restarted = []
        monkeypatch.setattr(windows_awake.sys, "platform", "win32")
        monkeypatch.setattr(windows_awake, "_present", self.present)
        monkeypatch.setattr(windows_awake, "_read", self.read)
        monkeypatch.setattr(windows_awake, "_write", self.write)
        monkeypatch.setattr(windows_awake, "_restart", self.restarted.append)

    def present(self, idents):
        return [instance for instance in self.plugged
                if instance.upper().split("\\")[1] in idents]

    def read(self, instance, name):
        return self.keys[instance].get(name)

    def write(self, instance, name, value):
        if value is None:
            self.keys[instance].pop(name, None)
        else:
            self.keys[instance][name] = value


def test_the_remotes_are_the_hid_ones_afterglow_lists():
    ids = windows_awake.HARDWARE_IDS
    assert "VID_0400&PID_C359" in ids, "the 688 it was measured on"
    assert all(ident.startswith("VID_") and "&PID_" in ident for ident in ids)
    assert "VID_046D&PID_C11F" not in ids, "the 900 is not a HID remote"


def test_only_the_usb_device_itself_counts_as_the_remote():
    idents = ("VID_0400&PID_C359",)
    assert windows_awake._is_remote(A_688, idents)
    assert windows_awake._is_remote(A_688.lower(), idents), "Windows varies the case"
    assert windows_awake._is_remote(A_688, ("vid_0400&pid_c359",))
    assert not windows_awake._is_remote(
        r"USB\VID_0400&PID_C359&MI_00\6&22FA0D51&0&0000", idents), "an interface of it"
    assert not windows_awake._is_remote(
        r"HID\VID_0400&PID_C359\6&22FA0D51&0&0000", idents), "the HID device under it"
    assert not windows_awake._is_remote(r"USB\VID_0400&PID_C35A\5&1487BDB9&0&2", idents)
    assert not windows_awake._is_remote(A_900, idents)
    assert not windows_awake._is_remote(r"USB\VID_0400&PID_C359", idents)
    assert not windows_awake._is_remote(A_688, ())


def test_a_restart_that_fails_says_the_setting_waits_for_the_next_replug(monkeypatch):
    pc = Windows(monkeypatch, [A_688], {A_688: {windows_awake.VALUE: 1}})

    def refuse(instance):
        raise windows_awake.AwakeError("Windows could not restart the remote (error 5).")
    monkeypatch.setattr(windows_awake, "_restart", refuse)
    said = windows_awake.apply(windows_awake.KEEP_AWAKE)
    assert pc.keys[A_688][windows_awake.VALUE] == 0, "the write stands"
    assert said == ("The setting is saved, but Windows could not restart the remote. It "
                    "takes effect the next time the remote is unplugged and plugged back in.")


def test_two_remotes_are_both_changed_and_spoken_of_as_two(monkeypatch):
    pc = Windows(monkeypatch, [A_688, SAME_REMOTE_OTHER_PORT])
    said = windows_awake.apply(windows_awake.KEEP_AWAKE)
    assert pc.restarted == [A_688, SAME_REMOTE_OTHER_PORT]
    assert said == "Windows now leaves the remotes awake while they are plugged in."


def test_nothing_is_looked_for_off_windows(monkeypatch):
    monkeypatch.setattr(windows_awake.sys, "platform", "linux")
    monkeypatch.setattr(windows_awake, "_present",
                        lambda idents: pytest.fail("looked at the devices"))
    assert not windows_awake.applicable()
    assert windows_awake.remotes() == []
    assert not windows_awake.needs_step()
    with pytest.raises(windows_awake.AwakeError):
        windows_awake.apply(windows_awake.KEEP_AWAKE)


def test_only_a_remote_windows_may_still_suspend_needs_the_step(monkeypatch):
    pc = Windows(monkeypatch, [A_688, A_900, A_MOUSE])
    assert windows_awake.remotes() == [{"id": A_688, "awake": False}]
    assert windows_awake.needs_step()
    pc.keys[A_688][windows_awake.VALUE] = 1
    assert windows_awake.needs_step()
    pc.keys[A_688][windows_awake.VALUE] = 0
    assert windows_awake.remotes() == [{"id": A_688, "awake": True}]
    assert not windows_awake.needs_step()
    assert not windows_awake.needs_step([])


def test_keeping_awake_writes_one_value_of_the_one_remote(monkeypatch):
    pc = Windows(monkeypatch, [A_688, A_900, A_MOUSE],
                 {A_688: {windows_awake.VALUE: 1, "SelectiveSuspendEnabled": b"\0"}})
    said = windows_awake.apply(windows_awake.KEEP_AWAKE)
    assert pc.keys[A_688] == {windows_awake.VALUE: 0, windows_awake.PREVIOUS: "1",
                              "SelectiveSuspendEnabled": b"\0"}
    assert pc.keys[A_900] == {} and pc.keys[A_MOUSE] == {}, "no other device is touched"
    assert pc.restarted == [A_688], "Windows reads the value when the device starts"
    assert said == "Windows now leaves the remote awake while it is plugged in."


def test_restoring_puts_back_exactly_what_was_there(monkeypatch):
    pc = Windows(monkeypatch, [A_688], {A_688: {windows_awake.VALUE: 1}})
    windows_awake.apply(windows_awake.KEEP_AWAKE)
    said = windows_awake.apply(windows_awake.ALLOW_SLEEP)
    assert pc.keys[A_688] == {windows_awake.VALUE: 1}
    assert pc.restarted == [A_688, A_688]
    assert said == "Windows may put the remote to sleep again."


def test_a_remote_that_had_no_value_has_none_again_after_restoring(monkeypatch):
    pc = Windows(monkeypatch, [A_688])
    windows_awake.apply(windows_awake.KEEP_AWAKE)
    assert pc.keys[A_688] == {windows_awake.VALUE: 0,
                              windows_awake.PREVIOUS: windows_awake.ABSENT}
    windows_awake.apply(windows_awake.ALLOW_SLEEP)
    assert pc.keys[A_688] == {}


def test_asking_twice_does_not_forget_what_the_value_was(monkeypatch):
    pc = Windows(monkeypatch, [A_688], {A_688: {windows_awake.VALUE: 1}})
    windows_awake.apply(windows_awake.KEEP_AWAKE)
    assert windows_awake.apply(windows_awake.KEEP_AWAKE) == "Nothing needed changing."
    assert pc.restarted == [A_688], "a remote already awake is not restarted"
    assert pc.keys[A_688][windows_awake.PREVIOUS] == "1"


def test_a_value_set_by_hand_goes_back_to_windows_default(monkeypatch):
    pc = Windows(monkeypatch, [A_688], {A_688: {windows_awake.VALUE: 0}})
    windows_awake.apply(windows_awake.ALLOW_SLEEP)
    assert pc.keys[A_688] == {windows_awake.VALUE: 1}


def test_restoring_leaves_a_remote_that_was_never_changed_alone(monkeypatch):
    pc = Windows(monkeypatch, [A_688], {A_688: {windows_awake.VALUE: 1}})
    assert windows_awake.apply(windows_awake.ALLOW_SLEEP) == "Nothing needed changing."
    assert pc.restarted == [] and pc.keys[A_688] == {windows_awake.VALUE: 1}


def test_another_usb_port_is_another_device(monkeypatch):
    pc = Windows(monkeypatch, [A_688], {A_688: {windows_awake.VALUE: 1}})
    windows_awake.apply(windows_awake.KEEP_AWAKE)
    pc.plugged = [SAME_REMOTE_OTHER_PORT]
    pc.keys[SAME_REMOTE_OTHER_PORT] = {}
    assert windows_awake.needs_step(), "the remote on its new port is asked about again"
    assert pc.keys[A_688][windows_awake.VALUE] == 0


def test_with_no_such_remote_plugged_in_it_says_so(monkeypatch):
    Windows(monkeypatch, [A_900, A_MOUSE])
    assert (windows_awake.apply(windows_awake.KEEP_AWAKE)
            == "No remote that Windows puts to sleep is plugged in.")


def test_the_elevated_half_takes_both_changes_through_the_drivers_door(tmp_path,
                                                                        monkeypatch):
    result = tmp_path / "result.json"
    monkeypatch.setattr(windows_awake, "apply", lambda action: f"did {action}")
    for action in windows_awake.ACTIONS:
        assert windows_driver.main(["--usb-driver", action, "--result", str(result)]) == 0
        assert json.loads(result.read_text()) == {"ok": True, "message": f"did {action}"}

    def refuse(action):
        raise windows_awake.AwakeError("Windows could not restart the remote (error 5).")
    monkeypatch.setattr(windows_awake, "apply", refuse)
    assert windows_driver.main(["--usb-driver", "keep-awake", "--result", str(result)]) == 1
    assert json.loads(result.read_text())["message"].startswith("Windows could not")


def test_the_driver_switch_still_goes_through_the_same_door(tmp_path, monkeypatch):
    result = tmp_path / "result.json"
    monkeypatch.setattr(windows_driver, "switch", lambda action: f"switched {action}")
    assert windows_driver.main(["--usb-driver", "install", "--result", str(result)]) == 0
    assert json.loads(result.read_text())["message"] == "switched install"
    assert windows_driver.main(["--usb-driver", "format-c", "--result", str(result)]) == 1


# --- the offer ---------------------------------------------------------------------------

class Box:
    """A message box that records what it was asked and answers as told."""
    asked: ClassVar[list] = []
    told: ClassVar[list] = []
    answer = "Not now"
    Icon = type("Icon", (), {"Question": 0})
    ButtonRole = type("ButtonRole", (), {"AcceptRole": 0, "RejectRole": 1})
    StandardButton = type("StandardButton", (), {"Yes": 1})

    def __init__(self, *_):
        self.buttons = []
        Box.asked.append(self)

    def setIcon(self, _): pass
    def setWindowTitle(self, title): self.title = title
    def setText(self, text): self.text = text
    def setInformativeText(self, text): self.informative = text

    def addButton(self, label, _role):
        self.buttons.append(label)
        return label

    def exec(self): pass

    def clickedButton(self):
        return next(button for button in self.buttons if button == Box.answer)

    @staticmethod
    def information(_parent, _title, text): Box.told.append(text)

    @staticmethod
    def warning(_parent, _title, text): Box.told.append(text)


@pytest.fixture
def offer(monkeypatch, qapp):
    Box.asked, Box.told, Box.answer = [], [], "Not now"
    monkeypatch.setattr(access, "QMessageBox", Box)
    monkeypatch.setattr(access.sys, "platform", "win32")
    access.asked_windows = []
    monkeypatch.setattr(windows_driver, "run_elevated",
                        lambda action: access.asked_windows.append(action) or (True, "done"))
    return access


def test_the_offer_is_made_only_for_a_remote_windows_may_suspend(offer, monkeypatch):
    Windows(monkeypatch, [A_900, A_MOUSE])
    assert offer.ready(None)
    assert Box.asked == []
    pc = Windows(monkeypatch, [A_688])
    pc.keys[A_688][windows_awake.VALUE] = 0
    assert offer.ready(None)
    assert Box.asked == [], "already kept awake"


def test_nothing_is_offered_or_asked_off_windows(offer, monkeypatch):
    Windows(monkeypatch, [A_688])
    for platform in ("darwin", "linux"):
        monkeypatch.setattr(access.sys, "platform", platform)
        monkeypatch.setattr(windows_awake.sys, "platform", platform)
        monkeypatch.setattr(access, "_harmony_nodes", list)
        assert offer.ready(None)
    assert Box.asked == [] and offer.asked_windows == []


def test_nothing_is_changed_unless_the_user_says_so(offer, monkeypatch):
    Windows(monkeypatch, [A_688])
    assert offer.ready(None), "the backup goes ahead: the replug ask is the fallback"
    assert len(Box.asked) == 1 and offer.asked_windows == []
    assert offer.ready(None)
    assert len(Box.asked) == 1, "Not now holds while the window is open"


def test_saying_yes_asks_windows_once_and_says_nothing_more_when_it_worked(offer,
                                                                           monkeypatch):
    Windows(monkeypatch, [A_688])
    Box.answer = "Keep it awake"
    assert offer.ready(None)
    assert offer.asked_windows == ["keep-awake"]
    assert Box.told == []


def test_two_remotes_are_asked_about_as_two(offer, monkeypatch):
    Windows(monkeypatch, [A_688, SAME_REMOTE_OTHER_PORT])
    Box.answer = "Keep them awake"
    assert offer.ready(None)
    assert Box.asked[0].title == "Keep the remotes awake?"
    assert "these remotes" in Box.asked[0].text
    assert offer.asked_windows == ["keep-awake"]


def test_the_offer_is_plain_ascii_and_says_what_it_changes_and_that_it_can_be_undone(
        offer, monkeypatch):
    Windows(monkeypatch, [A_688])
    offer.ready(None)
    box = Box.asked[0]
    said = box.title + box.text + box.informative + "".join(box.buttons)
    assert said.isascii()
    assert box.buttons == ["Keep it awake", "Not now"]
    assert "one power setting of this remote on this USB port" in box.informative
    assert "administrator permission" in box.informative
    assert "put back in Settings" in box.informative
    assert "unplug the remote and plug it back in" in box.informative


def test_a_declined_permission_changes_nothing_and_the_backup_goes_on(offer, monkeypatch):
    Windows(monkeypatch, [A_688])
    Box.answer = "Keep it awake"
    monkeypatch.setattr(windows_driver, "run_elevated",
                        lambda action: (False, windows_driver.CANCELLED))
    assert offer.ready(None)
    assert Box.told == [access.NO_PERMISSION]


def test_a_change_windows_refused_is_said_with_its_reason(offer, monkeypatch):
    Windows(monkeypatch, [A_688])
    Box.answer = "Keep it awake"
    monkeypatch.setattr(windows_driver, "run_elevated",
                        lambda action: (False, "Windows could not list the USB devices."))
    assert offer.ready(None)
    assert Box.told == ["Nothing was changed.\n\nWindows could not list the USB devices."]


# --- the ask to replug ---------------------------------------------------------------------

def test_which_waits_ask_the_person_to_do_something():
    assert concord.replug_ask(concord.REPLUG_HINT) is None
    assert concord.replug_ask(concord.REPLUG_ASK) == concord.ASK_UNPLUG
    assert concord.replug_ask(concord.REPLUG_BACK) == concord.ASK_PLUG
    assert concord.replug_ask(
        concord.REPLUG_REMIND_UNPLUG.format(left="2:30")) == concord.ASK_UNPLUG
    assert concord.replug_ask(
        concord.REPLUG_REMIND_PLUG.format(left="0:30")) == concord.ASK_PLUG
    assert concord.replug_ask("Reading the configuration...") is None


def test_the_ask_to_replug_stands_apart_from_the_status_line_and_goes_when_answered(qapp):
    from afterglow_dump import app
    window = app.Window()
    assert window.ask.isHidden()
    window._waiting(concord.REPLUG_HINT)
    assert window.ask.isHidden() and window.status.text() == concord.REPLUG_HINT
    window._waiting(concord.REPLUG_ASK)
    assert not window.ask.isHidden()
    assert window.ask.what.text() == concord.ASK_UNPLUG and window.ask.what.font().bold()
    assert window.ask.why.text() == concord.REPLUG_ASK
    assert concord.REPLUG_ASK not in window.status.text()
    window._waiting(concord.REPLUG_REMIND_PLUG.format(left="1:00"))
    assert window.ask.what.text() == concord.ASK_PLUG
    window._say("Identifying the remote...")           # it is back and answering
    assert window.ask.isHidden()
    window._waiting(concord.REPLUG_ASK)
    window._busy(False)                                # cancelled, failed or done
    assert window.ask.isHidden()
