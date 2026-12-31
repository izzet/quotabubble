"""The animated demo: a time-lapse of one 5-hour window, with three highlights.

The bubble is painted by the app's own widget code and the pace colours and tooltip come from
the app's own calculation. The usage figures, cursor, fades and backdrop are simulated.
Needs `ffmpeg` on PATH.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from media_common import (
    ACCENT,
    BACKGROUND,
    ROOT,
    TEXT,
    TEXT_DIM,
    TEXT_SOFT,
    app_state,
    paint_cursor,
    paint_glow,
    render_tooltip,
    render_widget,
    save,
    smooth,
    window,
)
from PySide6.QtCore import QEasingCurve, QPoint, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import QApplication

from quotabubble.app.settings import Settings
from quotabubble.app.state import AppState
from quotabubble.providers.base import AvailableResets, Credits, UsageSnapshot
from quotabubble.ui.bubble import BubbleWindow
from quotabubble.ui.panel import (
    HEADER_ROW_HEIGHT,
    PADDING,
    PROVIDER_GAP,
    WINDOW_ROW_HEIGHT,
    expanded_metric_tooltip_at,
)

FPS = 30
SCALE = 2
MARGIN = 28
TEXT_COLUMN = 215

# (minutes into Codex's 5-hour window, percent used)
KEYFRAMES = [(30, 5.0), (60, 14.0), (90, 36.0), (120, 67.0)]
STEP_MINUTES = 5  # the app refreshes every 5 minutes

# Timeline in seconds
ARRIVE_START, ARRIVE_END = 0.3, 1.1
CLICK_OPEN = 1.4
CAPTION_START = 4.0
# (time, minutes into the window); repeated minutes are pauses
LAPSE = [(4.4, 30), (6.6, 80), (9.0, 80), (10.8, 120)]
LAPSE_START, LAPSE_END = LAPSE[0][0], LAPSE[-1][0]
TOOLTIP_ARRIVE = 11.2
CLICK_CLOSE = 14.2
LEAVE_START, LEAVE_END = 14.5, 15.0
LOOP_FADE_START, DURATION = 15.3, 15.7
POSTER_TIME = 13.0


@dataclass(frozen=True)
class Highlight:
    start: float
    end: float
    title: str
    text: str
    top: int  # of the text, below the top margin
    rows: tuple[tuple[int, int], ...] = ()  # (provider, row) to spotlight
    providers: bool = False  # outline each provider instead, without dimming


HIGHLIGHTS = (
    Highlight(
        1.8,
        3.9,
        "All your tools",
        "Limits, spend and balance in one place.",
        0,
        providers=True,
    ),
    Highlight(
        6.7,
        9.0,
        "Early warning",
        "Still green, but on course to run out before the reset.",
        180,
        rows=((1, 0),),
    ),
    Highlight(
        11.0,
        13.9,
        "Time to ease off",
        "About an hour left, and the reset is 3 hours away.",
        258,
        rows=((1, 0),),
    ),
)


def used_at(minutes: float) -> float:
    for (m0, u0), (m1, u1) in zip(KEYFRAMES, KEYFRAMES[1:], strict=False):
        if m0 <= minutes <= m1:
            return u0 + (u1 - u0) * (minutes - m0) / (m1 - m0)
    return KEYFRAMES[-1][1]


def minutes_at(t: float) -> int:
    if t <= LAPSE_START:
        return LAPSE[0][1]
    for (t0, m0), (t1, m1) in zip(LAPSE, LAPSE[1:], strict=False):
        if t0 <= t <= t1:
            exact = m0 + (m1 - m0) * (t - t0) / (t1 - t0)
            return round(exact / STEP_MINUTES) * STEP_MINUTES
    return LAPSE[-1][1]


def demo_state(minutes: int, now: datetime | None = None) -> AppState:
    """Usage as it would read `minutes` into Codex's 5-hour window."""
    first_minute, last_minute = KEYFRAMES[0][0], KEYFRAMES[-1][0]
    # The extra 30s keeps countdowns from truncating to the minute below.
    now = (now or datetime.now(tz=UTC)) + timedelta(seconds=30)
    passed = timedelta(minutes=minutes - first_minute)
    done = (minutes - first_minute) / (last_minute - first_minute)

    def grow(start: float, end: float) -> float:
        return start + (end - start) * done

    def row(key, label, short, used, remaining, seconds=None):
        return window(now, key, label, short, used, remaining - passed, seconds)

    weekly = timedelta(days=2, hours=6)
    month = timedelta(days=18, hours=23)
    month_seconds = 30 * 86_400
    return app_state(
        UsageSnapshot(
            provider="claude",
            display_name="Claude",
            plan="Max",
            windows=[
                row("session", "5h", "5h", grow(12, 24), timedelta(hours=3, minutes=30)),
                row("weekly", "Weekly", "wk", grow(34, 38), weekly),
                row("weekly_scoped.fable", "Fable", "", grow(21, 25), weekly),
            ],
            # Money spent against a limit, so it rises.
            credits=Credits(display=f"${grow(13.59, 16.42):.2f} / $50.00"),
        ),
        UsageSnapshot(
            provider="codex",
            display_name="Codex",
            plan="Plus",
            windows=[
                row(
                    "session",
                    "5h",
                    "5h",
                    used_at(minutes),
                    timedelta(minutes=300 - first_minute),
                ),
                row("weekly", "Weekly", "wk", grow(10, 15), timedelta(days=3, hours=12)),
            ],
            resets=AvailableResets(count=3, earliest_expiry=now + timedelta(days=5, hours=15)),
        ),
        UsageSnapshot(
            provider="copilot",
            display_name="Copilot",
            plan="Individual",
            windows=[
                row("premium", "Premium", "pre", grow(5, 8), month, month_seconds),
                row("chat", "Chat", "ch", 0, month, month_seconds),
            ],
        ),
        UsageSnapshot(
            provider="deepseek",
            display_name="DeepSeek",
            # A prepaid balance, so it falls.
            credits=Credits(display=f"${grow(12.40, 9.85):.2f}"),
        ),
    )


def ease(t: float) -> float:
    curve = QEasingCurve(QEasingCurve.Type.InOutCubic)
    return curve.valueForProgress(min(1.0, max(0.0, t)))


def lerp(a: QPointF, b: QPointF, t: float) -> QPointF:
    return a + (b - a) * ease(t)


class Demo:
    def __init__(self) -> None:
        self.bubble = BubbleWindow(demo_state(KEYFRAMES[0][0]), Settings(position=(0, 0)))
        self.compact = self.bubble._compact_size()
        self.expanded = self.bubble._expanded_size()
        self.width = self.expanded.width() + 2 * MARGIN + TEXT_COLUMN
        self.height = self.expanded.height() + 2 * MARGIN

        # Anchored bottom-right, as the app clamps the bubble to the screen edge.
        self.right = self.width - MARGIN
        self.bottom = self.height - MARGIN
        self.offstage = QPointF(40, self.height - 30)
        self.click_spot = QPointF(
            self.right - self.compact.width() + 46,
            self.bottom - self.compact.height() / 2 + 14,
        )
        self.tooltip_spot, self.tooltip_text, self.tooltip_rect = self._find_codex_bar()
        self.first = QImage()
        self.first = self.frame(0.0)

    @property
    def pixel_size(self) -> tuple[int, int]:
        return self.width * SCALE, self.height * SCALE

    def _expanded_origin(self) -> QPoint:
        return QPoint(self.right - self.expanded.width(), self.bottom - self.expanded.height())

    def _find_codex_bar(self) -> tuple[QPointF, str, QRect]:
        """Ask the app's own hit test where the run-out warning is in the final state."""
        self.bubble._state = demo_state(KEYFRAMES[-1][0])
        providers = self.bubble._view().providers
        width = self.expanded.width()
        for y in range(self.expanded.height()):
            hit = expanded_metric_tooltip_at(providers, PADDING, width, width / 2, y)
            if hit and hit[0].startswith("Hits"):
                text, rect = hit
                rect = rect.translated(self._expanded_origin())
                return QPointF(rect.center().x() - 45, rect.center().y() + 2), text, rect
        raise RuntimeError("the sample data no longer produces a run-out warning")

    def cursor(self, t: float) -> QPointF:
        rest = self.tooltip_spot + QPointF(70, 46)
        if t < ARRIVE_END:
            progress = (t - ARRIVE_START) / (ARRIVE_END - ARRIVE_START)
            return lerp(self.offstage, self.click_spot, progress)
        if t < TOOLTIP_ARRIVE - 0.6:
            return lerp(self.click_spot, rest, (t - (CLICK_OPEN + 0.2)) / 0.6)
        if t < CLICK_CLOSE - 0.6:
            return lerp(rest, self.tooltip_spot, (t - (TOOLTIP_ARRIVE - 0.6)) / 0.6)
        if t < LEAVE_START:
            return lerp(self.tooltip_spot, self.click_spot, (t - (CLICK_CLOSE - 0.6)) / 0.5)
        progress = (t - LEAVE_START) / (LEAVE_END - LEAVE_START)
        return lerp(self.click_spot, self.offstage, progress)

    def opacity(self, t: float) -> float:
        """Idle until the cursor arrives; the loop cross-fade dims it again."""
        appearance = self.bubble._appearance()
        idle, hover = appearance.idle_opacity, appearance.hover_opacity
        entered = ARRIVE_START + 0.55
        fade = appearance.fade_duration_ms / 1000
        return idle + (hover - idle) * min(1.0, max(0.0, (t - entered) / fade))

    def bubble_image(self, t: float) -> QImage:
        bubble = self.bubble
        minutes = minutes_at(t) if t < LOOP_FADE_START else KEYFRAMES[0][0]
        bubble._state = demo_state(minutes)
        bubble._expanded = CLICK_OPEN <= t < CLICK_CLOSE
        if t < CLICK_CLOSE:
            progress = ease((t - CLICK_OPEN) / 0.15)
        else:
            progress = 1 - ease((t - CLICK_CLOSE) / 0.15)
        width = self.compact.width() + (self.expanded.width() - self.compact.width()) * progress
        height = self.compact.height() + (self.expanded.height() - self.compact.height()) * progress
        bubble.setFixedSize(round(width), round(height))
        return render_widget(bubble, SCALE)

    def frame(self, t: float) -> QImage:
        width, height = self.pixel_size
        canvas = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
        canvas.setDevicePixelRatio(SCALE)
        canvas.fill(BACKGROUND)
        painter = QPainter(canvas)
        smooth(painter)
        paint_glow(
            painter,
            self.width,
            self.height,
            QPointF(self.width * 0.75, self.height * 0.5),
            self.width * 0.6,
            34,
        )

        image = self.bubble_image(t)
        size = image.deviceIndependentSize()
        painter.setOpacity(self.opacity(t))
        painter.drawImage(QPointF(self.right - size.width(), self.bottom - size.height()), image)
        painter.setOpacity(1.0)

        fade_out = min(1.0, max(0.0, (CLICK_CLOSE + 0.3 - t) / 0.3))
        self._spotlight(painter, t)
        self._clock(painter, t, fade_out)
        self._list(painter, t, fade_out)
        if TOOLTIP_ARRIVE + 0.45 <= t < CLICK_CLOSE - 0.5:
            self._draw_tooltip(painter)
        self._draw_click(painter, t)
        paint_cursor(painter, self.cursor(t))

        if t >= LOOP_FADE_START:
            painter.setOpacity((t - LOOP_FADE_START) / (DURATION - LOOP_FADE_START))
            painter.drawImage(QPointF(0, 0), self.first)
        painter.end()
        return canvas

    def _clock(self, painter: QPainter, t: float, fade_out: float) -> None:
        if t < CAPTION_START:
            return
        hours, minutes = divmod(minutes_at(t), 60)
        top = MARGIN + 84
        painter.save()
        painter.setOpacity(min(1.0, (t - CAPTION_START) / 0.3) * fade_out)
        painter.setFont(QFont("Segoe UI", 8, QFont.Weight.DemiBold))
        painter.setPen(ACCENT)
        painter.drawText(QPointF(MARGIN, top + 14), "TIME-LAPSE")
        painter.setFont(QFont("Segoe UI", 24, QFont.Weight.DemiBold))
        painter.setPen(TEXT)
        painter.drawText(QPointF(MARGIN, top + 50), f"{hours}h {minutes:02d}m")
        painter.setFont(QFont("Segoe UI", 9))
        painter.setPen(TEXT_DIM)
        painter.drawText(QPointF(MARGIN, top + 72), "into Codex's 5-hour window")
        painter.restore()

    def _rect(self, provider: int, first_row: int, rows: int = 1) -> QRectF:
        views = self.bubble._view().providers
        y = self._expanded_origin().y() + PADDING
        for view in views[:provider]:
            y += HEADER_ROW_HEIGHT + len(view.expanded_metrics) * WINDOW_ROW_HEIGHT + PROVIDER_GAP
        if first_row >= 0:
            y += HEADER_ROW_HEIGHT + first_row * WINDOW_ROW_HEIGHT
            height = rows * WINDOW_ROW_HEIGHT
        else:  # the whole provider, header included
            height = HEADER_ROW_HEIGHT + len(views[provider].expanded_metrics) * WINDOW_ROW_HEIGHT
        left = self._expanded_origin().x()
        return QRectF(left + 6, y - 1, self.expanded.width() - 12, height + 2)

    def _spotlight(self, painter: QPainter, t: float) -> None:
        for item in HIGHLIGHTS:
            if not item.start <= t < item.end:
                continue
            holes = QPainterPath()
            if item.providers:
                for index in range(len(self.bubble._view().providers)):
                    holes.addRoundedRect(self._rect(index, -1), 6, 6)
            for provider, row in item.rows:
                holes.addRoundedRect(self._rect(provider, row), 6, 6)
            painter.save()
            painter.setOpacity(min(1.0, (t - item.start) / 0.25, (item.end - t) / 0.25))
            if not item.providers:
                shade = QPainterPath()
                shade.addRoundedRect(QRectF(QRect(self._expanded_origin(), self.expanded)), 14, 14)
                painter.fillPath(shade.subtracted(holes), QColor(10, 10, 13, 165))
            painter.setPen(QPen(QColor(94, 197, 132, 190), 1.2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(holes)
            painter.restore()

    def _list(self, painter: QPainter, t: float, fade_out: float) -> None:
        width = TEXT_COLUMN - 16
        for item in HIGHLIGHTS:
            if t < item.start:
                continue
            arrive = min(1.0, (t - item.start) / 0.3)
            y = MARGIN + item.top + 8 * (1 - ease(arrive))
            painter.save()
            painter.setOpacity(arrive * fade_out * (1.0 if t < item.end else 0.45))
            painter.fillRect(QRectF(MARGIN, y + 2, 3, 52), ACCENT)
            painter.setFont(QFont("Segoe UI", 11, QFont.Weight.DemiBold))
            painter.setPen(TEXT)
            painter.drawText(
                QRectF(MARGIN + 12, y, width, 20), Qt.AlignmentFlag.AlignLeft, item.title
            )
            painter.setFont(QFont("Segoe UI", 9))
            painter.setPen(TEXT_SOFT)
            painter.drawText(
                QRectF(MARGIN + 12, y + 22, width, 42), Qt.TextFlag.TextWordWrap, item.text
            )
            painter.restore()

    def _draw_tooltip(self, painter: QPainter) -> None:
        tip = render_tooltip(self.tooltip_text, SCALE)
        x = self.tooltip_rect.center().x() - int(tip.deviceIndependentSize().width()) // 2
        painter.drawImage(QPointF(x, self.tooltip_rect.bottom() + 4), tip)

    def _draw_click(self, painter: QPainter, t: float) -> None:
        for click in (CLICK_OPEN, CLICK_CLOSE):
            progress = (t - click) / 0.3
            if 0 <= progress < 1:
                painter.setPen(QPen(QColor(255, 255, 255, int(170 * (1 - progress))), 1.5))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(self.click_spot, 4 + 14 * progress, 4 + 14 * progress)


def _encode(frames: Path, size: tuple[int, int], options: list[str], output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgba",
            "-s",
            f"{size[0]}x{size[1]}",
            "-r",
            str(FPS),
            "-i",
            str(frames),
            *options,
            str(output),
        ],
        check=True,
    )
    print(f"wrote {output} ({output.stat().st_size / 1024:.0f} KB)")


def build(root: Path = ROOT) -> None:
    if shutil.which("ffmpeg") is None:
        raise SystemExit("ffmpeg is needed to encode the demo and is not on PATH")
    demo = Demo()
    public = root / "website" / "public"
    with tempfile.TemporaryDirectory() as temporary:
        frames = Path(temporary) / "frames.rgba"
        with frames.open("wb") as stream:
            for index in range(round(DURATION * FPS)):
                image = demo.frame(index / FPS).convertToFormat(QImage.Format.Format_RGBA8888)
                stream.write(image.constBits())
        _encode(
            frames,
            demo.pixel_size,
            ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-movflags", "+faststart"],
            public / "demo.mp4",
        )
        _encode(
            frames,
            demo.pixel_size,
            [
                "-vf",
                "fps=15,scale=iw*3/4:-1:flags=lanczos,split[a][b];"
                "[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4",
                "-loop",
                "0",
            ],
            root / "assets" / "demo.gif",
        )
    save(demo.frame(POSTER_TIME), public / "demo-poster.png")


if __name__ == "__main__":
    QApplication.instance() or QApplication([])
    build()
