from datetime import date
from decimal import Decimal

import pytest
from fastapi import HTTPException

from backend.app.models import CardCharge
from backend.app.services.card_stats import (
    bucket_key,
    bucket_label,
    card_stats,
    default_range,
    iter_bucket_keys,
)
from backend.app.services.settings_svc import read_settings
from backend.tests.test_card_schedule import _card, _session, _sub


def _charge(session, card, *, planned, status, amount="10", charged=None, sub_id=None, ccy="USD", rate="1"):
    row = CardCharge(
        subscription_id=sub_id,
        card_id=card.id,
        planned_date=planned,
        amount=Decimal(amount),
        currency=ccy,
        fx_rate=Decimal(rate),
        status=status,
        charged_date=charged,
    )
    session.add(row)
    session.commit()
    session.refresh(row)
    return row


def test_bucket_keys_and_labels():
    assert bucket_key(date(2026, 12, 8), "week") == "2026-W50"
    assert bucket_key(date(2026, 12, 8), "month") == "2026-12"
    assert bucket_key(date(2026, 12, 8), "year") == "2026"
    assert bucket_label("2026-W50", "week") == "2026 年第 50 周"
    assert bucket_label("2026-12", "month") == "2026 年 12 月"
    assert bucket_label("2026", "year") == "2026 年"


def test_iso_week_starts_on_monday():
    assert bucket_key(date(2026, 12, 7), "week") == bucket_key(date(2026, 12, 13), "week")
    assert bucket_key(date(2026, 12, 6), "week") != bucket_key(date(2026, 12, 7), "week")


def test_default_ranges_cover_expected_span():
    start, end = default_range("month", date(2026, 12, 8))
    assert len(iter_bucket_keys(start, end, "month")) == 12
    start, end = default_range("week", date(2026, 12, 8))
    assert len(iter_bucket_keys(start, end, "week")) == 12
    start, end = default_range("year", date(2026, 12, 8))
    assert len(iter_bucket_keys(start, end, "year")) == 5


def test_actual_uses_charged_date_planned_uses_planned_date():
    session = _session()
    card = _card(session)
    _charge(session, card, planned=date(2026, 11, 28), status="paid", amount="30", charged=date(2026, 12, 2))
    _charge(session, card, planned=date(2026, 12, 20), status="pending", amount="12")

    report = card_stats(
        session,
        granularity="month",
        start=date(2026, 11, 1),
        end=date(2026, 12, 31),
        today=date(2026, 12, 8),
    )
    by_key = {b["key"]: b for b in report["buckets"]}
    assert by_key["2026-11"]["actual_base"] == Decimal("0.00")
    assert by_key["2026-12"]["actual_base"] == Decimal("30.00")
    assert by_key["2026-12"]["planned_base"] == Decimal("12.00")
    assert report["totals"]["actual_base"] == Decimal("30.00")
    assert report["totals"]["planned_base"] == Decimal("12.00")


def test_unpaid_and_skipped_are_excluded():
    session = _session()
    card = _card(session)
    _charge(session, card, planned=date(2026, 12, 3), status="unpaid", amount="50")
    _charge(session, card, planned=date(2026, 12, 4), status="skipped", amount="60")
    _charge(session, card, planned=date(2026, 12, 5), status="paid", amount="7", charged=date(2026, 12, 5))

    report = card_stats(
        session, granularity="month", start=date(2026, 12, 1), end=date(2026, 12, 31)
    )
    assert report["totals"]["actual_base"] == Decimal("7.00")
    assert report["totals"]["planned_base"] == Decimal("0.00")
    assert report["totals"]["count"] == 1


def test_basis_filter():
    session = _session()
    card = _card(session)
    _charge(session, card, planned=date(2026, 12, 3), status="paid", amount="10", charged=date(2026, 12, 3))
    _charge(session, card, planned=date(2026, 12, 20), status="pending", amount="20")

    only_actual = card_stats(
        session, granularity="month", start=date(2026, 12, 1), end=date(2026, 12, 31), basis="actual"
    )
    assert only_actual["totals"]["planned_base"] == Decimal("0.00")
    assert only_actual["totals"]["actual_base"] == Decimal("10.00")

    only_planned = card_stats(
        session, granularity="month", start=date(2026, 12, 1), end=date(2026, 12, 31), basis="planned"
    )
    assert only_planned["totals"]["actual_base"] == Decimal("0.00")
    assert only_planned["totals"]["planned_base"] == Decimal("20.00")


def test_totals_aggregate_every_card_and_per_card_rows_carry_alias():
    session = _session()
    first = _card(session, name="信用卡1", alias="流媒体专用", last4="1234")
    second = _card(session, name="信用卡2", alias=None, last4="8842")
    _charge(session, first, planned=date(2026, 12, 2), status="paid", amount="15.49", charged=date(2026, 12, 2))
    _charge(session, second, planned=date(2026, 12, 3), status="paid", amount="29.98", charged=date(2026, 12, 3))

    report = card_stats(
        session, granularity="month", start=date(2026, 12, 1), end=date(2026, 12, 31)
    )
    assert report["totals"]["actual_base"] == Decimal("45.47")
    assert report["card_count"] == 2
    names = {row["display_name"] for row in report["by_card"]}
    assert "信用卡1 · 流媒体专用 ·1234" in names
    assert "信用卡2 ·8842" in names
    bucket = next(b for b in report["buckets"] if b["key"] == "2026-12")
    assert len(bucket["per_card"]) == 2


def test_card_filter_limits_rows():
    session = _session()
    first = _card(session, name="信用卡1")
    second = _card(session, name="信用卡2", alias=None)
    _charge(session, first, planned=date(2026, 12, 2), status="paid", amount="10", charged=date(2026, 12, 2))
    _charge(session, second, planned=date(2026, 12, 2), status="paid", amount="99", charged=date(2026, 12, 2))

    report = card_stats(
        session,
        granularity="month",
        start=date(2026, 12, 1),
        end=date(2026, 12, 31),
        card_id=first.id,
    )
    assert report["totals"]["actual_base"] == Decimal("10.00")
    assert report["card_count"] == 1


def test_frozen_fx_rate_is_used_for_base_amount():
    session = _session()
    card = _card(session)
    _charge(
        session,
        card,
        planned=date(2026, 12, 2),
        status="paid",
        amount="100",
        charged=date(2026, 12, 2),
        ccy="CNY",
        rate="0.14",
    )
    report = card_stats(
        session, granularity="month", start=date(2026, 12, 1), end=date(2026, 12, 31)
    )
    assert report["totals"]["actual_base"] == Decimal("14.00")
    assert report["base_currency"] == read_settings(session).base_currency


def test_subscription_and_merchant_breakdown():
    session = _session()
    card = _card(session)
    sub = _sub(session, card, name="Netflix", merchant="NETFLIX.COM")
    _charge(session, card, planned=date(2026, 12, 2), status="paid", amount="15.49", charged=date(2026, 12, 2), sub_id=sub.id)
    _charge(session, card, planned=date(2026, 12, 9), status="paid", amount="15.49", charged=date(2026, 12, 9), sub_id=sub.id)

    report = card_stats(
        session, granularity="week", start=date(2026, 11, 30), end=date(2026, 12, 13)
    )
    assert report["by_subscription"][0]["name"] == "Netflix"
    assert report["by_subscription"][0]["actual_base"] == Decimal("30.98")
    assert report["by_merchant"][0]["merchant"] == "NETFLIX.COM"
    assert len(report["buckets"]) == 2
    assert all(b["total_base"] == Decimal("15.49") for b in report["buckets"])


def test_peak_and_average_ignore_empty_buckets():
    session = _session()
    card = _card(session)
    _charge(session, card, planned=date(2026, 10, 2), status="paid", amount="10", charged=date(2026, 10, 2))
    _charge(session, card, planned=date(2026, 12, 2), status="paid", amount="30", charged=date(2026, 12, 2))

    report = card_stats(
        session, granularity="month", start=date(2026, 10, 1), end=date(2026, 12, 31)
    )
    assert len(report["buckets"]) == 3
    assert report["peak"]["key"] == "2026-12"
    assert report["peak"]["total_base"] == Decimal("30.00")
    assert report["average_base"] == Decimal("20.00")


def test_bad_arguments_are_rejected():
    session = _session()
    with pytest.raises(HTTPException):
        card_stats(session, granularity="daily")
    with pytest.raises(HTTPException):
        card_stats(session, basis="guess")
    with pytest.raises(HTTPException):
        card_stats(session, start=date(2026, 12, 31), end=date(2026, 12, 1))


def test_default_range_includes_future_periods_for_planned_basis():
    for granularity in ("week", "month", "year"):
        start, end = default_range(granularity, date(2026, 12, 8))
        assert start <= date(2026, 12, 8) <= end
        assert end > date(2026, 12, 8), granularity


def test_planned_charges_show_up_with_default_range():
    session = _session()
    card = _card(session)
    sub = _sub(session, card, next_charge=date(2027, 1, 8))
    _charge(session, card, planned=date(2027, 1, 8), status="pending", amount="15.49", sub_id=sub.id)

    report = card_stats(session, granularity="month", today=date(2026, 12, 8))
    assert report["totals"]["planned_base"] == Decimal("15.49")
    assert any(b["key"] == "2027-01" for b in report["buckets"])
