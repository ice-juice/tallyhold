from datetime import date
from decimal import Decimal
from unittest.mock import patch

from backend.app.models import Asset
from backend.app.schemas import SettingsIn
from backend.app.services.notify import (
    build_renewal_digest,
    notify_upcoming,
    remaining_text,
    resend_renewal_notice,
    reset_sent_state,
)
from backend.app.services.settings_svc import write_settings
from backend.tests.test_renewal import _asset, _session


def test_remaining_text():
    assert remaining_text(7) == "还有 7 天"
    assert remaining_text(0) == "今天到期"
    assert remaining_text(-3) == "已过期 3 天"


def test_renewal_digest_has_fields_spacing_and_summary():
    session = _session()
    first = _asset(
        session,
        nickname="HK-Node",
        ip="1.2.3.4\n5.6.7.8",
        price=Decimal("12.50"),
        cycle_months=1,
        next_renewal=date(2026, 10, 10),
    )
    second = Asset(
        account_id=first.account_id,
        type="vps",
        nickname="US-VPS",
        ip="10.0.0.8",
        price=Decimal("9"),
        currency="USD",
        cycle_months=3,
        next_renewal=date(2026, 10, 6),
        renew_policy="manual",
        pay_method="balance",
        status="active",
    )
    session.add(second)
    session.commit()
    session.refresh(second)
    settings = write_settings(session, SettingsIn())
    digest = build_renewal_digest([second, first], today=date(2026, 10, 3), settings=settings)
    html = digest["html"]
    plain = digest["plain"]
    assert digest["title"] == "续费提醒 · 2026-10-03 · 2 台"
    assert "通知日期：2026-10-03" in plain
    assert "HK-Node" in plain and "US-VPS" in plain
    assert "IP：1.2.3.4 / 5.6.7.8" in plain
    assert "还有 7 天" in plain
    assert "USD 12.50 / 月缴" in plain
    assert "──────────" in plain
    assert "续费资产：2 台" in plain
    assert "合计续费总额" in plain
    assert "USD 21.50" in plain
    assert "<b>HK-Node</b>" in html
    assert "<code>10.0.0.8</code>" in html
    assert "📅" in html and "📊" in html
    assert html.count("┄┄┄┄┄┄┄┄┄┄") >= 2


def test_upcoming_digest_skips_outside_window_and_notifies_daily(tmp_path, monkeypatch):
    monkeypatch.setattr("backend.app.services.notify.SENT_PATH", tmp_path / "sent.json")
    reset_sent_state()
    session = _session()
    asset = _asset(
        session,
        nickname="HK-Node",
        ip="10.0.0.1",
        price=Decimal("9"),
        cycle_months=3,
        next_renewal=date(2026, 10, 10),
        remind_days=None,
    )
    write_settings(
        session,
        SettingsIn(notify_telegram_enabled=True, notify_telegram_chat_id="123"),
    )
    captured = []

    def fake_telegram(chat_id, text, *, parse_mode=None):
        captured.append({"text": text, "parse_mode": parse_mode})
        return {"ok": True}

    with patch("backend.app.services.notify._call_telegram", side_effect=fake_telegram):
        early = notify_upcoming(session, date(2026, 10, 2))
        assert early == []
        assert captured == []

        first = notify_upcoming(session, date(2026, 10, 3))
        assert first[0]["asset_ids"] == [asset.id]
        assert first[0]["count"] == 1
        assert first[0].get("skipped") is not True
        assert captured[0]["parse_mode"] == "HTML"
        body = captured[0]["text"]
        assert "通知日期" in body
        assert "HK-Node" in body
        assert "10.0.0.1" in body
        assert "还有 7 天" in body
        assert "USD 9.00 / 季缴" in body
        assert "续费资产" in body
        assert "合计续费总额" in body

        again = notify_upcoming(session, date(2026, 10, 3))
        assert again[0].get("skipped") is True
        assert len(captured) == 1

        resent = resend_renewal_notice(session, date(2026, 10, 3))
        assert resent["ok"] is True
        assert resent["count"] == 1
        assert resent["skipped"] is False
        assert len(captured) == 2

        next_day = notify_upcoming(session, date(2026, 10, 4))
        assert next_day[0].get("skipped") is not True
        assert len(captured) == 3
        assert "还有 6 天" in captured[2]["text"]
        assert "通知日期：2026-10-04" in captured[2]["text"]
