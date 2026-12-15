# PyInstaller spec: one folder on Linux (packaging/linux/build-appimage.sh makes it an
# AppImage), one file on Windows, an .app on macOS - as Afterglow's packaging/afterglow.spec.
# On PyQt6, or PyQt5 for the legacy builds (Windows 7, macOS 10.13).
# AFTERGLOW_DUMP_LIBCONCORD names the libconcord to carry (built from Afterglow's fork).
# AFTERGLOW_DUMP_EXTRA names more libraries, separated by the path separator, that
# PyInstaller leaves out as "the system's" when not every system has them: on Linux,
# libcrypt.so.1, which libcurl's Kerberos needs and systems on libxcrypt lack
# (packaging/linux/build-bundle.sh). Each is bundled under the name it is given.
import os
import sys
from pathlib import Path

ROOT = Path(SPECPATH).parent
binaries = []
library = os.environ.get("AFTERGLOW_DUMP_LIBCONCORD")
if library:
    if not Path(library).is_file():
        raise SystemExit(f"AFTERGLOW_DUMP_LIBCONCORD is not a file: {library}")
    binaries.append((library, "."))
for extra in filter(None, os.environ.get("AFTERGLOW_DUMP_EXTRA", "").split(os.pathsep)):
    if not Path(extra).is_file():
        raise SystemExit(f"AFTERGLOW_DUMP_EXTRA names no file: {extra}")
    binaries.append((extra, "."))

# The Universal C runtime, for Windows 7, as in Afterglow's spec: Python 3.5+ needs it,
# and Windows 7 has it only after update KB2999226. The legacy Windows build points
# AFTERGLOW_DUMP_UCRT at the redistributable DLLs in the Windows SDK; Windows 10 and
# later use their own copy regardless.
ucrt = os.environ.get("AFTERGLOW_DUMP_UCRT")
if ucrt:
    found = sorted(Path(ucrt).glob("*.dll"))
    if not any(dll.name.lower() == "ucrtbase.dll" for dll in found):
        raise SystemExit(f"AFTERGLOW_DUMP_UCRT holds no ucrtbase.dll: {ucrt}")
    binaries += [(str(dll), ".") for dll in found]

# The Windows 7 direct-access installer, in both architectures (Afterglow's
# packaging/windows/afterglow-winusb.c; see windows_driver.py). The legacy Windows build
# sets AFTERGLOW_DUMP_HELPERS to the folder the cross-build left them in.
helpers = os.environ.get("AFTERGLOW_DUMP_HELPERS")
if helpers:
    found = sorted(Path(helpers).glob("afterglow-winusb-*.exe"))
    if len(found) != 2:
        raise SystemExit(f"AFTERGLOW_DUMP_HELPERS should hold both helpers: {found}")
    binaries += [(str(helper), ".") for helper in found]

# The Qt binding the window will run on (see afterglow_dump.qt): PyQt6, or PyQt5 for the
# legacy builds. Only that one is bundled, should the other be installed too.
sys.path.insert(0, str(ROOT / "src"))
from afterglow_dump.qt import API  # noqa: E402
OTHER = "PyQt5" if API == "PyQt6" else "PyQt6"

# One window of Qt Widgets: none of Qt's network, QML, PDF or SVG parts, nor its
# translations, nor the GTK theme plugin (it drags in the whole of GTK). What stays: the
# Wayland and X11 platforms and the desktop portal (native
# file dialogs) on Linux, Cocoa and Windows platforms elsewhere.
UNUSED = ("QtNetwork", "QtQml", "QtQuick", "QtPdf", "QtSvg", "QtOpenGL", "QtMultimedia",
          "QtSql", "QtTest", "QtXml", "QtPrintSupport", "QtVirtualKeyboard", "QtWebSockets")
BRANDING = ROOT / "src" / "afterglow_dump" / "branding"
SYMBOLS = ROOT / "src" / "afterglow_dump" / "symbols"
analysis = Analysis([str(ROOT / "packaging" / "main.py")], pathex=[str(ROOT / "src")],
                    binaries=binaries,
                    datas=[*((str(BRANDING / name), "afterglow_dump/branding")
                             for name in ("dump-icon.png", "dump-icon.ico")),
                           # the settings gear (Material Symbols) with its licence
                           *((str(file), "afterglow_dump/symbols")
                             for file in sorted(SYMBOLS.iterdir()))],
                    excludes=["unittest", "pydoc", "test", "tkinter", OTHER,
                              *(f"{API}.{module}" for module in UNUSED)])


# What the GTK theme plugin brings with it from the build machine: GTK, its drawing and
# text stack, image loaders, search, and a second copy of ICU (Qt carries its own).
# Not SQLite: on Ubuntu 20.04, where the AppImage is built, libconcord needs it too
# (libcurl -> LDAP -> SASL -> Heimdal Kerberos), and build-bundle.sh's check said so.
GTK_STACK = ("libgtk-", "libgdk-", "libgdk_pixbuf", "libglycin", "libcairo", "libpango",
             "libatk", "libatspi", "libepoxy", "libtinysparql", "libcloudproviders",
             "libjson-glib", "libseccomp", "libpixman", "liblcms2", "libxml2", "libthai",
             "libdatrie", "libicudata.so.7", "libicuuc.so.7", "libicui18n.so.7")


def wanted(entry) -> bool:
    name = entry[0].replace("\\", "/")
    base = name.rsplit("/", 1)[-1]
    if "/" not in name and base.startswith(GTK_STACK) and not base.endswith(".so.73"):
        return False
    if any(f"{module}." in name or f"{module}5" in name or f"Qt6{module[2:]}" in name
           or f"Qt5{module[2:]}" in name for module in UNUSED):
        return False
    # macOS: the link PyInstaller puts beside the app's code for each Qt framework, by
    # its bare name. Left behind when its framework is, it points at nothing, and
    # `codesign --verify --strict` refuses the app.
    if base in UNUSED:
        return False
    return not any(part in name for part in ("/translations/", "/qml/", "/tls/",
                                             "/imageformats/libqsvg", "/imageformats/libqpdf",
                                             "/iconengines/", "/sqldrivers/",
                                             "platformthemes/libqgtk3"))


analysis.binaries = [entry for entry in analysis.binaries if wanted(entry)]
analysis.datas = [entry for entry in analysis.datas if wanted(entry)]

# Every native file going into the bundle, one source path per line, for the Windows 7
# check (packaging/windows/win7check.py): a one-file executable cannot be read afterwards.
if os.environ.get("AFTERGLOW_DUMP_BINARIES_LIST"):
    Path(os.environ["AFTERGLOW_DUMP_BINARIES_LIST"]).write_text(
        "".join(f"{entry[1]}\n" for entry in analysis.binaries))

pyz = PYZ(analysis.pure)

if sys.platform.startswith("linux"):
    # A folder, which the AppImage mounts where it is rather than unpacking a one-file
    # executable on every start. Its menu entry and icon come from build-appimage.sh.
    exe = EXE(pyz, analysis.scripts, [], exclude_binaries=True, name="afterglow-dump",
              console=True, upx=False)
    collected = COLLECT(exe, analysis.binaries, analysis.datas, upx=False,
                        name="afterglow-dump")
elif sys.platform == "darwin":
    # The icon is the macOS design from Icon Composer (packaging/macos/afterglow-dump.icon),
    # when packaging/macos/app-icon.sh has compiled it into AFTERGLOW_DUMP_MACOS_APP_ICON:
    # Assets.car for macOS 26 and later, named by CFBundleIconName, and an .icns for older
    # systems. Assets.car rides in as data, which PyInstaller places in Contents/Resources
    # before it signs, so nothing is signed twice. Without that folder (a build on a Mac
    # without Xcode 26) it is dump-icon.icns, which macOS 26 shows in a grey frame.
    icon = str(BRANDING / "dump-icon.icns")
    icon_plist = {}
    app_datas = analysis.datas
    if os.environ.get("AFTERGLOW_DUMP_MACOS_APP_ICON"):
        compiled_icon = Path(os.environ["AFTERGLOW_DUMP_MACOS_APP_ICON"])
        icon = str(compiled_icon / "afterglow-dump.icns")
        app_datas = analysis.datas + [("Assets.car", str(compiled_icon / "Assets.car"), "DATA")]
        icon_plist = {"CFBundleIconName": "afterglow-dump"}
    exe = EXE(pyz, analysis.scripts, [], exclude_binaries=True, name="afterglow-dump",
              console=False, icon=icon)
    collected = COLLECT(exe, analysis.binaries, app_datas, name="afterglow-dump")
    app = BUNDLE(collected, name="Afterglow Dump.app", icon=icon,
                 bundle_identifier="io.github.harmonic-afterglow.afterglow-dump",
                 version=os.environ.get("AFTERGLOW_DUMP_VERSION", "0.0.0"),
                 info_plist={"NSHighResolutionCapable": True,
                             # What the build was made for: 13.0 for the Qt 6
                             # builds, 10.13 for the legacy Intel one. minos.py
                             # checks every binary against it.
                             "LSMinimumSystemVersion":
                                 os.environ.get("AFTERGLOW_DUMP_MACOS_MIN", "13.0"),
                             **icon_plist})
else:
    exe = EXE(pyz, analysis.scripts, analysis.binaries, analysis.datas, [],
              name="afterglow-dump", console=sys.platform != "win32", upx=False,
              icon=str(BRANDING / "dump-icon.ico"))
