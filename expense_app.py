import threading
import datetime
import re
import pandas as pd
import requests
import streamlit as st
import altair as alt

st.set_page_config(page_title="記帳本", page_icon="💰", layout="wide")

API_URL = st.secrets["API_URL"]
APP_PIN = st.secrets["APP_PASSWORD"]
API_KEY = st.secrets["API_KEY"]

if "unlocked" not in st.session_state:
    st.session_state.unlocked = False
if "fail_count" not in st.session_state:
    st.session_state.fail_count = 0

# 若網址帶有專屬金鑰（?auth=密碼），自動解鎖免手動輸入
if st.query_params.get("auth") == APP_PIN:
    st.session_state.unlocked = True
    st.query_params.clear()

if not st.session_state.unlocked:
    st.title("🔒 記帳本")
    if st.session_state.fail_count >= 3:
        st.error("🚫 密碼連續輸入錯誤 3 次，為保護財務隱私已暫時鎖定，請重新整理頁面後再試。")
        st.stop()
    pin_input = st.text_input("請輸入專屬通行密碼：", type="password")
    if st.button("安全解鎖"):
        if pin_input == APP_PIN:
            st.session_state.unlocked = True
            st.session_state.fail_count = 0
            st.rerun()
        else:
            st.session_state.fail_count += 1
            st.error(f"密碼錯誤（剩餘嘗試次數：{3 - st.session_state.fail_count} 次）")
    st.stop()

CATEGORY_MAP = {
    "餐費": ["早餐", "午餐", "晚餐", "飲品", "下午茶", "水果", "零食", "菜", "肉", "海鮮", "水", "Milk", "蛋", "米", "咖啡膠囊", "HKTVMall", "Party", "其他"],
    "日常家庭": ["日常用品", "幫傭費", "小孩用品", "家用", "管理費", "差餉", "清潔用品", "消毒用品", "口罩", "媽咪用品", "奶粉", "尿布", "家用電器", "傢俱", "房屋裝修", "房租", "搬家", "十一奉獻", "奉獻", "其他"],
    "交通費": ["公共運輸", "計程車", "停車費", "校車", "高鐵", "租車", "都會票", "其他"],
    "教育": ["鋼琴", "芭蕾舞", "J&J", "畫畫", "遊泳", "家教", "課外補習", "興趣班", "學費", "書", "考試", "其他"],
    "繳費": ["房貸", "電費", "水費", "瓦斯費", "網路費", "電話費", "管理費", "差餉", "稅", "其他"],
    "稅務保險與投資": ["提撥稅金", "玲保險", "張保險", "投資", "十一", "其他"],
    "健康醫療": ["醫療", "藥", "健康用品", "按摩", "保險", "其他"],
    "衣服美妝": ["衣服", "鞋", "包", "美容剪髮", "保養品", "化妝品", "貼身配件", "其他"],
    "休閒娛樂": ["電影", "運動健行", "遊戲", "玩具", "展覽", "舞台劇", "美術用品", "運動用品", "其他"],
    "電子數位": ["iCloud", "Amoze", "AppStore", "手機配件", "3C用品", "桌機筆電", "其他"],
    "禮物": ["生日禮物", "過節禮物", "朋友禮物", "一般禮物", "慶祝聚餐", "紅包", "蛋糕", "情人禮物", "學生禮物", "其他"],
    "書報文具": ["書", "文具", "鋼琴書", "報紙", "雜誌", "其他"],
    "旅遊": ["機票", "住宿費", "遊玩費", "租車", "證件", "溜冰", "其他"],
    "工作": ["工作花費", "其他"],
    "汽機車": ["其他"],
    "寵物": ["魚"],
}

if "unlocked" not in st.session_state:
    st.session_state.unlocked = False

if not st.session_state.unlocked:
    st.title("🔒 私人家庭記帳本")
    pin_input = st.text_input("請輸入 4 位數密碼：", type="password", max_chars=4)
    if st.button("解鎖進入"):
        if pin_input == APP_PIN:
            st.session_state.unlocked = True
            st.rerun()
        else:
            st.error("密碼錯誤，請重試")
    st.stop()

@st.cache_data(ttl=120)
def fetch_cloud_data_v4():
    res = requests.post(API_URL, json={"action": "get_all", "key": API_KEY}, timeout=45)
    try:
        return res.json()
    except Exception as e:
        st.error(f"讀取異常 ({res.status_code})：{res.text[:200]}")
        return {"logs": [], "years": {}}

def parse_hk_date(val):
    s = str(val)
    if "T" in s and s.endswith("Z"):
        dt = datetime.datetime.fromisoformat(s.replace("Z", "+00:00")) + datetime.timedelta(hours=8)
        return dt.strftime("%Y-%m-%d")
    return s[:10]

def calc_expr(expr):
    cleaned = str(expr).replace("×", "*").replace("÷", "/").strip()
    if not re.match(r"^[0-9+\-*/().\s]+$", cleaned):
        raise ValueError("格式不符")
    return round(float(eval(cleaned)), 2)

st.title("💰 記帳本")
if st.button("🔄 刷新雲端最新紀錄"):
    st.session_state.pending_logs = []
    st.cache_data.clear()
    st.rerun()

tab1, tab2, tab3 = st.tabs(["📝 快速記一筆", "📊 月度收支總覽", "📋 歷史流水帳"])

cloud_data = fetch_cloud_data_v4()
logs_raw = cloud_data.get("logs", [])
years_raw = cloud_data.get("years", {})

if "pending_logs" not in st.session_state:
    st.session_state.pending_logs = []

if len(logs_raw) > 1:
    logs_copy = list(logs_raw)
    header_cols = list(logs_copy.pop(0))
    if len(logs_copy) > 0 and len(logs_copy[0]) > len(header_cols):
        header_cols = header_cols + ["row_num"]
    df_all_logs = pd.DataFrame(logs_copy, columns=header_cols)
    if "row_num" not in df_all_logs.columns:
        df_all_logs["row_num"] = range(2, len(df_all_logs) + 2)
    if st.session_state.pending_logs:
        df_pending = pd.DataFrame(st.session_state.pending_logs)
        df_all_logs = pd.concat([df_all_logs, df_pending], ignore_index=True)
    df_all_logs["日期_str"] = df_all_logs["日期"].apply(parse_hk_date)
    df_all_logs["日期_parsed"] = pd.to_datetime(df_all_logs["日期_str"], errors="coerce")
    df_all_logs["金額_num"] = pd.to_numeric(df_all_logs["金額"], errors="coerce").fillna(0.0)
    df_all_logs["年份"] = df_all_logs["日期_parsed"].dt.year.fillna(0).astype(int).astype(str)
    df_all_logs["月份_num"] = df_all_logs["日期_parsed"].dt.month.fillna(0).astype(int)
else:
    df_all_logs = pd.DataFrame()

def _bg_post_expense(url, data_payload):
    try:
        requests.post(url, json=data_payload, timeout=20)
    except Exception:
        pass

with tab1:
    st.subheader("新增支出記錄")

    # 若剛成功儲存一筆支出，自動清空表單欄位並顯示提示
    if st.session_state.get("reset_tab1", False):
        st.session_state["in_expr_key"] = ""
        st.session_state["in_note_key"] = ""
        st.session_state["in_main_key"] = list(CATEGORY_MAP.keys()).pop(0)
        st.session_state["in_acc_key"] = "一般支出"
        st.session_state["reset_tab1"] = False

    if "last_saved_msg" in st.session_state and st.session_state["last_saved_msg"]:
        st.success(st.session_state["last_saved_msg"])
        st.session_state["last_saved_msg"] = ""

    c1, c2 = st.columns(2)
    with c1:
        in_date = st.date_input("日期", value=datetime.date.today())
        in_main = st.selectbox("主分類", list(CATEGORY_MAP.keys()), key="in_main_key")
        in_sub = st.selectbox("子分類", CATEGORY_MAP[in_main], key="in_sub_key")
    with c2:
        in_expr = st.text_input("金額（支援 + - * / 算式）", placeholder="例如：48 或 35+18", key="in_expr_key")
        in_note = st.text_input("備忘說明", placeholder="商家或補充備註", key="in_note_key")
        in_acc = st.selectbox("付款方式", ["一般支出", "八達通 / Apple Pay", "現金", "信用卡"], key="in_acc_key")

    if st.button("💾 儲存這筆支出", type="primary", use_container_width=True):
        try:
            amt = calc_expr(in_expr)
            neg_amt = -abs(amt)
            date_s = in_date.strftime("%Y-%m-%d")
            payload = {
                "key": API_KEY,
                "date": date_s,
                "account": in_acc,
                "main_cat": in_main,
                "sub_cat": in_sub,
                "amount": neg_amt,
                "note": in_note
            }
            # 1. 丟到背景執行緒寫入 Google Sheets（網頁 0 秒不等待！）
            threading.Thread(target=_bg_post_expense, args=(API_URL, payload), daemon=True).start()

            # 2. 立刻加入網頁記憶體列表，讓下方「今日累計支出」0.1 秒即時更新
            st.session_state.pending_logs.append({
                "日期": date_s,
                "帳戶": in_acc,
                "轉出/轉入": "",
                "主分類": in_main,
                "子分類": in_sub,
                "收支類型": "支出",
                "幣別": "HKD",
                "金額": neg_amt,
                "標籤": "",
                "備忘": in_note
            })

            st.session_state["last_saved_msg"] = f"✅ 已秒速記錄：{in_main} - {in_sub} ({neg_amt:,.2f} HKD)"
            st.session_state["reset_tab1"] = True
            st.rerun()
        except Exception as e:
            st.warning(f"請檢查金額格式是否正確（{e}）")

    st.divider()
    target_d_str = in_date.strftime("%Y-%m-%d")
    if not df_all_logs.empty:
        today_df = df_all_logs[
            (df_all_logs["日期_str"] == target_d_str) &
            (df_all_logs["收支類型"].astype(str).str.strip() == "支出")
        ]
        if not today_df.empty:
            if "row_num" not in df_all_logs.columns:
                df_all_logs["row_num"] = range(2, len(df_all_logs) + 2)
            t_sum = today_df["金額_num"].sum()
            st.markdown(f"#### 📅 {target_d_str} 累計支出：`{t_sum:,.2f}` HKD")

            # 第一頁專屬編輯 / 刪除展開框
            if st.session_state.get("edit_target_t1") is not None:
                et1 = st.session_state["edit_target_t1"]
                with st.container(border=True):
                    st.markdown(f"##### ✏️ 編輯紀錄（試算表第 `{et1['row_num']}` 列）")
                    e1_c1, e1_c2 = st.columns(2)
                    with e1_c1:
                        try:
                            init_d1 = datetime.date.fromisoformat(str(et1["日期_str"])[:10])
                        except Exception:
                            init_d1 = datetime.date.today()
                        e1_date = st.date_input("日期", value=init_d1, key="ed1_date")
                        m_keys1 = list(CATEGORY_MAP.keys())
                        m_idx1 = m_keys1.index(et1["主分類"]) if et1["主分類"] in m_keys1 else 0
                        e1_main = st.selectbox("主分類", m_keys1, index=m_idx1, key="ed1_main")
                        s_list1 = CATEGORY_MAP[e1_main]
                        s_idx1 = s_list1.index(et1["子分類"]) if et1["子分類"] in s_list1 else 0
                        e1_sub = st.selectbox("子分類", s_list1, index=s_idx1, key="ed1_sub")
                    with e1_c2:
                        raw_amt1 = float(et1["金額_num"])
                        e1_amt = st.number_input("金額 (HKD)", value=abs(raw_amt1), min_value=0.0, step=1.0, key="ed1_amt")
                        e1_note = st.text_input("備忘說明", value=str(et1.get("備忘", "")).replace("nan", ""), key="ed1_note")
                        acc_list1 = ["一般支出", "八達通 / Apple Pay", "現金", "信用卡"]
                        acc_idx1 = acc_list1.index(et1["帳戶"]) if et1.get("帳戶") in acc_list1 else 0
                        e1_acc = st.selectbox("付款方式", acc_list1, index=acc_idx1, key="ed1_acc")

                    b1_1, b1_2, b1_3 = st.columns(3)
                    with b1_1:
                        if st.button("💾 儲存修改", type="primary", use_container_width=True, key="ed1_save"):
                            edit_payload1 = {
                                "action": "edit",
                                "key": API_KEY,
                                "row_num": int(et1["row_num"]),
                                "date": e1_date.strftime("%Y-%m-%d"),
                                "account": e1_acc,
                                "main_cat": e1_main,
                                "sub_cat": e1_sub,
                                "amount": -abs(e1_amt),
                                "note": e1_note
                            }
                            requests.post(API_URL, json=edit_payload1, timeout=15)
                            st.session_state["edit_target_t1"] = None
                            st.session_state.pending_logs = []
                            st.cache_data.clear()
                            st.rerun()
                    with b1_2:
                        if st.button("🗑️ 刪除此筆", use_container_width=True, key="ed1_del"):
                            del_payload1 = {
                                "action": "delete",
                                "key": API_KEY,
                                "row_num": int(et1["row_num"])
                            }
                            requests.post(API_URL, json=del_payload1, timeout=15)
                            st.session_state["edit_target_t1"] = None
                            st.session_state.pending_logs = []
                            st.cache_data.clear()
                            st.rerun()
                    with b1_3:
                        if st.button("✖️ 取消", use_container_width=True, key="ed1_cancel"):
                            st.session_state["edit_target_t1"] = None
                            st.rerun()

            for r1_idx, r in today_df.iterrows():
                sc = str(r.get("子分類", "")).strip()
                mc = str(r.get("主分類", "")).strip()
                d_label = sc if (sc and sc != "其他") else mc
                nt = str(r.get("備忘", "")).strip()
                nt_s = f" · {nt}" if nt and nt != "nan" else ""
                av = float(r.get("金額_num", 0.0))
                t1_cl, t1_cr, t1_cb = st.columns([5, 2, 1.5])
                with t1_cl:
                    st.write(f"• **{d_label}**（{mc}）{nt_s}")
                with t1_cr:
                    st.write(f"`{av:,.2f}`")
                with t1_cb:
                    rn1 = int(r.get("row_num", 0)) if pd.notna(r.get("row_num")) else 0
                    if st.button("✏️", key=f"ed1_btn_{rn1}_{r1_idx}", help="編輯或刪除此筆紀錄"):
                        rd1 = r.to_dict()
                        if rn1 <= 1:
                            rd1["row_num"] = int(r1_idx) + 2
                        st.session_state["edit_target_t1"] = rd1
                        st.rerun()

    with st.expander("🔍 快速搜尋歷史項目或金額"):
        q_tab1 = st.text_input("輸入分類、備忘或金額數字", placeholder="例如：家教、420、下午茶", key="q_t1")
        if q_tab1.strip() and not df_all_logs.empty:
            qs = q_tab1.strip().lower()
            res_df = df_all_logs[
                df_all_logs["主分類"].astype(str).str.lower().str.contains(qs) |
                df_all_logs["子分類"].astype(str).str.lower().str.contains(qs) |
                df_all_logs["備忘"].astype(str).str.lower().str.contains(qs) |
                df_all_logs["金額"].astype(str).str.contains(qs)
            ].sort_values(by="日期_str", ascending=False).head(20)
            if res_df.empty:
                st.info("找不到相符紀錄。")
            else:
                for _, r in res_df.iterrows():
                    sc = str(r.get("子分類", "")).strip()
                    mc = str(r.get("主分類", "")).strip()
                    lbl = sc if (sc and sc != "其他") else mc
                    nt = str(r.get("備忘", "")).strip()
                    nt_s = f" · {nt}" if nt and nt != "nan" else ""
                    st.write(f"📅 `{r['日期_str']}` ｜ **{lbl}**（{mc}）{nt_s} ➔ **`{float(r['金額_num']):,.2f}`**")

with tab2:
    st.subheader("📊 年度與月份收支結餘看板")

    # 1. 預先整理「流水帳」的日期與金額（供 2019～2025 歷史自動統計使用）
    df_all_logs = pd.DataFrame()
    log_years = []
    if len(logs_raw) > 1:
        cols_t2 = list(logs_raw[0]) + (["row_num"] if len(logs_raw[1]) > len(logs_raw[0]) else [])
        df_all_logs = pd.DataFrame(logs_raw[1:], columns=cols_t2)
        df_all_logs["日期_str"] = df_all_logs["日期"].apply(parse_hk_date)
        df_all_logs["年份"] = df_all_logs["日期_str"].str[:4]
        df_all_logs["月份_num"] = pd.to_numeric(df_all_logs["日期_str"].str[5:7], errors="coerce")
        df_all_logs["金額_num"] = pd.to_numeric(df_all_logs["金額"], errors="coerce").fillna(0.0)
        log_years = [y for y in df_all_logs["年份"].dropna().unique() if str(y).isdigit() and len(str(y)) == 4]

    # 合併「預算分頁年份」與「流水帳歷史年份」（例如 2026, 2025, 2024... 2019）
    all_avail_years = sorted(list(set(list(years_raw.keys()) + log_years)), reverse=True)

    if not all_avail_years:
        st.info("目前尚無年度資料。")
    else:
        col_y, col_m = st.columns(2)
        cur_year_str = str(datetime.date.today().year)
        default_y_idx = all_avail_years.index(cur_year_str) if cur_year_str in all_avail_years else 0
        with col_y:
            sel_year = st.selectbox("選擇年份：", all_avail_years, index=default_y_idx)
        months_zh = ["一月", "二月", "三月", "四月", "五月", "六月", "七月", "八月", "九月", "十月", "十一月", "十二月"]
        cur_m_idx = min(datetime.date.today().month - 1, 11)
        with col_m:
            sel_month = st.selectbox("選擇月份：", months_zh, index=cur_m_idx)
        sel_month_num = months_zh.index(sel_month) + 1


        # 模式 A：有建立「年度預算分頁」（如 2023~2027）
        if sel_year in years_raw:
            grid = years_raw[sel_year]
            h_idx, col_idx = -1, -1
            for r_i, row in enumerate(grid[:12]):
                row_str = [str(c).strip() for c in row]
                if sel_month in row_str:
                    h_idx = r_i
                    col_idx = row_str.index(sel_month)
                    break

            if col_idx > 0:
                def to_num(val):
                    try:
                        return float(str(val).replace(",", "").strip())
                    except Exception:
                        return 0.0

                sal_inc, oth_inc, inc1, mpf1, inc2, mpf2, tot_inc, tot_exp, remain = 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0
                is_new_sheet_layout = False
                cat_items = []
                non_cat_labels = {
                    "收入類型", "【收入明細】", "薪水獎金", "其他收入", "收入 1", "公積金", "實際收入",
                    "收入 2", "強積金", "總收入", "本月結餘", "剩餘", "費用", "總費用", "帳目差異檢查"
                }

                for r_i in range(h_idx + 1, len(grid)):
                    row_cells = list(grid[r_i])
                    if len(row_cells) <= col_idx:
                        continue
                    label = str(row_cells.pop(0)).strip()
                    val = to_num(row_cells.pop(col_idx - 1))

                    if not label or label.startswith("【"):
                        continue
                    if label == "薪水獎金":
                        sal_inc = val
                        is_new_sheet_layout = True
                    elif label == "其他收入":
                        oth_inc = val
                        is_new_sheet_layout = True
                    elif label == "本月結餘":
                        remain = val
                        is_new_sheet_layout = True
                    elif label == "收入 1": inc1 = val
                    elif label == "公積金": mpf1 = val
                    elif label == "收入 2": inc2 = val
                    elif label == "強積金": mpf2 = val
                    elif label == "總收入": tot_inc = val
                    elif label == "剩餘": remain = val
                    elif label == "總費用": tot_exp = val
                    elif label not in non_cat_labels and val > 0:
                        cat_items.append({"費用項目": label, "金額 (HKD)": val})

                # 從「流水帳」按主分類即時加總該月支出明細
                df_live = pd.DataFrame()
                if not df_all_logs.empty:
                    df_live = df_all_logs[
                        (df_all_logs["年份"] == sel_year) &
                        (df_all_logs["月份_num"] == sel_month_num) &
                        (df_all_logs["收支類型"].astype(str).str.strip() == "支出")
                    ].copy()
                    if not df_live.empty:
                        df_live["支出正數"] = df_live["金額_num"].abs()
                        grp_live = (
                            df_live.groupby("主分類", as_index=False)["支出正數"]
                            .sum()
                            .rename(columns={"主分類": "費用項目", "支出正數": "金額 (HKD)"})
                        )
                        cat_items = grp_live.to_dict("records")
                        tot_exp = float(df_live["支出正數"].sum())

                # 計算總收入與本月結餘（相容新版「薪水獎金 + 其他收入」與舊版「收入1/2」）
                if is_new_sheet_layout:
                    if (sal_inc + oth_inc) > 0:
                        tot_inc = sal_inc + oth_inc
                else:
                    calc_tot_inc = (inc1 - mpf1) + (inc2 - mpf2)
                    if calc_tot_inc > 0:
                        tot_inc = calc_tot_inc
                remain = tot_inc - tot_exp

                m1, m2, m3 = st.columns(3)
                m1.metric("💰 本月總收入", f"${tot_inc:,.2f}")
                m2.metric("💸 本月總費用", f"${tot_exp:,.2f}")
                m3.metric("🏦 本月剩餘（淨儲蓄）", f"${remain:,.2f}")

                if cat_items:
                    df_cat = pd.DataFrame(cat_items).sort_values(by="金額 (HKD)", ascending=False).reset_index(drop=True)

                    base = alt.Chart(df_cat).encode(
                        x=alt.X("金額 (HKD):Q", title="金額 (HKD)"),
                        y=alt.Y(
                            "費用項目:N",
                            sort=alt.EncodingSortField(field="金額 (HKD)", op="sum", order="descending"),
                            title="主分類"
                        )
                    )
                    bars = base.mark_bar(color="#2E86C1")
                    labels = base.mark_text(align="left", baseline="middle", dx=5, fontSize=12).encode(
                        text=alt.Text("金額 (HKD):Q", format=",.2f")
                    )
                    st.altair_chart((bars + labels).properties(height=max(260, len(df_cat) * 34)), use_container_width=True)

                    st.dataframe(
                        df_cat,
                        use_container_width=True,
                        hide_index=True,
                        column_config={
                            "金額 (HKD)": st.column_config.NumberColumn("金額 (HKD)", format="%,.2f")
                        }
                    )

                    if not df_live.empty:
                        st.divider()
                        st.markdown("#### 🔍 點選主分類，查看次分類費用構成")
                        main_cat_options = df_cat["費用項目"].tolist()

                        drill_col1, drill_col2 = st.columns([2, 1])
                        with drill_col1:
                            sel_drill_cat = st.selectbox(
                                "選擇要檢視細項的主分類：",
                                main_cat_options,
                                index=0,
                                key="drill_main_cat"
                            )

                        df_sub_filtered = df_live[df_live["主分類"] == sel_drill_cat].copy()
                        if not df_sub_filtered.empty:
                            sub_total = float(df_sub_filtered["支出正數"].sum())
                            pct_of_month = (sub_total / tot_exp * 100) if tot_exp > 0 else 0.0
                            with drill_col2:
                                st.metric(
                                    label=f"📌 「{sel_drill_cat}」總金額",
                                    value=f"${sub_total:,.2f}",
                                    delta=f"佔本月總支出 {pct_of_month:.1f}%",
                                    delta_color="off"
                                )

                            grp_sub = (
                                df_sub_filtered.groupby("子分類", as_index=False)["支出正數"]
                                .sum()
                                .rename(columns={"支出正數": "金額 (HKD)"})
                                .sort_values(by="金額 (HKD)", ascending=False)
                                .reset_index(drop=True)
                            )
                            grp_sub["佔該類比例 (%)"] = (grp_sub["金額 (HKD)"] / sub_total * 100).round(1)

                            # 繪製該主分類底下的「次分類」橫向長條圖
                            sub_base = alt.Chart(grp_sub).encode(
                                x=alt.X("金額 (HKD):Q", title="金額 (HKD)"),
                                y=alt.Y(
                                    "子分類:N",
                                    sort=alt.EncodingSortField(field="金額 (HKD)", op="sum", order="descending"),
                                    title=f"{sel_drill_cat} - 次分類"
                                )
                            )
                            sub_bars = sub_base.mark_bar(color="#16A085")
                            sub_labels = sub_base.mark_text(align="left", baseline="middle", dx=5, fontSize=12).encode(
                                text=alt.Text("金額 (HKD):Q", format=",.2f")
                            )
                            st.altair_chart((sub_bars + sub_labels).properties(height=max(180, len(grp_sub) * 32)), use_container_width=True)

                            st.dataframe(
                                grp_sub,
                                use_container_width=True,
                                hide_index=True,
                                column_config={
                                    "金額 (HKD)": st.column_config.NumberColumn("金額 (HKD)", format="%,.2f"),
                                    "佔該類比例 (%)": st.column_config.NumberColumn("佔該類比例 (%)", format="%.1f%%")
                                }
                            )

                            # 額外提供該主分類當月所有原始消費明細
                            with st.expander(f"📄 查看「{sel_drill_cat}」當月所有逐筆明細（共 {len(df_sub_filtered)} 筆）"):
                                show_sub_cols = [c for c in ["日期_str", "子分類", "支出正數", "帳戶", "備忘"] if c in df_sub_filtered.columns]
                                st.dataframe(
                                    df_sub_filtered[show_sub_cols]
                                    .sort_values(by="日期_str", ascending=False)
                                    .rename(columns={"日期_str": "日期", "支出正數": "金額 (HKD)", "帳戶": "付款方式"}),
                                    use_container_width=True,
                                    hide_index=True,
                                    column_config={
                                        "金額 (HKD)": st.column_config.NumberColumn("金額 (HKD)", format="%,.2f")
                                    }
                                )


                with st.expander("✏️ 修改當月收入（同步至年度總表）"):
                    with st.form("income_form"):
                        f_sal = st.number_input("薪水獎金（淨收入）", value=float(sal_inc if is_new_sheet_layout else (inc1 + inc2)), step=100.0)
                        f_oth = st.number_input("其他收入（強積金／獎金等）", value=float(oth_inc if is_new_sheet_layout else (mpf1 + mpf2)), step=50.0)
                        if st.form_submit_button("同步更新至 Google Sheets"):
                            upd_payload = {
                                "action": "update_income",
                                "key": API_KEY,
                                "year": sel_year,
                                "month_zh": sel_month,
                                "values": {"薪水獎金": f_sal, "其他收入": f_oth}
                            }
                            requests.post(API_URL, json=upd_payload, timeout=15)
                            st.success("✅ 已成功更新當月收入數據！")
                            st.cache_data.clear()
                            st.rerun()


        # 模式 B：2019～2025 過往年份 ➔ 自動從「流水帳」即時彙整計算！
        else:
            df_m = df_all_logs[(df_all_logs["年份"] == sel_year) & (df_all_logs["月份_num"] == sel_month_num)]

            if df_m.empty:
                st.info(f"{sel_year} 年 {sel_month} 沒有流水帳記錄。")
            else:
                df_exp = df_m[df_m["收支類型"].astype(str).str.strip() == "支出"].copy()
                df_inc = df_m[df_m["收支類型"].astype(str).str.strip() == "收入"].copy()

                tot_exp_hist = abs(df_exp["金額_num"].sum())
                tot_inc_hist = df_inc["金額_num"].sum()

                if tot_inc_hist > 0:
                    c1, c2, c3 = st.columns(3)
                    c1.metric("💰 流水帳收入", f"${tot_inc_hist:,.2f}")
                    c2.metric("💸 本月總支出", f"${tot_exp_hist:,.2f}")
                    c3.metric("🏦 收支差額", f"${(tot_inc_hist - tot_exp_hist):,.2f}")
                else:
                    st.metric(f"💸 {sel_year} 年 {sel_month} 總支出", f"${tot_exp_hist:,.2f}")

                if not df_exp.empty:
                    df_exp["支出正數"] = df_exp["金額_num"].abs()
                    grp = (
                        df_exp.groupby("主分類", as_index=False)["支出正數"]
                        .sum()
                        .rename(columns={"主分類": "費用分類", "支出正數": "金額 (HKD)"})
                        .sort_values(by="金額 (HKD)", ascending=False)
                    )
                    grp["佔比 (%)"] = (grp["金額 (HKD)"] / tot_exp_hist * 100).round(1)

                    base_hist = alt.Chart(grp).encode(
                        x=alt.X("金額 (HKD):Q", title="金額 (HKD)"),
                        y=alt.Y(
                            "費用分類:N",
                            sort=alt.EncodingSortField(field="金額 (HKD)", op="sum", order="descending"),
                            title="主分類"
                        )
                    )
                    bars_h = base_hist.mark_bar(color="#2E86C1")
                    labels_h = base_hist.mark_text(align="left", baseline="middle", dx=5, fontSize=12).encode(
                        text=alt.Text("金額 (HKD):Q", format=",.2f")
                    )
                    st.altair_chart((bars_h + labels_h).properties(height=max(260, len(grp) * 34)), use_container_width=True)

                    st.dataframe(grp, use_container_width=True, hide_index=True)

                    with st.expander(f"🔍 查看 {sel_year} 年 {sel_month} 原始消費明細（共 {len(df_exp)} 筆）"):
                        show_cols = [c for c in ["日期_str", "主分類", "子分類", "金額_num", "備忘"] if c in df_exp.columns]
                        st.dataframe(
                            df_exp[show_cols].rename(columns={"日期_str": "日期", "金額_num": "金額"}),
                            use_container_width=True,
                            hide_index=True
                        )

with tab3:
    st.subheader("📜 每日帳單明細")
    if df_all_logs.empty:
        st.info("目前尚無流水帳紀錄。")
    else:
        if "row_num" not in df_all_logs.columns:
            df_all_logs["row_num"] = range(2, len(df_all_logs) + 2)

        # 編輯 / 刪除面板（當點選下方任一筆紀錄的 ✏️ 按鈕時自動展開！）
        if "edit_target" in st.session_state and st.session_state["edit_target"] is not None:
            et = st.session_state["edit_target"]
            with st.container(border=True):
                st.markdown(f"#### ✏️ 編輯紀錄（試算表第 `{et['row_num']}` 列）")
                ec1, ec2 = st.columns(2)
                with ec1:
                    try:
                        init_d = datetime.date.fromisoformat(str(et["日期_str"])[:10])
                    except Exception:
                        init_d = datetime.date.today()
                    e_date = st.date_input("日期", value=init_d, key="ed_date")
                    m_keys = list(CATEGORY_MAP.keys())
                    m_idx = m_keys.index(et["主分類"]) if et["主分類"] in m_keys else 0
                    e_main = st.selectbox("主分類", m_keys, index=m_idx, key="ed_main")
                    s_list = CATEGORY_MAP[e_main]
                    s_idx = s_list.index(et["子分類"]) if et["子分類"] in s_list else 0
                    e_sub = st.selectbox("子分類", s_list, index=s_idx, key="ed_sub")
                with ec2:
                    raw_amt = float(et["金額_num"])
                    e_is_inc = st.checkbox("這筆是收入（正數）", value=(raw_amt >= 0), key="ed_inc")
                    e_amt = st.number_input("金額 (HKD)", value=abs(raw_amt), min_value=0.0, step=1.0, key="ed_amt")
                    e_note = st.text_input("備忘說明", value=str(et.get("備忘", "")).replace("nan", ""), key="ed_note")
                    acc_list = ["一般支出", "八達通 / Apple Pay", "現金", "信用卡"]
                    acc_idx = acc_list.index(et["帳戶"]) if et.get("帳戶") in acc_list else 0
                    e_acc = st.selectbox("付款方式", acc_list, index=acc_idx, key="ed_acc")

                b1, b2, b3 = st.columns(3)
                with b1:
                    if st.button("💾 儲存修改", type="primary", use_container_width=True):
                        final_e_amt = abs(e_amt) if e_is_inc else -abs(e_amt)
                        edit_payload = {
                            "action": "edit",
                            "key": API_KEY,
                            "row_num": int(et["row_num"]),
                            "date": e_date.strftime("%Y-%m-%d"),
                            "account": e_acc,
                            "main_cat": e_main,
                            "sub_cat": e_sub,
                            "amount": final_e_amt,
                            "note": e_note
                        }
                        requests.post(API_URL, json=edit_payload, timeout=15)
                        st.session_state["edit_target"] = None
                        st.cache_data.clear()
                        st.rerun()
                with b2:
                    if st.button("🗑️ 刪除此筆紀錄", use_container_width=True):
                        del_payload = {
                            "action": "delete",
                            "key": API_KEY,
                            "row_num": int(et["row_num"])
                        }
                        requests.post(API_URL, json=del_payload, timeout=15)
                        st.session_state["edit_target"] = None
                        st.cache_data.clear()
                        st.rerun()
                with b3:
                    if st.button("✖️ 取消", use_container_width=True):
                        st.session_state["edit_target"] = None
                        st.rerun()

        f1, f2 = st.columns(2)
        with f1:
            df_all_logs["年月"] = df_all_logs["日期_str"].astype(str).str.slice(0, 7)
            ym_list = sorted(df_all_logs["年月"].dropna().unique().tolist(), reverse=True)
            sel_ym = st.selectbox("篩選月份", ym_list + ["全部月份"], index=0)
        with f2:
            kw = st.text_input("搜尋項目 / 備忘 / 金額", placeholder="例如：家教、527、清潔")

        df_show = df_all_logs.copy()
        if sel_ym != "全部月份":
            df_show = df_show[df_show["年月"] == sel_ym]
        if kw.strip():
            ks = kw.strip().lower()
            df_show = df_show[
                df_show["主分類"].astype(str).str.lower().str.contains(ks) |
                df_show["子分類"].astype(str).str.lower().str.contains(ks) |
                df_show["備忘"].astype(str).str.lower().str.contains(ks) |
                df_show["金額"].astype(str).str.contains(ks)
            ]

        if df_show.empty:
            st.warning("找不到符合條件的記帳紀錄。")
        else:
            df_show = df_show.dropna(subset=["日期_str"]).sort_values(by="日期_str", ascending=False)
            wk_map = ["週一", "週二", "週三", "週四", "週五", "週六", "週日"]
            u_dates = df_show["日期_str"].unique().tolist()
            if sel_ym == "全部月份":
                u_dates = u_dates[:100]

            for idx, d_str in enumerate(u_dates):
                day_df = df_show[df_show["日期_str"] == d_str]
                day_exp = day_df[day_df["收支類型"].astype(str).str.strip() == "支出"]["金額_num"].sum()
                wk_s = wk_map[pd.to_datetime(d_str).weekday()]
                with st.expander(f"📅 {d_str}（{wk_s}）　｜　當日總計：{day_exp:,.2f} HKD", expanded=(idx < 5)):
                    for r_idx, r in day_df.iterrows():
                        sc = str(r.get("子分類", "")).strip()
                        mc = str(r.get("主分類", "")).strip()
                        sub_n = sc if (sc and sc != "其他") else mc
                        nt = str(r.get("備忘", "")).strip()
                        nt_s = f" · {nt}" if nt and nt != "nan" else ""
                        c_l, c_r, c_btn = st.columns([5, 2, 1.5])
                        with c_l:
                            st.write(f"**{sub_n}**（{mc}）{nt_s}")
                        with c_r:
                            st.write(f"`{float(r['金額_num']):,.2f}`")
                        with c_btn:
                            r_num_val = int(r.get("row_num", 0)) if pd.notna(r.get("row_num")) else 0
                            if st.button("✏️", key=f"ed_btn_{r_num_val}_{r_idx}", help="編輯或刪除此筆紀錄"):
                                row_dict = r.to_dict()
                                if r_num_val <= 1:
                                    row_dict["row_num"] = int(r_idx) + 2
                                st.session_state["edit_target"] = row_dict
                                st.rerun()

