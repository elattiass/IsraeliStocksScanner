"""Approved technical-analysis scoring rules."""

from __future__ import annotations

from .models import ScoreBreakdown, TechnicalSnapshot


def score_snapshot(snapshot: TechnicalSnapshot) -> ScoreBreakdown:
    """Score one stock according to the approved five-check method."""

    check_1 = _score_close_vs_ma100(snapshot.close, snapshot.ma100)
    check_2 = _score_close_vs_ma50(snapshot.close, snapshot.ma50)
    check_3 = _score_rsi14(snapshot.rsi14)
    check_4 = _score_volume(snapshot.volume, snapshot.volume_ma20)
    check_5 = _score_close_vs_previous_day(
        snapshot.close,
        snapshot.previous_open,
        snapshot.previous_high,
    )
    final_score = check_1 + check_2 + check_3 + check_4 + check_5

    return ScoreBreakdown(
        check_1=check_1,
        check_2=check_2,
        check_3=check_3,
        check_4=check_4,
        check_5=check_5,
        final_score=final_score,
        status=status_for_score(final_score),
        explanation=build_explanation(check_1, check_2, check_3, check_4, check_5),
    )


def status_for_score(final_score: float) -> str:
    if final_score >= 4.5:
        return "עלתה לרדאר לבדיקה"
    if final_score >= 3.5:
        return "בדיקה משנית"
    return "לא עלתה לרדאר לפי השיטה"


def build_explanation(
    check_1: float,
    check_2: float,
    check_3: float,
    check_4: float,
    check_5: float,
) -> str:
    parts = [
        f"בדיקה 1 MA100: {_label(check_1)}",
        f"בדיקה 2 MA50: {_label(check_2)}",
        f"בדיקה 3 RSI14: {_label(check_3)}",
        f"בדיקה 4 נפח מסחר: {_label(check_4)}",
        f"בדיקה 5 מול יום קודם: {_label(check_5)}",
    ]
    return " | ".join(parts)


def _score_close_vs_ma100(close: float, ma100: float) -> float:
    return 1.0 if close > ma100 else 0.0


def _score_close_vs_ma50(close: float, ma50: float) -> float:
    if close > ma50:
        return 1.0
    if close >= 0.97 * ma50:
        return 0.5
    return 0.0


def _score_rsi14(rsi14: float) -> float:
    if 50 <= rsi14 <= 65:
        return 1.0
    if (45 <= rsi14 < 50) or (65 < rsi14 <= 70):
        return 0.5
    return 0.0


def _score_volume(volume: float, volume_ma20: float) -> float:
    if volume >= 1.2 * volume_ma20:
        return 1.0
    if volume >= volume_ma20 and volume < 1.2 * volume_ma20:
        return 0.5
    return 0.0


def _score_close_vs_previous_day(close: float, previous_open: float, previous_high: float) -> float:
    if close > previous_high:
        return 1.0
    if close > previous_open:
        return 0.5
    return 0.0


def _label(score: float) -> str:
    if score == 1:
        return "עבר"
    if score == 0.5:
        return "חלקי"
    return "לא עבר"
