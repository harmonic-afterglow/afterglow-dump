"""Keeping a HID remote awake on Windows, and letting it sleep again.

Windows suspends an idle USB device a few seconds after its last handle is closed. The
older HID remotes do not come back from that: the device wakes, its firmware takes no
more commands, and only unplugging it helps. Afterglow Dump opens the remote only while
it backs it up, so a remote plugged in for more than a few seconds before "Back up" is
pressed has already stopped answering. Windows asks one value before it suspends a
device, `EnhancedPowerManagementEnabled` in the device's own `Device Parameters` key;
with 0 there the remote is left awake. Measured on a Harmony 688 on Windows 10: with the
value at 0 it answered after a minute untouched, with 1 never after five seconds.

Only that one value of that one device is written - nothing of the hub, the device class
or the power plan - and what it was before is kept beside it, so `allow-sleep` puts back
exactly that. Windows keeps a key per USB port, so a remote on another port is another
device. Writing the key needs an administrator: `windows_driver.run_elevated` runs
`apply` elevated. Nothing here does anything off Windows.

The same as Afterglow's `windows_awake`, value names included: what one of the two
programs changed, the other sees and can put back (Afterglow has it under Settings >
Remote connection; here it is `afterglow-dump --usb-driver allow-sleep`).
"""
from __future__ import annotations

import sys
import time

KEEP_AWAKE, ALLOW_SLEEP = "keep-awake", "allow-sleep"
ACTIONS = (KEEP_AWAKE, ALLOW_SLEEP)

VALUE = "EnhancedPowerManagementEnabled"
# What the value was before Afterglow or Afterglow Dump changed it, kept in the same key: a number, or
# ABSENT when the device had none (Windows then behaves as if it were 1).
PREVIOUS = "AfterglowPreviousEnhancedPowerManagement"
ABSENT = "absent"
_ENUM = "SYSTEM\\CurrentControlSet\\Enum\\"
_KEY = "Device Parameters"


class AwakeError(RuntimeError):
    pass


def applicable() -> bool:
    return sys.platform == "win32"


# --- which remotes -------------------------------------------------------------------

# The USB ids of the HID remotes Windows must not suspend, as Afterglow's own list has
# them: only where it was seen. A 688 measured on Windows 10, and an 895 and an AV-100
# that took no command until they were plugged in again. Other remotes use the same USB
# ids, so they are offered it too.
#
# The list of record is Afterglow's: `windows_keep_awake` in its
# src/afterglow/library/remotes/models.json (and `usb.windows_keep_awake` in a remote's
# profile.json). This is a copy by hand - add an id there first, then here.
HARDWARE_IDS = ("VID_0400&PID_C359", "VID_046D&PID_C110", "VID_046D&PID_C112")


def _is_remote(instance: str, idents) -> bool:
    """Whether an instance id is the USB device itself of one of `idents` -
    `USB\\VID_0400&PID_C359\\<port>` - and not an interface of it (`...&MI_00\\...`) or
    the HID device under it (`HID\\VID_...`), whose keys are not the one Windows asks."""
    parts = str(instance).upper().split("\\")
    return (len(parts) == 3 and parts[0] == "USB" and bool(parts[2])
            and parts[1] in {ident.upper() for ident in idents})


# --- Windows -------------------------------------------------------------------------

def _present(idents) -> list[str]:
    """Instance ids of the plugged-in USB devices that are one of `idents`."""
    from . import windows_driver
    api = windows_driver._api()
    ctypes = api.ctypes
    handle = api.setupapi.SetupDiGetClassDevsW(
        None, "USB", None, windows_driver.DIGCF_PRESENT | windows_driver.DIGCF_ALLCLASSES)
    if not handle or handle == windows_driver.INVALID_HANDLE:
        raise AwakeError(f"Windows could not list the USB devices "
                         f"(error {ctypes.get_last_error()}).")
    found = []
    try:
        index = 0
        while True:
            dev = api.DEVINFO()
            dev.cbSize = ctypes.sizeof(dev)
            if not api.setupapi.SetupDiEnumDeviceInfo(handle, index, ctypes.byref(dev)):
                break
            index += 1
            buffer = ctypes.create_unicode_buffer(512)
            if not api.setupapi.SetupDiGetDeviceInstanceIdW(
                    handle, ctypes.byref(dev), buffer, 512, None):
                continue
            if _is_remote(buffer.value, idents):
                found.append(buffer.value)
    finally:
        api.setupapi.SetupDiDestroyDeviceInfoList(handle)
    return found


def _read(instance: str, name: str):
    """A value of the device's own key, or None when it has none. No elevation."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            f"{_ENUM}{instance}\\{_KEY}") as key:
            return winreg.QueryValueEx(key, name)[0]
    except FileNotFoundError:
        return None


def _write(instance: str, name: str, value) -> None:
    """Set a value of the device's own key, or delete it for None. Elevated."""
    import winreg
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, f"{_ENUM}{instance}\\{_KEY}", 0,
                        winreg.KEY_SET_VALUE) as key:
        if value is None:
            try:
                winreg.DeleteValue(key, name)
            except FileNotFoundError:
                pass
        elif isinstance(value, int):
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, value)
        else:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, str(value))


def _restart(instance: str) -> None:
    """Restart the one device, as Device Manager's disable and enable does: Windows
    reads the value when the device starts, and a restart is also what wakes a remote
    that has already stopped answering. Elevated."""
    import ctypes
    from ctypes import wintypes

    from . import windows_driver
    api = windows_driver._api()

    class HEADER(ctypes.Structure):                       # SP_CLASSINSTALL_HEADER
        _fields_ = [("cbSize", wintypes.DWORD), ("InstallFunction", wintypes.DWORD)]

    class PROPCHANGE(ctypes.Structure):                   # SP_PROPCHANGE_PARAMS
        _fields_ = [("ClassInstallHeader", HEADER), ("StateChange", wintypes.DWORD),
                    ("Scope", wintypes.DWORD), ("HwProfile", wintypes.DWORD)]

    dif_propertychange, dics_propchange, dics_flag_global = 0x12, 0x3, 0x1
    setupapi = api.setupapi
    setupapi.SetupDiOpenDeviceInfoW.restype = wintypes.BOOL
    setupapi.SetupDiOpenDeviceInfoW.argtypes = [
        ctypes.c_void_p, wintypes.LPCWSTR, wintypes.HWND, wintypes.DWORD,
        ctypes.POINTER(api.DEVINFO)]
    setupapi.SetupDiSetClassInstallParamsW.restype = wintypes.BOOL
    setupapi.SetupDiSetClassInstallParamsW.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(api.DEVINFO), ctypes.c_void_p, wintypes.DWORD]

    handle = setupapi.SetupDiCreateDeviceInfoList(None, None)
    if not handle or handle == windows_driver.INVALID_HANDLE:
        raise AwakeError(f"Windows could not restart the remote "
                         f"(error {ctypes.get_last_error()}).")
    try:
        dev = api.DEVINFO()
        dev.cbSize = ctypes.sizeof(dev)
        params = PROPCHANGE()
        params.ClassInstallHeader.cbSize = ctypes.sizeof(HEADER)
        params.ClassInstallHeader.InstallFunction = dif_propertychange
        params.StateChange = dics_propchange
        params.Scope = dics_flag_global
        if not (setupapi.SetupDiOpenDeviceInfoW(handle, instance, None, 0,
                                                 ctypes.byref(dev))
                and setupapi.SetupDiSetClassInstallParamsW(
                    handle, ctypes.byref(dev), ctypes.byref(params),
                    ctypes.sizeof(params))
                and setupapi.SetupDiCallClassInstaller(dif_propertychange, handle,
                                                       ctypes.byref(dev))):
            raise AwakeError(f"Windows could not restart the remote "
                             f"(error {ctypes.get_last_error()}).")
    finally:
        setupapi.SetupDiDestroyDeviceInfoList(handle)


# --- what the application asks ---------------------------------------------------------

def remotes() -> list[dict]:
    """Each plugged-in remote this is for: `{"id", "awake"}`, `awake` when Windows has
    been told to leave it alone. No elevation needed; nothing off Windows."""
    if not applicable():
        return []
    return [{"id": instance, "awake": _read(instance, VALUE) == 0}
            for instance in _present(HARDWARE_IDS)]


def needs_step(found=None) -> bool:
    """Whether a remote is plugged in that Windows may still put to sleep."""
    found = remotes() if found is None else found
    return any(not remote["awake"] for remote in found)


def apply(action: str) -> str:
    """`keep-awake` or `allow-sleep` for each such remote plugged in. Needs an
    administrator. Returns what to tell the user."""
    if not applicable():
        raise AwakeError("Only Windows puts a remote to sleep this way.")
    if action not in ACTIONS:
        raise AwakeError(f"unknown action {action!r}")
    idents = HARDWARE_IDS
    changed, not_restarted = [], []
    for instance in _present(idents):
        now = _read(instance, VALUE)
        if action == KEEP_AWAKE:
            if now == 0:
                continue
            # Kept only on the first change: a second "keep awake" must not record 0
            # as what the remote had before.
            if _read(instance, PREVIOUS) is None:
                _write(instance, PREVIOUS, ABSENT if now is None else str(int(now)))
            _write(instance, VALUE, 0)
        else:
            before = _read(instance, PREVIOUS)
            if before is None and now != 0:
                continue                    # never changed by either program, and not kept awake
            # With no record the value was set by hand: 1 is what Windows gives a device.
            _write(instance, VALUE,
                   None if before == ABSENT else int(before) if before is not None else 1)
            _write(instance, PREVIOUS, None)
        changed.append(instance)
        try:
            _restart(instance)
        except AwakeError:
            not_restarted.append(instance)
    if not changed:
        return ("Nothing needed changing." if _present(idents)
                else "No remote that Windows puts to sleep is plugged in.")
    if not_restarted:
        # The value is written and Windows reads it when the device next starts.
        return ("The setting is saved, but Windows could not restart the remote. It takes "
                "effect the next time the remote is unplugged and plugged back in.")
    _settle(changed, idents)
    several = len(changed) > 1
    if action == KEEP_AWAKE:
        return ("Windows now leaves the remotes awake while they are plugged in." if several
                else "Windows now leaves the remote awake while it is plugged in.")
    return ("Windows may put the remotes to sleep again." if several
            else "Windows may put the remote to sleep again.")


def _settle(instances, idents, seconds: float = 10.0) -> None:
    """Wait for the restarted remotes to be there again."""
    wanted = {instance.upper() for instance in instances}
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if wanted <= {instance.upper() for instance in _present(idents)}:
            return
        time.sleep(0.5)
