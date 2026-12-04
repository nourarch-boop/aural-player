"""Aural's waveform and adapters for Nour Multimedia's sound pictures."""
from __future__ import annotations

import math
from typing import Sequence

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QRadialGradient

from .nour_reference.visuals import draw

def draw_amber_wave(
    p: QPainter,
    rect: QRectF,
    levels: Sequence[float],
    phase: float = 0.0,
    split_center_gap: float = 0.0,
) -> None:
    """Paint the mood board's signature symmetric 'Amber Wave' visualizer.

    If split_center_gap > 0 (Full Mode Now Playing bar), draws two rich symmetric wings
    flanking the center Play/Pause ring; otherwise (Mini Mode Audio), draws one continuous
    center-peaked symmetric wave.
    """
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    w, h = rect.width(), rect.height()
    if w <= 16 or h <= 8:
        p.restore()
        return

    cy = rect.center().y()
    lv = np.asarray(levels if len(levels) else np.zeros(60), dtype=float)

    def paint_span(x0: float, x1: float, peak_bias_pos: float) -> None:
        span_w = x1 - x0
        if span_w <= 12:
            return
        step = 6.2
        count = max(12, int(span_w / step))
        actual_step = span_w / count

        # Soft ambient orange-rose glow behind the peak cluster
        gx = x0 + span_w * peak_bias_pos
        amb = QRadialGradient(QPointF(), 1.0)
        amb.setColorAt(0.0, QColor(255, 132, 46, 56))
        amb.setColorAt(0.55, QColor(244, 68, 118, 24))
        amb.setColorAt(1.0, QColor(244, 68, 118, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(amb))
        p.save()
        p.translate(gx, cy)
        p.scale(span_w * 0.33, h * 0.47)
        p.drawEllipse(QPointF(), 1.0, 1.0)
        p.restore()

        for i in range(count):
            u = (i + 0.5) / count  # 0..1 across span
            # Bell envelope peaking around peak_bias_pos with secondary harmonic lobe
            dist = abs(u - peak_bias_pos)
            bell = math.exp(-((dist / 0.24) ** 2)) * 0.92 + 0.24 * math.exp(-(((u - (1.0 - peak_bias_pos * 0.6)) / 0.18) ** 2))
            idx = min(len(lv) - 1, int(abs(u - 0.5) * 2.0 * (len(lv) - 1)))
            audio_e = 0.32 + 0.68 * float(lv[idx])
            fine = 0.72 + 0.28 * abs(math.sin(i * 0.68 + phase * 1.7))
            amp = max(0.0, min(1.0, bell * audio_e * fine))

            bar_h = max(2.2, amp * (h * 0.84))
            bx = x0 + (i + 0.5) * actual_step

            # Color transitions smoothly from glowing amber-gold at peaks to rose-magenta at outer tails
            warm_t = max(0.0, min(1.0, amp * 1.25))
            if warm_t > 0.55:
                k = (warm_t - 0.55) / 0.45
                col_mid = QColor(
                    255,
                    int(120 + 98 * k),
                    int(62 + 38 * k),
                    int(215 + 40 * k),
                )
            else:
                k = warm_t / 0.55
                col_mid = QColor(
                    int(215 + 40 * k),
                    int(52 + 68 * k),
                    int(122 - 60 * k),
                    int(125 + 90 * k),
                )

            if bar_h <= 3.6:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(col_mid)
                p.drawEllipse(QPointF(bx, cy), 1.35, 1.35)
            else:
                vgrad = QLinearGradient(bx, cy - bar_h / 2.0, bx, cy + bar_h / 2.0)
                tip = QColor(col_mid)
                tip.setAlpha(int(col_mid.alpha() * 0.45))
                vgrad.setColorAt(0.0, tip)
                vgrad.setColorAt(0.5, col_mid)
                vgrad.setColorAt(1.0, tip)
                p.setPen(Qt.PenStyle.NoPen)
                bw = 2.3 if amp > 0.35 else 1.8
                bar = QRectF(bx - bw / 2.0, cy - bar_h / 2.0, bw, bar_h)
                p.setBrush(QBrush(vgrad))
                p.drawRoundedRect(bar, bw / 2.0, bw / 2.0)

    if split_center_gap > 0:
        mid_x = rect.center().x()
        left_end = mid_x - split_center_gap / 2.0
        right_start = mid_x + split_center_gap / 2.0
        paint_span(rect.left(), left_end, peak_bias_pos=0.58)
        paint_span(right_start, rect.right(), peak_bias_pos=0.28)
    else:
        paint_span(rect.left(), rect.right(), peak_bias_pos=0.53)

    p.restore()


def draw_nour_visualizer(p, style, w, h, frame, history, theme_key="gold", light_key="amber"):
    """Use Nour's QPainter renderer with the Aural theme and meter frame."""
    if w > 0 and h > 0:
        p.save()
        draw(p, style, w, h, frame, history, theme_key, light_key)
        p.restore()
