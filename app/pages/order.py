"""下單頁：usp_place_order／usp_cancel_order；顯示委託與可用額度。"""
from __future__ import annotations

import streamlit as st

from app.db import execute_procedure, query

st.title("下單")
st.caption("只接受整張；委託於下一交易日開盤價成交。買單會圈存可用額度。")


def _load_cash():
    return query(
        "SELECT account_id, settled_balance, receivable, payable, "
        "net_reserve, available "
        "FROM dbo.vw_cash_balance AS c "
        "WHERE EXISTS ("
        "  SELECT 1 FROM dbo.account AS a "
        "  WHERE a.account_id = c.account_id AND a.is_temporary = 0"
        ")"
    )


def _load_pending():
    return query(
        "SELECT o.order_id, o.stock_id, o.side, o.lots, o.status, "
        "o.placed_on, o.valid_for_date, o.reserve_amount "
        "FROM dbo.orders AS o "
        "INNER JOIN dbo.account AS a ON a.account_id = o.account_id "
        "WHERE a.is_temporary = 0 AND o.status = N'PENDING' "
        "ORDER BY o.order_id DESC"
    )


try:
    cash = _load_cash()
except Exception as exc:  # noqa: BLE001
    st.error(f"無法讀取可用額度：{exc}", title="資料庫錯誤")
    st.stop()

if cash.empty:
    st.warning("尚無模擬帳戶。請先到「首次設定」建立帳戶並補抓資料。")
    st.stop()

row = cash.iloc[0]
st.metric("可用額度", f"{float(row['available']):,.2f}")
with st.expander("現金明細"):
    st.dataframe(cash, alt="現金餘額與可用額度", hide_index=True)

st.subheader("新委託")
with st.form("place_order_form"):
    cols = st.columns(3)
    with cols[0]:
        stock_id = st.text_input("股票代號", placeholder="2330", key="order_stock_id")
    with cols[1]:
        side = st.segmented_control(
            "方向",
            options=["BUY", "SELL"],
            default="BUY",
            required=True,
            key="order_side",
        )
    with cols[2]:
        lots = st.number_input("張數", min_value=1, value=1, step=1, key="order_lots")
    submitted = st.form_submit_button("送出委託", type="primary")

if submitted:
    sid = (stock_id or "").strip()
    if not sid:
        st.error("請輸入股票代號。")
    else:
        try:
            result = execute_procedure(
                "usp_place_order",
                {"stock_id": sid, "side": side or "BUY", "lots": int(lots)},
            )
        except Exception as exc:  # noqa: BLE001
            st.error(f"下單失敗：{exc}", title="預存程序錯誤")
        else:
            ok = bool(result.iloc[0]["ok"]) if not result.empty else False
            if ok:
                st.success(f"委託已建立，order_id={result.iloc[0]['order_id']}")
            else:
                reason = result.iloc[0].get("reject_reason") if not result.empty else None
                st.error(reason or "下單被拒絕", title="委託拒絕")
            try:
                cash = _load_cash()
                st.metric("可用額度（更新後）", f"{float(cash.iloc[0]['available']):,.2f}")
            except Exception:  # noqa: BLE001
                pass

st.subheader("未成交委託")
try:
    pending = _load_pending()
except Exception as exc:  # noqa: BLE001
    st.error(f"無法讀取委託：{exc}")
    st.stop()

if pending.empty:
    st.caption("目前沒有 PENDING 委託。")
else:
    st.dataframe(pending, alt="未成交委託列表", hide_index=True)
    cancel_id = st.selectbox(
        "選擇要取消的委託",
        options=pending["order_id"].tolist(),
        format_func=lambda oid: (
            f"#{oid} {pending.loc[pending.order_id == oid, 'side'].iloc[0]} "
            f"{pending.loc[pending.order_id == oid, 'stock_id'].iloc[0]} "
            f"x{pending.loc[pending.order_id == oid, 'lots'].iloc[0]}"
        ),
        key="cancel_order_id",
    )
    if st.button("取消委託", key="cancel_order_btn"):
        try:
            result = execute_procedure("usp_cancel_order", {"order_id": int(cancel_id)})
        except Exception as exc:  # noqa: BLE001
            st.error(f"取消失敗：{exc}", title="預存程序錯誤")
        else:
            ok = bool(result.iloc[0]["ok"]) if not result.empty else False
            if ok:
                st.success(f"已取消 order_id={cancel_id}，圈存已釋放")
                st.rerun()
            else:
                reason = result.iloc[0].get("reject_reason") if not result.empty else None
                st.error(reason or "取消失敗", title="取消拒絕")
