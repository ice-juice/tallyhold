from datetime import date
from decimal import Decimal
from unittest.mock import patch

from sqlmodel import select

from backend.app.models import Account, Asset, Bill, NotifyLog, Provider
from backend.app.schemas import SettingsIn
from backend.app.services.notify import _read_sent_store, notify_upcoming, resend_renewal_notice, reset_sent_state
from backend.app.services.renewal import renew_asset, run_auto_renewals
from backend.app.services.settings_svc import write_settings
from backend.tests.test_renewal import _asset, _session


def _enable_telegram(session):
    write_settings(
        session,
        SettingsIn(notify_telegram_enabled=True, notify_telegram_chat_id="123"),
    )


def _add(session, account_id, **kwargs) -> Asset:
    defaults = dict(
        account_id=account_id,
        type="vps",
        nickname="机器",
        price=Decimal("9"),
        currency="USD",
        cycle_months=1,
        next_renewal=date(2026, 10, 8),
        renew_policy="manual",
        pay_method="external",
        status="active",
    )
    defaults.update(kwargs)
    asset = Asset(**defaults)
    session.add(asset)
    session.commit()
    session.refresh(asset)
    return asset


def test_resend_ignores_daily_dedupe_and_respects_filters(tmp_path, monkeypatch):
    monkeypatch.setattr("backend.app.services.notify.SENT_PATH", tmp_path / "sent.json")
    reset_sent_state()
    session = _session()
    today = date(2026, 10, 3)
    primary = _asset(
        session,
        nickname="MatchNode",
        ip="203.0.113.10",
        price=Decimal("12.50"),
        cycle_months=1,
        next_renewal=date(2026, 10, 8),
        remind_days=None,
        pay_method="external",
    )
    account = session.get(Account, primary.account_id)
    _add(session, primary.account_id, nickname="OtherNode", ip="198.51.100.2")
    _add(session, primary.account_id, nickname="MatchFar", next_renewal=date(2026, 10, 20))
    _add(session, primary.account_id, nickname="MatchSoon", remind_days=1)
    _add(session, primary.account_id, nickname="MatchArch", status="archived")
    _add(session, primary.account_id, nickname="MatchExp", status="expired")
    other_provider = Provider(name="另一平台")
    session.add(other_provider)
    session.commit()
    session.refresh(other_provider)
    other_account = Account(
        provider_id=other_provider.id,
        name="另一账户",
        currency="USD",
        balance=Decimal("100"),
        low_balance_threshold=Decimal("0"),
    )
    session.add(other_account)
    session.commit()
    session.refresh(other_account)
    beta = _add(session, other_account.id, nickname="BetaNode", ip="192.0.2.8")
    _enable_telegram(session)
    captured: list[str] = []

    def fake_telegram(chat_id, text, *, parse_mode=None):
        captured.append(text)
        return {"ok": True}

    with patch("backend.app.services.notify._call_telegram", side_effect=fake_telegram):
        first = notify_upcoming(session, today)
        assert first and first[0].get("skipped") is not True
        assert "upcoming:digest" in _read_sent_store().get(today.isoformat(), [])

        filtered = resend_renewal_notice(session, today, q="Match")
        assert filtered["ok"] is True
        assert filtered["skipped"] is False
        assert filtered["sent"] == 1
        assert filtered["failed"] == 0
        assert filtered["asset_ids"] == [primary.id]
        assert filtered["message"] == "已补发 1 条，失败 0 条"
        assert len(captured) == 2
        body = captured[-1]
        assert "MatchNode" in body
        assert "OtherNode" not in body
        assert "MatchFar" not in body
        assert "MatchSoon" not in body
        assert "MatchArch" not in body
        assert "MatchExp" not in body
        assert "BetaNode" not in body

        by_provider = resend_renewal_notice(session, today, provider_id=other_provider.id)
        assert by_provider["sent"] == 1
        assert by_provider["failed"] == 0
        assert by_provider["asset_ids"] == [beta.id]
        assert "BetaNode" in captured[-1]
        assert "MatchNode" not in captured[-1]

        by_account = resend_renewal_notice(session, today, account_id=account.id, status="active", asset_type="vps")
        assert primary.id in by_account["asset_ids"]
        assert beta.id not in by_account["asset_ids"]
        assert "MatchArch" not in captured[-1]

        none = resend_renewal_notice(session, today, status="archived")
        assert none["reason"] == "none"
        assert none["sent"] == 0
        assert none["failed"] == 0
        assert none["message"] == "没有需要补发的资产"
        assert len(captured) == 4


def test_resend_reports_channel_failure(tmp_path, monkeypatch):
    monkeypatch.setattr("backend.app.services.notify.SENT_PATH", tmp_path / "sent.json")
    reset_sent_state()
    session = _session()
    _asset(
        session,
        nickname="DueNode",
        next_renewal=date(2026, 10, 8),
        pay_method="external",
    )
    _enable_telegram(session)

    def fake_telegram(chat_id, text, *, parse_mode=None):
        return {"ok": False, "error": "mock down"}

    with patch("backend.app.services.notify._call_telegram", side_effect=fake_telegram):
        result = resend_renewal_notice(session, date(2026, 10, 3))
    assert result["ok"] is False
    assert result["sent"] == 0
    assert result["failed"] == 1
    assert "已补发 0 条，失败 1 条" in result["message"]
    assert "mock down" in result["message"]


def test_renew_success_sends_renewed_notice_even_same_day(tmp_path, monkeypatch):
    monkeypatch.setattr("backend.app.services.notify.SENT_PATH", tmp_path / "sent.json")
    reset_sent_state()
    session = _session()
    asset = _asset(
        session,
        nickname="HK-Node",
        ip="203.0.113.10\n203.0.113.11",
        price=Decimal("12.50"),
        cycle_months=1,
        next_renewal=date(2026, 10, 15),
        pay_method="external",
    )
    _enable_telegram(session)
    captured: list[str] = []

    def fake_telegram(chat_id, text, *, parse_mode=None):
        captured.append(text)
        return {"ok": True}

    with patch("backend.app.services.notify._call_telegram", side_effect=fake_telegram):
        result = renew_asset(session, asset, cycles=1, amount=Decimal("12.50"), pay_method="external")
        assert result["ok"] is True
        assert "notice_message" not in result
        session.refresh(asset)
        assert asset.next_renewal == date(2026, 11, 15)
        assert len(captured) == 1
        text = captured[0]
        assert "已续费" in text
        assert "HK-Node" in text
        assert "203.0.113.10 / 203.0.113.11" in text
        assert "USD 12.50" in text
        assert "2026-11-15" in text
        logs = session.exec(select(NotifyLog).where(NotifyLog.kind == "renewed")).all()
        assert len(logs) == 1
        assert logs[0].ok is True
        assert logs[0].channel == "telegram"
        assert "HK-Node" in (logs[0].body or "")

        again = renew_asset(session, asset, cycles=1, pay_method="external")
        assert again["ok"] is True
        assert "notice_message" not in again
        assert len(captured) == 2
        assert "2026-12-15" in captured[-1]

        blank = _add(
            session,
            asset.account_id,
            nickname="NoIP",
            ip=None,
            price=Decimal("8"),
            next_renewal=date(2026, 10, 15),
        )
        third = renew_asset(session, blank, cycles=1, pay_method="external")
        assert third["ok"] is True
        assert len(captured) == 3
        assert "NoIP" in captured[-1]
        assert "🌐 IP" not in captured[-1]
        assert "USD 8.00" in captured[-1]


def test_renew_notice_failure_does_not_fail_renewal(tmp_path, monkeypatch):
    monkeypatch.setattr("backend.app.services.notify.SENT_PATH", tmp_path / "sent.json")
    reset_sent_state()
    session = _session()
    asset = _asset(
        session,
        nickname="HK-Node",
        ip="203.0.113.10",
        price=Decimal("10"),
        cycle_months=1,
        next_renewal=date(2026, 10, 15),
        pay_method="external",
    )
    _enable_telegram(session)
    due = asset.next_renewal

    def fake_telegram(chat_id, text, *, parse_mode=None):
        return {"ok": False, "error": "mock down"}

    with patch("backend.app.services.notify._call_telegram", side_effect=fake_telegram):
        result = renew_asset(session, asset, cycles=1, pay_method="external")
    assert result["ok"] is True
    assert "续费已成功，但已续费通知发送失败" in result["notice_message"]
    assert "mock down" in result["notice_message"]
    session.refresh(asset)
    assert asset.next_renewal == date(2026, 11, 15)
    assert asset.next_renewal != due
    assert session.exec(select(Bill)).all()
    logs = session.exec(select(NotifyLog).where(NotifyLog.kind == "renewed")).all()
    assert len(logs) == 1
    assert logs[0].ok is False


def test_renew_notice_exception_does_not_fail_renewal(tmp_path, monkeypatch):
    monkeypatch.setattr("backend.app.services.notify.SENT_PATH", tmp_path / "sent.json")
    reset_sent_state()
    session = _session()
    asset = _asset(
        session,
        nickname="HK-Node",
        price=Decimal("10"),
        cycle_months=1,
        next_renewal=date(2026, 10, 15),
        pay_method="external",
    )
    _enable_telegram(session)

    with patch("backend.app.services.notify.notify_renewed", side_effect=RuntimeError("boom")):
        result = renew_asset(session, asset, cycles=1, pay_method="external")
    assert result["ok"] is True
    assert result["notice_message"] == "续费已成功，但已续费通知发送失败"
    session.refresh(asset)
    assert asset.next_renewal == date(2026, 11, 15)
    assert session.exec(select(Bill)).all()


def test_auto_renew_success_notifies_and_insufficient_does_not(tmp_path, monkeypatch):
    monkeypatch.setattr("backend.app.services.notify.SENT_PATH", tmp_path / "sent.json")
    reset_sent_state()
    session = _session()
    rich = _asset(
        session,
        nickname="RichNode",
        ip="203.0.113.20",
        balance=Decimal("100"),
        price=Decimal("10"),
        cycle_months=1,
        next_renewal=date(2026, 9, 1),
        renew_policy="auto",
        pay_method="balance",
    )
    poor_provider = Provider(name="余额不足平台")
    session.add(poor_provider)
    session.commit()
    session.refresh(poor_provider)
    poor_account = Account(
        provider_id=poor_provider.id,
        name="低余额账户",
        currency="USD",
        balance=Decimal("3"),
        low_balance_threshold=Decimal("0"),
    )
    session.add(poor_account)
    session.commit()
    session.refresh(poor_account)
    poor = _add(
        session,
        poor_account.id,
        nickname="PoorNode",
        price=Decimal("10"),
        next_renewal=date(2026, 9, 1),
        renew_policy="auto",
        pay_method="balance",
    )
    poor_due = poor.next_renewal
    _enable_telegram(session)
    captured: list[str] = []

    def fake_telegram(chat_id, text, *, parse_mode=None):
        captured.append(text)
        return {"ok": True}

    with patch("backend.app.services.notify._call_telegram", side_effect=fake_telegram):
        results = run_auto_renewals(session, today=date(2026, 9, 28))
    session.refresh(rich)
    session.refresh(poor)
    assert rich.next_renewal > date(2026, 9, 28)
    assert poor.next_renewal == poor_due
    assert any(item["ok"] and item["asset_id"] == rich.id for item in results)
    assert any(not item["ok"] and item["asset_id"] == poor.id for item in results)
    assert captured
    assert all("已续费" in text and "RichNode" in text for text in captured)
    assert all("PoorNode" not in text for text in captured)
    assert "203.0.113.20" in captured[0]
    assert "USD 10.00" in captured[0]
    assert str(rich.next_renewal) in captured[-1]
    assert not any(item.get("notice_message") for item in results if item["asset_id"] == rich.id)
