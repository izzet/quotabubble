from __future__ import annotations

import json
from pathlib import Path

EXTENSION_DIR = Path(__file__).parents[1] / "gnome-shell-extension"
DBUS_SERVICE = (
    Path(__file__).parents[1] / "packaging" / "linux" / "dev.izzet.quotabubble.service"
)


def test_extension_metadata_declares_the_installed_uuid() -> None:
    metadata = json.loads((EXTENSION_DIR / "metadata.json").read_text(encoding="utf-8"))

    assert metadata["uuid"] == "quotabubble@izzet.dev"
    assert metadata["shell-version"] == ["45", "46", "47", "48"]


def test_extension_has_its_required_entrypoint() -> None:
    source = (EXTENSION_DIR / "extension.js").read_text(encoding="utf-8")

    assert "export default class QuotaBubbleExtension" in source
    assert "dev.izzet.quotabubble.Service1" in source
    assert "Main.layoutManager.addChrome" in source
    assert "_setExpanded" in source
    assert "_beginPointerAction" in source
    assert "Gio.DBusProxy.new_for_bus_finish" in source
    assert "proxy.call_finish" in source
    assert "BubbleRenderer" in source
    assert "Gio.bus_watch_name" in source
    assert "Settings…" in source
    assert "dev.izzet.QuotaBubbleSettings.desktop" in source
    assert "GLib.timeout_add" in source
    assert "fade_delay_ms" in source
    assert "fade_duration_ms" in source
    # The service sends notifications itself; handling the signal too would show each twice.
    assert "NotificationRaised" not in source
    assert "Main.notify" not in source
    assert "_dbusSignalId" in source
    assert "this._actor.opacity = Math.round(opacity * 255)" in source
    assert "'g-signal'" in source
    assert "parameters.deepUnpack()" in source
    assert "AppearanceChanged" in source
    assert "connectSignal" not in source
    assert "_handleServiceSignal" in source
    assert "SetPosition" in source
    assert "_restorePosition" in source
    assert "_savePosition" in source
    assert "_userMoved" in source
    assert "quotabubble-tooltip" in source
    assert "'motion-event'" in source
    assert "tooltipAt(" in source
    assert "_hideTooltip" in source


def test_extension_starts_the_service_when_it_is_not_running() -> None:
    source = (EXTENSION_DIR / "extension.js").read_text(encoding="utf-8")

    assert "Gio.BusNameWatcherFlags.AUTO_START" in source
    assert "'StartServiceByName'" in source
    assert "_scheduleServiceRestart" in source


def test_extension_places_a_new_bubble_inside_the_work_area() -> None:
    source = (EXTENSION_DIR / "extension.js").read_text(encoding="utf-8")

    assert "getWorkAreaForMonitor" in source
    assert "'workareas-changed'" in source


def test_extension_grabs_the_pointer_while_dragging() -> None:
    source = (EXTENSION_DIR / "extension.js").read_text(encoding="utf-8")

    assert "global.stage.grab(this._actor)" in source
    assert "this._pointerGrab?.dismiss()" in source


def test_extension_renderer_uses_the_presentation_contract() -> None:
    source = (EXTENSION_DIR / "renderer.js").read_text(encoding="utf-8")

    assert "St.DrawingArea" in source
    assert "expanded_metrics" in source
    assert "compact_metrics" in source
    assert "./generated/design-tokens.js" in source
    assert "Number.isInteger(metric.percent)" in source
    assert "size.miniPercentWidth" in source
    assert "size.compactGroupGap" in source
    assert "width - size.padding - 85" not in source
    assert "new Cairo.ImageSurface" in source
    assert "size.nameGap" in source
    assert "this._compactWidth(providers)" in source
    assert "Math.max(size.expandedWidth, compactWidth)" in source
    assert "projected_fraction" in source
    assert "projected_tone" in source
    assert "tooltipAt(x, y)" in source
    # The extension's own fallback view has no percent at all, so null is not enough.
    assert "percent === null" not in source


def test_package_activates_the_extension_service_on_the_session_bus() -> None:
    payload = DBUS_SERVICE.read_text(encoding="utf-8")

    assert "Name=dev.izzet.quotabubble" in payload
    assert "Exec=/usr/lib/quotabubble/quotabubble-service" in payload


def test_linux_settings_desktop_entry_uses_the_settings_launcher() -> None:
    payload = (
        Path(__file__).parents[1]
        / "packaging"
        / "linux"
        / "dev.izzet.QuotaBubbleSettings.desktop"
    ).read_text(encoding="utf-8")

    assert "Exec=quotabubble-settings" in payload
