from datetime import date
from decimal import Decimal

import pytest

from crawler.http_fetcher import HttpFetcher
from crawler.twse_client import TwseClient

TRADE_DATE = date(2026, 10, 29)

QUOTES_PAYLOAD = {
    "stat": "OK",
    "date": "20261029",
    "tables": [
        {"title": "價格指數", "fields": ["指數", "收盤指數"], "data": [["發行量加權股價指數", "23,000.00"]]},
        {
            "title": "每日收盤行情",
            "fields": ["證券代號", "證券名稱", "成交股數", "成交筆數", "成交金額",
                       "開盤價", "最高價", "最低價", "收盤價", "漲跌(+/-)"],
            "data": [
                ["2330", "台積電", "29,745,814", "10,539", "428,344,232",
                 "1,450.00", "1,465.00", "1,440.00", "1,460.00", "<p style= color:red>+</p>"],
                ["00625K", "富邦上証+R", "0", "0", "0", "--", "--", "--", "--", "<p> </p>"],
            ],
        },
    ],
}

VALUATIONS_PAYLOAD = {
    "stat": "OK",
    "date": "20261029",
    "fields": ["證券代號", "證券名稱", "收盤價", "殖利率(%)", "股利年度", "本益比", "股價淨值比", "財報年/季"],
    "data": [["1101", "台泥", "28.20", "2.84", 114, "-", "0.91", "115/2"]],
}


@pytest.fixture
def fetcher(tmp_path):
    return HttpFetcher(cache_dir=tmp_path, min_interval=0)


def stub_get_json(monkeypatch, fetcher, payload):
    calls = []

    def fake_get_json(url, params):
        calls.append((url, params))
        return payload

    monkeypatch.setattr(fetcher, "get_json", fake_get_json)
    return calls


def test_fetch_daily_quotes_parses_stock_table(fetcher, monkeypatch):
    stub_get_json(monkeypatch, fetcher, QUOTES_PAYLOAD)

    rows = TwseClient(fetcher=fetcher).fetch_daily_quotes(TRADE_DATE)

    assert rows[0] == {
        "stock_id": "2330",
        "stock_name": "台積電",
        "trade_date": TRADE_DATE,
        "open_price": Decimal("1450.00"),
        "high_price": Decimal("1465.00"),
        "low_price": Decimal("1440.00"),
        "close_price": Decimal("1460.00"),
        "trade_volume": 29745814,
        "trade_value": 428344232,
    }
    assert rows[1]["close_price"] is None


def test_fetch_daily_valuations_dash_becomes_none(fetcher, monkeypatch):
    stub_get_json(monkeypatch, fetcher, VALUATIONS_PAYLOAD)

    rows = TwseClient(fetcher=fetcher).fetch_daily_valuations(TRADE_DATE)

    assert rows == [{
        "stock_id": "1101",
        "trade_date": TRADE_DATE,
        "price_to_earnings_ratio": None,
        "dividend_yield": Decimal("2.84"),
        "price_to_book_ratio": Decimal("0.91"),
    }]


def test_request_params_include_date(fetcher, monkeypatch):
    calls = stub_get_json(monkeypatch, fetcher, VALUATIONS_PAYLOAD)

    TwseClient(fetcher=fetcher).fetch_daily_valuations(TRADE_DATE)

    url, params = calls[0]
    assert url.endswith("/BWIBBU_d")
    assert params == {"selectType": "ALL", "response": "json", "date": "20261029"}


def test_second_fetch_uses_cache(fetcher, monkeypatch):
    calls = stub_get_json(monkeypatch, fetcher, QUOTES_PAYLOAD)
    client = TwseClient(fetcher=fetcher)

    client.fetch_daily_quotes(TRADE_DATE)
    client.fetch_daily_quotes(TRADE_DATE)

    assert len(calls) == 1


def test_non_trading_day_returns_empty_and_not_cached(fetcher, monkeypatch):
    calls = stub_get_json(monkeypatch, fetcher, {"stat": "很抱歉，沒有符合條件的資料!"})
    client = TwseClient(fetcher=fetcher)

    assert client.fetch_daily_quotes(date(2026, 10, 25)) == []
    assert client.fetch_daily_valuations(date(2026, 10, 25)) == []
    assert fetcher.read_cache("daily_quotes", date(2026, 10, 25)) is None
    assert len(calls) == 2


def test_mismatched_date_raises(fetcher, monkeypatch):
    stub_get_json(monkeypatch, fetcher, {**VALUATIONS_PAYLOAD, "date": "20261028"})

    with pytest.raises(ValueError):
        TwseClient(fetcher=fetcher).fetch_daily_valuations(TRADE_DATE)


HOLIDAYS_PAYLOAD = {
    "stat": "ok",
    "date": "20260101",
    "fields": ["日期", "名稱", "說明"],
    "data": [
        ["2026-01-01", "中華民國開國紀念日", "依規定放假1日。"],
        ["2026-01-02", "國曆新年開始交易日", "國曆新年開始交易。"],
        ["2026-02-12", "市場無交易，僅辦理結算交割作業", ""],
        ["2026-02-11", "農曆春節前最後交易日", "農曆春節前最後交易。"],
    ],
}

CORPORATE_ACTIONS_PAYLOAD = {
    "stat": "OK",
    "title": "除權除息預告表",
    "fields": [
        "除權除息日期", "股票代號", "名稱", "除權息", "無償配股率",
        "現金增資配股率", "現金增資認購價", "現金股利", "詳細資料",
    ],
    "data": [
        [
            "115年12月14日", "00401A", "主動摩根台灣鑫收", "息", "0.00000000",
            "0.00000000", "0.00000000", "0.13300000", "00401A,20261214",
        ],
        [
            "115年12月11日", "2236", "百達-KY", "權息", "0.02416742",
            "0.00000000", "0.00000000", "0.38667800", "2236,20261211",
        ],
        [
            "115年12月16日", "00404A", "主動聯博動能50", "息", "0.00000000",
            "0.00000000", "0.00000000",
            "<p style= text-align:center;>待公告實際收益分配金額</p>",
            "00404A,20261216",
        ],
        [
            "115年10月01日", "2330", "台積電", "息", "0.00000000",
            "0.00000000", "0.00000000", "5.00000000", "2330,20261001",
        ],
    ],
}


def test_fetch_holidays_builds_full_year_calendar(fetcher, monkeypatch):
    calls = stub_get_json(monkeypatch, fetcher, HOLIDAYS_PAYLOAD)

    rows = TwseClient(fetcher=fetcher).fetch_holidays(2026)

    by_date = {r["cal_date"]: r["is_trading_day"] for r in rows}
    assert len(rows) == 365
    assert by_date[date(2026, 1, 1)] is False  # 放假
    assert by_date[date(2026, 1, 2)] is True  # 開始交易日
    assert by_date[date(2026, 2, 12)] is False  # 無交易
    assert by_date[date(2026, 2, 11)] is True  # 最後交易日
    assert by_date[date(2026, 1, 3)] is False  # 週六
    assert by_date[date(2026, 1, 5)] is True  # 週一且非休市
    url, params = calls[0]
    assert url.endswith("/holidaySchedule")
    assert params == {"date": "2026", "response": "json"}


def test_fetch_corporate_actions_parses_and_filters_range(fetcher, monkeypatch):
    stub_get_json(monkeypatch, fetcher, CORPORATE_ACTIONS_PAYLOAD)

    rows = TwseClient(fetcher=fetcher).fetch_corporate_actions(
        date(2026, 12, 1), date(2026, 12, 31)
    )

    assert rows == [
        {
            "stock_id": "00401A",
            "stock_name": "主動摩根台灣鑫收",
            "ex_date": date(2026, 12, 14),
            "cash_dividend": Decimal("0.13300000"),
            "stock_dividend_ratio": None,
            "pay_date": None,
        },
        {
            "stock_id": "2236",
            "stock_name": "百達-KY",
            "ex_date": date(2026, 12, 11),
            "cash_dividend": Decimal("0.38667800"),
            "stock_dividend_ratio": Decimal("0.02416742"),
            "pay_date": None,
        },
    ]


def test_fetch_corporate_actions_skips_pending_announcement(fetcher, monkeypatch):
    stub_get_json(monkeypatch, fetcher, CORPORATE_ACTIONS_PAYLOAD)

    rows = TwseClient(fetcher=fetcher).fetch_corporate_actions(
        date(2026, 12, 1), date(2026, 12, 31)
    )

    assert all(r["stock_id"] != "00404A" for r in rows)
    assert all(r["stock_id"] != "2330" for r in rows)  # 10 月不在區間
