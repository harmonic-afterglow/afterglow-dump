"""The macOS app keeps the icon its bundle carries; everything else sets the window's."""
import sys

import pytest


class App:
    def __init__(self):
        self.icons = []

    def setWindowIcon(self, icon):
        self.icons.append(icon)


@pytest.fixture
def app(qapp, monkeypatch):
    from afterglow_dump import app as module
    monkeypatch.setattr(module, "window_icon", lambda: "the mark")
    return App()


def test_the_built_macos_app_sets_no_window_icon_over_its_bundle_s(app, monkeypatch):
    from afterglow_dump import app as module
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    module.set_application_icon(app)
    assert app.icons == []


def test_from_source_on_a_mac_the_icon_is_still_set(app, monkeypatch):
    from afterglow_dump import app as module
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.delattr(sys, "frozen", raising=False)
    module.set_application_icon(app)
    assert app.icons == ["the mark"]


@pytest.mark.parametrize("platform", ["win32", "linux"])
def test_a_built_app_on_another_system_sets_it(app, monkeypatch, platform):
    from afterglow_dump import app as module
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    module.set_application_icon(app)
    assert app.icons == ["the mark"]
