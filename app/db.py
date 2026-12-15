"""面板的唯一資料庫入口：查詢 VIEW、呼叫預存程序。連線字串從 .env 讀取。"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pandas as pd
import pymssql
from dotenv import load_dotenv

__all__ = ["query", "execute_procedure", "execute"]

_ENV_PATH = Path(__file__).resolve().parents[1] / ".env"


def _connect() -> pymssql.Connection:
    load_dotenv(_ENV_PATH)
    return pymssql.connect(
        server=os.environ["MSSQL_HOST"],
        port=os.environ["MSSQL_PORT"],
        user="sa",
        password=os.environ["MSSQL_SA_PASSWORD"],
        database=os.environ["MSSQL_DATABASE"],
        login_timeout=5,
    )


def _to_dataframe(cursor: Any) -> pd.DataFrame:
    columns = [col[0] for col in (cursor.description or [])]
    rows = cursor.fetchall()
    return pd.DataFrame.from_records(rows, columns=columns)


def query(sql: str, params: dict | None = None) -> pd.DataFrame:
    """查詢 VIEW（或其它讀取 SQL），回傳 DataFrame。"""
    conn = _connect()
    try:
        with conn.cursor() as cur:
            if params is None:
                cur.execute(sql)
            else:
                cur.execute(sql, params)
            return _to_dataframe(cur)
    finally:
        conn.close()


def execute_procedure(name: str, params: dict) -> pd.DataFrame:
    """呼叫預存程序，回傳其結果集。寫入型 SP 會 commit。"""
    if not name.replace("_", "").isalnum():
        raise ValueError(f"非法預存程序名稱: {name!r}")

    keys = list(params.keys())
    assignments = ", ".join(f"@{key}=%s" for key in keys)
    sql = f"EXEC dbo.{name} {assignments}".rstrip()
    values = tuple(params[key] for key in keys)

    conn = _connect()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, values)
            result = _to_dataframe(cur)
        conn.commit()
        return result
    finally:
        conn.close()


def execute(sql: str, params: tuple | list | dict | None = None) -> int:
    """執行參數化 DML（INSERT／UPDATE／DELETE），commit 後回傳 rowcount。"""
    conn = _connect()
    try:
        with conn.cursor() as cur:
            if params is None:
                cur.execute(sql)
            else:
                cur.execute(sql, params)
            rowcount = int(cur.rowcount)
        conn.commit()
        return rowcount
    finally:
        conn.close()
