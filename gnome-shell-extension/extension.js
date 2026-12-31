import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
import {BubbleRenderer} from './renderer.js';

const BUS_NAME = 'dev.izzet.quotabubble';
const OBJECT_PATH = '/dev/izzet/quotabubble';
const INTERFACE_NAME = 'dev.izzet.quotabubble.Service1';
const DRAG_THRESHOLD = 4;
const TOOLTIP_DELAY_MS = 500;
const DEFAULT_MARGIN = 24;
const SERVICE_RESTART_DELAY_S = 30;
const DEFAULT_APPEARANCE = {
    idle_opacity: 0.25,
    hover_opacity: 1,
    fade_delay_ms: 700,
    fade_duration_ms: 180,
};

export default class QuotaBubbleExtension extends Extension {
    enable() {
        this._enabled = true;
        this._expanded = false;
        this._userMoved = false;
        this._hasSavedPosition = false;
        this._appearance = DEFAULT_APPEARANCE;
        this._renderer = new BubbleRenderer();
        this._actor = this._renderer.actor;
        this._menu = new PopupMenu.PopupMenu(this._actor, 0.5, St.Side.TOP);
        this._menu.addAction('Refresh', () => this._requestRefresh());
        this._menu.addAction('Settings…', () => this._openSettings());
        Main.uiGroup.add_child(this._menu.actor);
        this._menu.actor.hide();
        this._tooltip = new St.Label({
            style_class: 'quotabubble-tooltip',
            visible: false,
        });
        Main.uiGroup.add_child(this._tooltip);
        this._tooltipTarget = null;
        this._buttonPressId = this._actor.connect(
            'button-press-event',
            (_actor, event) => this._beginPointerAction(event),
        );
        this._motionId = this._actor.connect(
            'motion-event',
            (_actor, event) => this._onMotion(event),
        );
        this._enterId = this._actor.connect('enter-event', () => this._onEnter());
        this._leaveId = this._actor.connect('leave-event', () => this._onLeave());
        this._capturedId = this._actor.connect(
            'captured-event',
            (_actor, event) => this._handleCapturedEvent(event),
        );
        Main.layoutManager.addChrome(this._actor, {
            affectsStruts: false,
            trackFullscreen: false,
        });
        this._placeByDefault();
        // The dock and the top bar can claim their space after this extension loads.
        this._workareasId = global.display.connect(
            'workareas-changed',
            () => this._placeByDefault(),
        );
        this._setOpacity(this._appearance.idle_opacity, true);
        this._nameWatchId = Gio.bus_watch_name(
            Gio.BusType.SESSION,
            BUS_NAME,
            Gio.BusNameWatcherFlags.AUTO_START,
            () => this._connectService(),
            () => this._serviceVanished(),
        );
    }

    disable() {
        this._enabled = false;
        this._userMoved = false;
        this._endPointerAction();
        this._cancelFade();
        this._cancelServiceRestart();
        this._hideTooltip();
        if (this._workareasId)
            global.display.disconnect(this._workareasId);
        this._workareasId = null;
        if (this._nameWatchId)
            Gio.bus_unwatch_name(this._nameWatchId);
        this._nameWatchId = null;
        this._disconnectService();
        this._menu?.destroy();
        this._menu = null;
        this._tooltip?.destroy();
        this._tooltip = null;
        this._actor?.disconnect(this._buttonPressId);
        this._actor?.disconnect(this._motionId);
        this._actor?.disconnect(this._enterId);
        this._actor?.disconnect(this._leaveId);
        this._actor?.disconnect(this._capturedId);
        this._actor?.destroy();
        this._actor = null;
    }

    async _connectService() {
        this._cancelServiceRestart();
        this._disconnectService();
        try {
            const proxy = await this._createProxy();
            if (!this._enabled)
                return;
            this._proxy = proxy;
            this._dbusSignalId = proxy.connect(
                'g-signal',
                (_proxy, _sender, signalName, parameters) =>
                    this._handleServiceSignal(signalName, parameters.deepUnpack()),
            );
            const result = await this._getState(proxy);
            if (this._enabled)
                this._render(result.deepUnpack()[0]);
        } catch (error) {
            console.error(`QuotaBubble could not connect to its service: ${error.message}`);
            this._renderFallback('Service unavailable');
        }
    }

    _disconnectService() {
        if (this._dbusSignalId !== undefined)
            this._proxy?.disconnect(this._dbusSignalId);
        this._dbusSignalId = undefined;
        this._proxy = null;
    }

    // Notifications are not handled here: the service sends them itself through
    // org.freedesktop.Notifications (so they can replace and expire), and raising
    // them here as well would show every alert twice.
    _handleServiceSignal(signalName, args) {
        if (signalName === 'StateChanged') {
            this._render(args[0]);
        } else if (signalName === 'AppearanceChanged') {
            this._applyAppearance(JSON.parse(args[0]));
        }
    }

    _serviceVanished() {
        this._disconnectService();
        if (!this._enabled)
            return;
        this._renderFallback('Service unavailable');
        this._scheduleServiceRestart();
    }

    // The name watch only starts the service once, so a service that exits later has
    // to be started again here. The delay keeps a crashing service from looping.
    _scheduleServiceRestart() {
        this._cancelServiceRestart();
        this._restartTimeoutId = GLib.timeout_add_seconds(
            GLib.PRIORITY_DEFAULT,
            SERVICE_RESTART_DELAY_S,
            () => {
                this._restartTimeoutId = null;
                this._startService();
                return GLib.SOURCE_REMOVE;
            },
        );
    }

    _cancelServiceRestart() {
        if (this._restartTimeoutId) {
            GLib.Source.remove(this._restartTimeoutId);
            this._restartTimeoutId = null;
        }
    }

    _startService() {
        Gio.DBus.session.call(
            'org.freedesktop.DBus',
            '/org/freedesktop/DBus',
            'org.freedesktop.DBus',
            'StartServiceByName',
            new GLib.Variant('(su)', [BUS_NAME, 0]),
            null,
            Gio.DBusCallFlags.NONE,
            -1,
            null,
            (connection, result) => {
                try {
                    connection.call_finish(result);
                } catch (error) {
                    console.error(`QuotaBubble could not start its service: ${error.message}`);
                }
            },
        );
    }

    _createProxy() {
        return new Promise((resolve, reject) => {
            Gio.DBusProxy.new_for_bus(
                Gio.BusType.SESSION,
                Gio.DBusProxyFlags.NONE,
                null,
                BUS_NAME,
                OBJECT_PATH,
                INTERFACE_NAME,
                null,
                (_source, result) => {
                    try {
                        resolve(Gio.DBusProxy.new_for_bus_finish(result));
                    } catch (error) {
                        reject(error);
                    }
                },
            );
        });
    }

    _getState(proxy) {
        return new Promise((resolve, reject) => {
            proxy.call(
                'GetState',
                null,
                Gio.DBusCallFlags.NONE,
                -1,
                null,
                (_proxy, result) => {
                    try {
                        resolve(proxy.call_finish(result));
                    } catch (error) {
                        reject(error);
                    }
                },
            );
        });
    }

    _beginPointerAction(event) {
        if (event.get_button() === Clutter.BUTTON_SECONDARY) {
            this._hideTooltip();
            this._menu.open();
            return Clutter.EVENT_STOP;
        }
        if (event.get_button() !== Clutter.BUTTON_PRIMARY)
            return Clutter.EVENT_PROPAGATE;

        this._hideTooltip();
        const [x, y] = event.get_coords();
        this._pointerAction = {
            x,
            y,
            actorX: this._actor.x,
            actorY: this._actor.y,
            dragged: false,
        };
        this._cancelFade();
        this._setOpacity(this._appearance.hover_opacity);
        // Without a grab, events go to whatever window is under the pointer as soon as
        // it leaves the bubble, which loses a fast drag and its button release.
        this._pointerGrab = global.stage.grab(this._actor);
        return Clutter.EVENT_STOP;
    }

    _handleCapturedEvent(event) {
        if (!this._pointerAction)
            return Clutter.EVENT_PROPAGATE;

        if (event.type() === Clutter.EventType.MOTION) {
            const [x, y] = event.get_coords();
            const dx = x - this._pointerAction.x;
            const dy = y - this._pointerAction.y;
            if (Math.abs(dx) >= DRAG_THRESHOLD || Math.abs(dy) >= DRAG_THRESHOLD)
                this._pointerAction.dragged = true;
            if (this._pointerAction.dragged)
                this._actor.set_position(this._pointerAction.actorX + dx, this._pointerAction.actorY + dy);
            return Clutter.EVENT_STOP;
        }

        if (event.type() === Clutter.EventType.BUTTON_RELEASE) {
            const dragged = this._pointerAction.dragged;
            this._endPointerAction();
            if (!dragged) {
                this._setExpanded(!this._expanded);
            } else {
                this._userMoved = true;
                this._savePosition(this._actor.x, this._actor.y);
                if (!this._actor.get_hover())
                    this._scheduleFade();
            }
            return Clutter.EVENT_STOP;
        }

        return Clutter.EVENT_PROPAGATE;
    }

    _endPointerAction() {
        this._pointerAction = null;
        this._pointerGrab?.dismiss();
        this._pointerGrab = null;
    }

    _setExpanded(expanded) {
        this._expanded = expanded;
        this._renderer?.setExpanded(expanded);
        if (expanded) {
            this._cancelFade();
            this._setOpacity(this._appearance.hover_opacity);
        } else {
            this._hideTooltip();
            if (!this._actor.get_hover())
                this._scheduleFade();
        }
    }

    _placeByDefault() {
        if (this._userMoved || this._hasSavedPosition || this._pointerAction)
            return;
        if (!Main.layoutManager.primaryMonitor)
            return;
        const area = Main.layoutManager.getWorkAreaForMonitor(Main.layoutManager.primaryIndex);
        this._actor?.set_position(area.x + DEFAULT_MARGIN, area.y + DEFAULT_MARGIN);
    }

    _restorePosition(x, y) {
        const width = this._actor?.width || 48;
        const height = this._actor?.height || 48;
        const stageWidth = global.stage?.width ?? 1920;
        const stageHeight = global.stage?.height ?? 1080;
        const maxX = Math.max(0, stageWidth - width);
        const maxY = Math.max(0, stageHeight - height);
        const clampedX = Math.max(0, Math.min(x, maxX));
        const clampedY = Math.max(0, Math.min(y, maxY));
        this._actor?.set_position(clampedX, clampedY);
    }

    _savePosition(x, y) {
        this._proxy?.call(
            'SetPosition',
            new GLib.Variant('(ii)', [Math.round(x), Math.round(y)]),
            Gio.DBusCallFlags.NONE,
            -1,
            null,
            (_proxy, result) => {
                try {
                    this._proxy?.call_finish(result);
                } catch (error) {
                    console.error(`QuotaBubble could not save position: ${error.message}`);
                }
            },
        );
    }

    _render(payload) {
        try {
            const state = JSON.parse(payload);
            if (state.version !== 1 || !Array.isArray(state.providers))
                throw new Error('unsupported presentation contract');
            this._applyAppearance(state.appearance ?? DEFAULT_APPEARANCE);
            if (Array.isArray(state.position) && state.position.length === 2 && !this._userMoved) {
                this._hasSavedPosition = true;
                this._restorePosition(state.position[0], state.position[1]);
            }
            this._renderer?.setView(state);
        } catch (error) {
            console.error(`QuotaBubble received an invalid service state: ${error.message}`);
            this._renderFallback('Invalid service data');
        }
    }

    _renderFallback(message) {
        this._renderer?.setView({
            version: 1,
            providers: [{
                name: 'QuotaBubble',
                stale: false,
                compact_metrics: [{label: message, detail: message}],
                expanded_metrics: [{label: message, detail: message}],
            }],
        });
    }

    _requestRefresh() {
        if (!this._proxy) {
            this._startService();
            return;
        }
        this._proxy.call(
            'Refresh',
            null,
            Gio.DBusCallFlags.NONE,
            -1,
            null,
            (_proxy, result) => {
                try {
                    this._proxy?.call_finish(result);
                } catch (error) {
                    console.error(`QuotaBubble could not refresh: ${error.message}`);
                }
            },
        );
    }

    _openSettings() {
        const application = Gio.DesktopAppInfo.new('dev.izzet.QuotaBubbleSettings.desktop');
        if (application)
            application.launch([], null);
        else
            console.error('QuotaBubble settings application is not installed');
    }

    _applyAppearance(appearance) {
        this._appearance = appearance;
        if (!this._expanded && !this._pointerAction) {
            this._cancelFade();
            this._setOpacity(
                this._actor.get_hover()
                    ? this._appearance.hover_opacity
                    : this._appearance.idle_opacity,
                true,
            );
        }
    }

    _onEnter() {
        this._cancelFade();
        this._setOpacity(this._appearance.hover_opacity);
        return Clutter.EVENT_PROPAGATE;
    }

    _onLeave() {
        this._hideTooltip();
        if (!this._expanded && !this._pointerAction)
            this._scheduleFade();
        return Clutter.EVENT_PROPAGATE;
    }

    _onMotion(event) {
        if (!this._expanded || this._pointerAction) {
            this._hideTooltip();
            return Clutter.EVENT_PROPAGATE;
        }
        const [stageX, stageY] = event.get_coords();
        const hit = this._renderer?.tooltipAt(stageX - this._actor.x, stageY - this._actor.y);
        if (!hit) {
            this._hideTooltip();
            return Clutter.EVENT_PROPAGATE;
        }
        const key = `${hit.rect.y}:${hit.text}`;
        if (this._tooltipTarget === key)
            return Clutter.EVENT_PROPAGATE;
        this._cancelTooltipTimer();
        this._tooltip?.hide();
        this._tooltipTarget = key;
        this._tooltipTimeoutId = GLib.timeout_add(
            GLib.PRIORITY_DEFAULT,
            TOOLTIP_DELAY_MS,
            () => {
                this._tooltipTimeoutId = null;
                this._showTooltip(hit.text, hit.rect);
                return GLib.SOURCE_REMOVE;
            },
        );
        return Clutter.EVENT_PROPAGATE;
    }

    _showTooltip(text, rect) {
        if (!this._tooltip || !this._expanded || this._pointerAction)
            return;
        this._tooltip.text = text;
        this._tooltip.show();
        const stageWidth = global.stage?.width ?? 1920;
        const stageHeight = global.stage?.height ?? 1080;
        const [, width] = this._tooltip.get_preferred_width(-1);
        const [, height] = this._tooltip.get_preferred_height(-1);
        const centeredX = this._actor.x + rect.x + rect.width / 2 - width / 2;
        const x = Math.max(8, Math.min(centeredX, stageWidth - width - 8));
        const belowY = this._actor.y + rect.y + rect.height + 4;
        const y = belowY + height <= stageHeight - 8
            ? belowY
            : Math.max(8, this._actor.y + rect.y - height - 4);
        this._tooltip.set_position(Math.round(x), Math.round(y));
    }

    _cancelTooltipTimer() {
        if (this._tooltipTimeoutId) {
            GLib.Source.remove(this._tooltipTimeoutId);
            this._tooltipTimeoutId = null;
        }
    }

    _hideTooltip() {
        this._cancelTooltipTimer();
        this._tooltipTarget = null;
        this._tooltip?.hide();
    }

    _scheduleFade() {
        this._cancelFade();
        this._fadeTimeoutId = GLib.timeout_add(
            GLib.PRIORITY_DEFAULT,
            this._appearance.fade_delay_ms,
            () => {
                this._fadeTimeoutId = null;
                if (!this._expanded && !this._pointerAction)
                    this._setOpacity(this._appearance.idle_opacity);
                return GLib.SOURCE_REMOVE;
            },
        );
    }

    _cancelFade() {
        if (this._fadeTimeoutId) {
            GLib.Source.remove(this._fadeTimeoutId);
            this._fadeTimeoutId = null;
        }
    }

    _setOpacity(opacity, immediate = false) {
        if (immediate) {
            this._actor?.remove_all_transitions();
            this._actor.opacity = Math.round(opacity * 255);
            return;
        }
        this._actor?.ease({
            opacity: Math.round(opacity * 255),
            duration: this._appearance.fade_duration_ms,
            mode: Clutter.AnimationMode.EASE_IN_OUT_QUAD,
        });
    }
}
