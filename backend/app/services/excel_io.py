from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from sqlmodel import Session, select

from backend.app.models import Account, Asset, BalanceTxn, Bill, Provider
from backend.app.services.billing import (
    cycle_label,
    map_cycle_months,
    parse_billing_cycle,
    prepare_asset_payload,
)
from backend.app.services.finance import money, to_base
from backend.app.services.settings_svc import rates_decimal, read_settings

ACCOUNT_HEADERS = [
    "平台名称",
    "官网",
    "平台备注",
    "账户名称",
    "登录标识",
    "账户币种",
    "当前余额",
    "余额预警阈值",
    "账户备注",
]
ASSET_HEADERS = [
    "平台名称",
    "账户名称",
    "类型",
    "服务编号",
    "昵称",
    "产品名",
    "套餐",
    "地区",
    "IP",
    "主机名",
    "配置",
    "网络带宽",
    "带宽流量",
    "价格",
    "币种",
    "缴费周期",
    "周期月数",
    "计费起始日",
    "下次续费日",
    "续费策略",
    "付款方式",
    "提醒天数",
    "状态",
    "备注",
]

TYPE_IN = {
    "dedicated": "dedicated",
    "独立服务器": "dedicated",
    "vps": "vps",
    "VPS": "vps",
    "other": "other",
    "其他": "other",
}
TYPE_OUT = {"dedicated": "独立服务器", "vps": "VPS", "other": "其他"}
POLICY_IN = {
    "manual": "manual",
    "手动": "manual",
    "auto": "auto",
    "自动": "auto",
    "stop": "stop",
    "不续费": "stop",
}
POLICY_OUT = {"manual": "手动", "auto": "自动", "stop": "不续费"}
PAY_IN = {"balance": "balance", "余额": "balance", "external": "external", "外部": "external"}
PAY_OUT = {"balance": "余额", "external": "外部"}
STATUS_IN = {
    "active": "active",
    "在役": "active",
    "expired": "expired",
    "过期": "expired",
    "archived": "archived",
    "已归档": "archived",
}
STATUS_OUT = {"active": "在役", "expired": "过期", "archived": "已归档"}

PASSWORD_HEADERS = {"密码", "password", "root密码", "登录密码", "口令"}


def _style_header(ws) -> None:
    fill = PatternFill("solid", fgColor="1F4E79")
    font = Font(color="FFFFFF", bold=True)
    for cell in ws[1]:
        cell.fill = fill
        cell.font = font
        cell.alignment = Alignment(wrap_text=True)


def build_template() -> bytes:
    wb = Workbook()
    guide = wb.active
    guide.title = "填写说明"
    lines = [
        ["TallyHold — Excel 导入模板"],
        ["1. 请填写「平台账户」与「资产」两张表，列名请保持中文原样。"],
        ["2. 平台名称 + 账户名称用于匹配；不存在则自动创建账户（币种缺省 USD，余额缺省 0）。"],
        ["3. 同一账户下相同「服务编号」可选择跳过或更新；服务编号为空则始终新增。"],
        ["4. 日期格式：YYYY-MM-DD，例如 2026-10-01。"],
        ["5. 类型：独立服务器 / VPS / 其他，或 dedicated / vps / other。"],
        ["6. 续费策略：手动 / 自动 / 不续费；付款方式：余额 / 外部。"],
        ["7. 状态：在役 / 过期 / 已归档。缴费周期请填：周缴 / 月缴 / 季缴 / 年缴。旧表可用周期月数 1/3/12 映射；其他月数请改填缴费周期。到期日可由计费起始日 + 一个周期自动计算。"],
        ["8. 不要填写任何密码。本模板不含密码列，导入也会忽略密码列。"],
        ["9. 导入前会先预览校验，确认无误后再写入。"],
    ]
    for i, row in enumerate(lines, 1):
        guide.append(row)
        guide.cell(i, 1).alignment = Alignment(wrap_text=True)
    guide.column_dimensions["A"].width = 90
    guide["A1"].font = Font(bold=True, size=14)

    acc = wb.create_sheet("平台账户")
    acc.append(ACCOUNT_HEADERS)
    _style_header(acc)
    acc.append(["独立服务器商", "", "", "默认账户", "", "USD", 0, 0, "示例，可删"])
    for col in acc.columns:
        acc.column_dimensions[col[0].column_letter].width = 16

    ast = wb.create_sheet("资产")
    ast.append(ASSET_HEADERS)
    _style_header(ast)
    ast.append(
        [
            "独立服务器商",
            "默认账户",
            "独立服务器",
            "DEMO-1",
            "示例机器",
            "Instant Dedicated",
            "",
            "",
            "1.2.3.4",
            "",
            "示例配置",
            "100Mbps",
            "1TB",
            40,
            "USD",
            "月缴",
            1,
            "2026-09-01",
            "2026-10-01",
            "手动",
            "外部",
            "",
            "在役",
            "",
        ]
    )
    for col in ast.columns:
        ast.column_dimensions[col[0].column_letter].width = 14
    ast.column_dimensions["I"].width = 22

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _cell(row: dict, *names: str) -> str:
    for name in names:
        if name in row and row[name] is not None:
            return str(row[name]).strip()
    return ""


def _sheet_rows(ws) -> tuple[list[str], list[dict]]:
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return [], []
    headers = [str(h).strip() if h is not None else "" for h in rows[0]]
    out = []
    for idx, raw in enumerate(rows[1:], start=2):
        if all(v is None or str(v).strip() == "" for v in raw):
            continue
        item = {headers[i]: raw[i] if i < len(raw) else None for i in range(len(headers))}
        item["_row"] = idx
        out.append(item)
    return headers, out


def _parse_date(value) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip().replace("/", "-")
    return date.fromisoformat(text[:10])


def _parse_decimal(value, default="0") -> Decimal:
    if value is None or value == "":
        return Decimal(default)
    return money(value)


def preview_workbook(session: Session, content: bytes) -> dict:
    wb = load_workbook(BytesIO(content), data_only=True)
    errors: list[str] = []
    if "平台账户" not in wb.sheetnames and "资产" not in wb.sheetnames:
        return {"ok": False, "errors": ["缺少「平台账户」或「资产」工作表"], "accounts": [], "assets": []}

    acc_headers, acc_rows = _sheet_rows(wb["平台账户"]) if "平台账户" in wb.sheetnames else ([], [])
    ast_headers, ast_rows = _sheet_rows(wb["资产"]) if "资产" in wb.sheetnames else ([], [])

    for headers in (acc_headers, ast_headers):
        for h in headers:
            if h.lower() in PASSWORD_HEADERS or h in PASSWORD_HEADERS:
                errors.append(f"检测到凭据列「{h}」，导入将忽略该列")

    providers = {p.name: p for p in session.exec(select(Provider)).all()}
    accounts = session.exec(select(Account)).all()
    account_map: dict[tuple[str, str], Account] = {}
    for a in accounts:
        p = session.get(Provider, a.provider_id)
        if p:
            account_map[(p.name, a.name)] = a

    acc_preview = []
    pending_accounts: set[tuple[str, str]] = set()
    for row in acc_rows:
        pname = _cell(row, "平台名称")
        aname = _cell(row, "账户名称")
        line = {"row": row["_row"], "provider": pname, "account": aname, "action": "", "errors": []}
        if not pname or not aname:
            line["errors"].append("平台名称与账户名称必填")
        else:
            if pname not in providers:
                line["action"] = "创建平台与账户"
            elif (pname, aname) not in account_map:
                line["action"] = "创建账户"
            else:
                line["action"] = "已存在（更新余额等字段）"
            pending_accounts.add((pname, aname))
        acc_preview.append(line)

    assets = session.exec(select(Asset)).all()
    asset_index: dict[tuple[int, str], Asset] = {}
    for asset in assets:
        if asset.service_id:
            asset_index[(asset.account_id, asset.service_id)] = asset

    ast_preview = []
    for row in ast_rows:
        pname = _cell(row, "平台名称")
        aname = _cell(row, "账户名称")
        sid = _cell(row, "服务编号")
        nick = _cell(row, "昵称")
        line = {
            "row": row["_row"],
            "provider": pname,
            "account": aname,
            "service_id": sid,
            "nickname": nick,
            "action": "",
            "errors": [],
        }
        if not pname or not aname:
            line["errors"].append("平台名称与账户名称必填")
        if not nick:
            line["errors"].append("昵称必填")
        try:
            price = _parse_decimal(row.get("价格"), "0")
            if price < 0:
                line["errors"].append("价格不能为负")
        except Exception:
            line["errors"].append("价格无效")
            price = Decimal("0")
        parsed_cycle = parse_billing_cycle(row.get("缴费周期"))
        cycle_months = None
        raw_months = row.get("周期月数")
        if raw_months not in (None, ""):
            try:
                cycle_months = int(raw_months)
                if cycle_months < 1:
                    line["errors"].append("周期月数必须 ≥ 1")
                    cycle_months = None
            except Exception:
                line["errors"].append("周期月数无效")
        if parsed_cycle is None:
            if cycle_months in (1, 3, 12):
                parsed_cycle = map_cycle_months(cycle_months)
            elif cycle_months:
                line["errors"].append("请填写缴费周期：周缴 / 月缴 / 季缴 / 年缴")
            else:
                parsed_cycle = "monthly"
        try:
            start = _parse_date(row.get("计费起始日"))
        except Exception:
            start = None
            line["errors"].append("计费起始日格式应为 YYYY-MM-DD")
        try:
            nd = _parse_date(row.get("下次续费日"))
        except Exception:
            nd = None
            line["errors"].append("下次续费日格式应为 YYYY-MM-DD")
        if nd is None and start is None:
            line["errors"].append("计费起始日或下次续费日至少填一项")
        typ = TYPE_IN.get(_cell(row, "类型"), None)
        if _cell(row, "类型") and typ is None:
            line["errors"].append("类型无效")
        if pname and aname:
            exists_acc = (pname, aname) in account_map or (pname, aname) in pending_accounts
            if not exists_acc:
                line["action"] = "将先创建平台/账户，再新增资产"
            elif sid and (pname, aname) in account_map:
                acc = account_map[(pname, aname)]
                if (acc.id, sid) in asset_index:
                    line["action"] = "同服务编号：按导入模式跳过或更新"
                else:
                    line["action"] = "新增资产"
            else:
                line["action"] = "新增资产"
        ast_preview.append(line)

    has_block = any(x["errors"] for x in acc_preview + ast_preview)
    return {
        "ok": not has_block,
        "errors": errors,
        "accounts": acc_preview,
        "assets": ast_preview,
    }


def import_workbook(session: Session, content: bytes, mode: str = "skip") -> dict:
    preview = preview_workbook(session, content)
    if not preview["ok"]:
        return {"ok": False, "preview": preview, "created": {}, "updated": 0}

    wb = load_workbook(BytesIO(content), data_only=True)
    _, acc_rows = _sheet_rows(wb["平台账户"]) if "平台账户" in wb.sheetnames else ([], [])
    _, ast_rows = _sheet_rows(wb["资产"]) if "资产" in wb.sheetnames else ([], [])

    created = {"providers": 0, "accounts": 0, "assets": 0}
    updated = 0
    skipped = 0

    def get_or_create_account(pname: str, aname: str, extra: dict | None = None) -> Account:
        nonlocal created
        provider = session.exec(select(Provider).where(Provider.name == pname)).first()
        if provider is None:
            provider = Provider(name=pname)
            if extra:
                provider.website = extra.get("website") or None
                provider.notes = extra.get("provider_notes") or None
            session.add(provider)
            session.flush()
            created["providers"] += 1
        elif extra:
            if extra.get("website"):
                provider.website = extra["website"]
            if extra.get("provider_notes"):
                provider.notes = extra["provider_notes"]
            session.add(provider)
        account = session.exec(
            select(Account).where(Account.provider_id == provider.id, Account.name == aname)
        ).first()
        if account is None:
            account = Account(
                provider_id=provider.id,
                name=aname,
                login_id=(extra or {}).get("login_id") or None,
                currency=(extra or {}).get("currency") or "USD",
                balance=_parse_decimal((extra or {}).get("balance"), "0"),
                low_balance_threshold=_parse_decimal((extra or {}).get("threshold"), "0"),
                notes=(extra or {}).get("notes") or None,
            )
            session.add(account)
            session.flush()
            created["accounts"] += 1
        elif extra:
            if extra.get("login_id"):
                account.login_id = extra["login_id"]
            if extra.get("currency"):
                account.currency = extra["currency"]
            if extra.get("balance") not in (None, ""):
                account.balance = _parse_decimal(extra.get("balance"), str(account.balance))
            if extra.get("threshold") not in (None, ""):
                account.low_balance_threshold = _parse_decimal(extra.get("threshold"), "0")
            if extra.get("notes"):
                account.notes = extra["notes"]
            session.add(account)
        return account

    for row in acc_rows:
        get_or_create_account(
            _cell(row, "平台名称"),
            _cell(row, "账户名称"),
            {
                "website": _cell(row, "官网"),
                "provider_notes": _cell(row, "平台备注"),
                "login_id": _cell(row, "登录标识"),
                "currency": _cell(row, "账户币种") or "USD",
                "balance": row.get("当前余额"),
                "threshold": row.get("余额预警阈值"),
                "notes": _cell(row, "账户备注"),
            },
        )

    for row in ast_rows:
        acc = get_or_create_account(_cell(row, "平台名称"), _cell(row, "账户名称"))
        sid = _cell(row, "服务编号") or None
        existing = None
        if sid:
            existing = session.exec(
                select(Asset).where(Asset.account_id == acc.id, Asset.service_id == sid)
            ).first()
        payload = dict(
            account_id=acc.id,
            type=TYPE_IN.get(_cell(row, "类型"), "other"),
            service_id=sid,
            nickname=_cell(row, "昵称"),
            product_name=_cell(row, "产品名") or None,
            plan_name=_cell(row, "套餐") or None,
            region=_cell(row, "地区") or None,
            ip=_cell(row, "IP") or None,
            hostname=_cell(row, "主机名") or None,
            spec=_cell(row, "配置") or None,
            bandwidth=_cell(row, "网络带宽") or None,
            traffic_quota=_cell(row, "带宽流量", "流量配额") or None,
            price=_parse_decimal(row.get("价格"), "0"),
            currency=_cell(row, "币种") or "USD",
            billing_cycle=parse_billing_cycle(row.get("缴费周期")),
            cycle_months=int(row.get("周期月数") or 1) if row.get("周期月数") not in (None, "") else None,
            billing_start=_parse_date(row.get("计费起始日")),
            next_renewal=_parse_date(row.get("下次续费日")),
            renew_policy=POLICY_IN.get(_cell(row, "续费策略"), "manual"),
            pay_method=PAY_IN.get(_cell(row, "付款方式"), "external"),
            remind_days=int(row["提醒天数"]) if row.get("提醒天数") not in (None, "") else None,
            status=STATUS_IN.get(_cell(row, "状态"), "active"),
            notes=_cell(row, "备注") or None,
        )
        payload = prepare_asset_payload(payload)
        if existing:
            if mode == "update":
                for k, v in payload.items():
                    setattr(existing, k, v)
                existing.updated_at = datetime.now()
                session.add(existing)
                updated += 1
            else:
                skipped += 1
        else:
            session.add(Asset(**payload))
            created["assets"] += 1

    session.commit()
    return {"ok": True, "created": created, "updated": updated, "skipped": skipped, "preview": preview}


def export_assets(session: Session) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "资产清单"
    ws.append(ASSET_HEADERS)
    _style_header(ws)
    rows = session.exec(select(Asset)).all()
    for asset in rows:
        acc = session.get(Account, asset.account_id)
        prov = session.get(Provider, acc.provider_id) if acc else None
        ws.append(
            [
                prov.name if prov else "",
                acc.name if acc else "",
                TYPE_OUT.get(asset.type, asset.type),
                asset.service_id or "",
                asset.nickname,
                asset.product_name or "",
                asset.plan_name or "",
                asset.region or "",
                asset.ip or "",
                asset.hostname or "",
                asset.spec or "",
                asset.bandwidth or "",
                asset.traffic_quota or "",
                float(asset.price),
                asset.currency,
                cycle_label(getattr(asset, "billing_cycle", None) or map_cycle_months(asset.cycle_months)),
                asset.cycle_months,
                asset.billing_start.isoformat() if asset.billing_start else "",
                asset.next_renewal.isoformat(),
                POLICY_OUT.get(asset.renew_policy, asset.renew_policy),
                PAY_OUT.get(asset.pay_method, asset.pay_method),
                asset.remind_days if asset.remind_days is not None else "",
                STATUS_OUT.get(asset.status, asset.status),
                asset.notes or "",
            ]
        )
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export_bills(session: Session, year: int | None = None, month: int | None = None) -> bytes:
    settings = read_settings(session)
    rates = rates_decimal(settings)
    q = select(Bill)
    bills = session.exec(q).all()
    if year and month:
        bills = [b for b in bills if b.date.year == year and b.date.month == month]
    elif year:
        bills = [b for b in bills if b.date.year == year]

    wb = Workbook()
    detail = wb.active
    detail.title = "账单明细"
    detail.append(
        ["日期", "平台", "账户", "资产", "类别", "金额", "币种", "汇率", "折本位币", "付款方式", "备注"]
    )
    _style_header(detail)
    summary: dict[tuple[str, str], Decimal] = {}
    for bill in sorted(bills, key=lambda x: x.date):
        acc = session.get(Account, bill.account_id)
        prov = session.get(Provider, acc.provider_id) if acc else None
        asset = session.get(Asset, bill.asset_id) if bill.asset_id else None
        base_amt = money(bill.amount * bill.fx_rate) if bill.fx_rate else to_base(
            bill.amount, bill.currency, rates, settings.base_currency
        )
        key = (prov.name if prov else "", acc.name if acc else "")
        summary[key] = summary.get(key, Decimal("0")) + base_amt
        detail.append(
            [
                bill.date.isoformat(),
                key[0],
                key[1],
                asset.nickname if asset else "",
                bill.category,
                float(bill.amount),
                bill.currency,
                float(bill.fx_rate),
                float(base_amt),
                PAY_OUT.get(bill.pay_method, bill.pay_method),
                bill.notes or "",
            ]
        )

    sum_ws = wb.create_sheet("汇总")
    sum_ws.append(["平台", "账户", f"支出合计（{settings.base_currency}）"])
    _style_header(sum_ws)
    for (pn, an), total in sorted(summary.items()):
        sum_ws.append([pn, an, float(total)])
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export_txns(session: Session) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "余额流水"
    ws.append(["日期", "平台", "账户", "类型", "金额", "余额快照", "账单ID", "备注"])
    _style_header(ws)
    txns = session.exec(select(BalanceTxn)).all()
    for txn in sorted(txns, key=lambda x: (x.date, x.id or 0)):
        acc = session.get(Account, txn.account_id)
        prov = session.get(Provider, acc.provider_id) if acc else None
        ws.append(
            [
                txn.date.isoformat(),
                prov.name if prov else "",
                acc.name if acc else "",
                txn.type,
                float(txn.amount),
                float(txn.balance_after),
                txn.bill_id or "",
                txn.notes or "",
            ]
        )
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


KIND_OUT = {"recharge": "余额充值", "new_order": "购买新增", "renewal": "续费", "other": "其他"}
CHANNEL_OUT = {
    "alipay": "支付宝",
    "wechat": "微信",
    "bank": "银行转账",
    "card": "银行卡/信用卡",
    "paypal": "PayPal",
    "usdt": "USDT",
    "other": "其他",
}
TYPE_LABEL = {"dedicated": "独立服务器", "vps": "VPS", "other": "其他"}


def export_cash_report(session: Session, year: int, month: int) -> bytes:
    from backend.app.services.reports import cash_report

    data = cash_report(session, year, month)
    wb = Workbook()
    ws = wb.active
    ws.title = "实付交易"
    ws.append(
        ["日期", "类型", "标题", "平台", "账户", "资产", "金额", "币种", "折本位币", "缴费账户", "缴费平台", "交易号", "凭证数", "备注"]
    )
    _style_header(ws)
    for r in data["items"]:
        ws.append(
            [
                r["paid_date"],
                KIND_OUT.get(r["kind"], r["kind"]),
                r["title"] or "",
                r["provider_name"] or "",
                r["account_name"] or "",
                r["asset_nickname"] or "",
                float(r["amount"]),
                r["currency"],
                float(r["amount_base"]),
                r.get("pay_account_name") or CHANNEL_OUT.get(r["channel"], r["channel"]),
                r.get("pay_account_platform") or "",
                r["reference"] or "",
                r["file_count"],
                r["notes"] or "",
            ]
        )
    sum_ws = wb.create_sheet("汇总")
    sum_ws.append(["口径", "金额"])
    _style_header(sum_ws)
    sum_ws.append(["实付合计", float(data["total_base"])])
    for row in data["by_kind"]:
        sum_ws.append([KIND_OUT.get(row["kind"], row["kind"]), float(row["amount_base"])])
    acc = wb.create_sheet("按账户")
    acc.append(["平台", "账户", "实付合计"])
    _style_header(acc)
    for row in data["by_account"]:
        acc.append([row["provider_name"], row["account_name"], float(row["amount_base"])])
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export_accrual_report(session: Session, year: int, month: int) -> bytes:
    from backend.app.services.reports import accrual_report

    data = accrual_report(session, year, month)
    wb = Workbook()
    ws = wb.active
    ws.title = "资产月费"
    ws.append(["平台", "账户", "资产", "类型", "周期价格", "币种", "缴费周期", "本月费用", "折本位币", "状态"])
    _style_header(ws)
    for r in data["items"]:
        ws.append(
            [
                r["provider_name"] or "",
                r["account_name"] or "",
                r["nickname"],
                TYPE_LABEL.get(r["type"], r["type"]),
                float(r["price"]),
                r["currency"],
                r.get("billing_cycle_label") or cycle_label(r.get("billing_cycle")),
                float(r["monthly_cost"]),
                float(r["monthly_cost_base"]),
                r["status"],
            ]
        )
    sum_ws = wb.create_sheet("汇总")
    sum_ws.append(["平台", "账户", "本月费用合计"])
    _style_header(sum_ws)
    for row in data["by_account"]:
        sum_ws.append([row["provider_name"], row["account_name"], float(row["amount_base"])])
    sum_ws.append(["", "全部", float(data["total_base"])])
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export_reconcile_report(session: Session, year: int, month: int) -> bytes:
    from backend.app.services.reports import reconcile_report

    data = reconcile_report(session, year, month)
    wb = Workbook()
    cmp = wb.active
    cmp.title = "合并对照"
    cmp.append(["平台", "账户", "实付（现金）", "资产月费（摊销）", "差额（实付-月费）"])
    _style_header(cmp)
    for row in data["by_account"]:
        cmp.append(
            [
                row["provider_name"],
                row["account_name"],
                float(row["cash_base"]),
                float(row["accrual_base"]),
                float(row["difference"]),
            ]
        )
    cmp.append(["", "合计", float(data["cash_total"]), float(data["accrual_total"]), float(data["difference"])])
    note = wb.create_sheet("说明")
    note.append(["字段", "含义"])
    _style_header(note)
    note.append(["实付", "本月真实支付交易，含充值、新购、续费打款，可附凭证；手续费另成一行计入合计"])
    note.append(["手续费", "不改变平台账户余额，按手续费币种汇率折本位币后计入实付支出"])
    note.append(["资产月费", "本月在役资产按周期折算的费用明细，季缴 $30 计 $10"])
    note.append(["差额>0", "本月预付增加，尚未摊完"])
    note.append(["差额<0", "本月消耗以往预付或尚未补缴"])
    cash_ws = wb.create_sheet("实付明细")
    cash_ws.append(["日期", "类型", "平台", "账户", "资产", "折本位币", "缴费账户", "备注"])
    _style_header(cash_ws)
    for r in data["cash"]["items"]:
        cash_ws.append(
            [
                r["paid_date"],
                KIND_OUT.get(r["kind"], r["kind"]),
                r["provider_name"] or "",
                r["account_name"] or "",
                r["asset_nickname"] or "",
                float(r["amount_base"]),
                r.get("pay_account_name") or CHANNEL_OUT.get(r["channel"], r["channel"]),
                r["notes"] or "",
            ]
        )
    acc_ws = wb.create_sheet("月费明细")
    acc_ws.append(["平台", "账户", "资产", "类型", "折本位币"])
    _style_header(acc_ws)
    for r in data["accrual"]["items"]:
        acc_ws.append(
            [
                r["provider_name"] or "",
                r["account_name"] or "",
                r["nickname"],
                TYPE_LABEL.get(r["type"], r["type"]),
                float(r["monthly_cost_base"]),
            ]
        )
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


CARD_CHARGE_STATUS_OUT = {
    "pending": "待扣费",
    "paid": "已扣费",
    "unpaid": "未扣费",
    "skipped": "已跳过",
}


def export_card_charges(
    session: Session,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
    card_id: int | None = None,
) -> bytes:
    """导出信用卡扣费记录。只含末四位，绝不含完整卡号。"""
    from backend.app.models import CardAccount, CardCharge, CardSubscription, CreditCard
    from backend.app.services.cards import card_display

    wb = Workbook()
    ws = wb.active
    ws.title = "信用卡扣费"
    ws.append(
        [
            "计划扣费日",
            "实际扣费日",
            "持卡账户",
            "信用卡",
            "别名",
            "末四位",
            "订阅",
            "商户",
            "金额",
            "币种",
            "折算汇率",
            "折算金额",
            "状态",
            "备注",
        ]
    )
    _style_header(ws)

    rows = session.exec(select(CardCharge)).all()
    rows = [
        row
        for row in rows
        if (date_from is None or row.planned_date >= date_from)
        and (date_to is None or row.planned_date <= date_to)
        and (card_id is None or row.card_id == card_id)
    ]
    for charge in sorted(rows, key=lambda x: (x.planned_date, x.id or 0)):
        card = session.get(CreditCard, charge.card_id)
        account = session.get(CardAccount, card.card_account_id) if card else None
        sub = (
            session.get(CardSubscription, charge.subscription_id)
            if charge.subscription_id
            else None
        )
        base = Decimal(str(charge.amount)) * Decimal(str(charge.fx_rate))
        ws.append(
            [
                charge.planned_date.isoformat(),
                charge.charged_date.isoformat() if charge.charged_date else "",
                account.name if account else "",
                card.name if card else "",
                (card.alias or "") if card else "",
                (card.last4 or "") if card else "",
                sub.name if sub else (charge.notes or "手工补录"),
                (sub.merchant or "") if sub else "",
                float(charge.amount),
                charge.currency,
                float(charge.fx_rate),
                float(base.quantize(Decimal("0.01"))),
                CARD_CHARGE_STATUS_OUT.get(charge.status, charge.status),
                charge.notes or "",
            ]
        )
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
