"""LaplacesSector 前端看板。"""
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import streamlit as st
import pandas as pd
from datetime import datetime, timedelta

st.set_page_config(page_title="拉普拉斯", page_icon="🧠", layout="wide")

# ── 顶部导航 ──
st.title("🧠 LaplacesSector")
st.caption("拉普拉斯·先觉者")
tab_names = ["🏠 市场", "📊 板块", "🔍 个股", "⚡ 异动", "🐉 龙虎榜", "📈 技术"]
tabs = st.tabs(tab_names)


# ═══════════════════════════════════════════════
# 数据获取（优先读缓存，由后台 sync.py 定期刷新）
# ═══════════════════════════════════════════════

def _read_cache(filename: str) -> dict | None:
    """读取 JSON 缓存文件。"""
    import json
    path = Path(__file__).resolve().parent.parent / "data" / filename
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text())
    except Exception:
        return None


def cache_age_str(filename: str) -> str:
    """缓存年龄，人类可读。"""
    import time
    path = Path(__file__).resolve().parent.parent / "data" / filename
    if not path.exists():
        return "无缓存"
    age = time.time() - path.stat().st_mtime
    if age < 60:
        return f"{age:.0f}秒前"
    elif age < 3600:
        return f"{age/60:.0f}分钟前"
    else:
        return f"{age/3600:.1f}小时前"


def fetch_market_overview():
    """从缓存读取市场概况。"""
    data = _read_cache("sector_snapshot.json")
    if data:
        return data
    # fallback: 实时拉
    from backend.models.sector import get_sector_ranking
    return get_sector_ranking()


def fetch_stock_cloud_data(top_n: int = 200):
    """从缓存读取个股数据构建云图。"""
    data = _read_cache("stock_snapshot.json")
    if data:
        stocks = data.get("stocks", [])[:top_n]
    else:
        # fallback: 实时拉
        from backend.data.fetcher import get_fetcher
        fetcher = get_fetcher()
        all_s = fetcher.get_all_cn_stocks()
        nm = {s["symbol"]: s["name_cn"] for s in all_s}
        symbols = [s["symbol"] for s in all_s]
        all_data = []
        for i in range(0, min(len(symbols), 2000), 150):
            try:
                results = fetcher.get_calc_indexes(symbols[i:i+150])
                all_data.extend(results)
            except Exception:
                continue
        valid = [d for d in all_data if d.get("total_market_value")]
        valid.sort(key=lambda x: x.get("total_market_value", 0), reverse=True)
        stocks = []
        for d in valid[:top_n]:
            stocks.append({
                "symbol": d["symbol"],
                "name": nm.get(d["symbol"], d["symbol"]),
                "change_rate": d.get("change_rate"),
                "market_cap": d.get("total_market_value"),
                "turnover": d.get("turnover"),
            })

    # 按代码前缀分板块
    def get_board(sym):
        code = sym.split(".")[0]
        if code.startswith(("600","601","603","605")): return "沪主板"
        if code.startswith(("000","001","002","003")): return "深主板"
        if code.startswith(("300","301")): return "创业板"
        if code.startswith("688"): return "科创板"
        return "其他"

    sectors = {}
    for s in stocks:
        board = get_board(s["symbol"])
        sectors.setdefault(board, []).append(s)

    sector_list, stock_map = [], {}
    for board, stks in sectors.items():
        total_cap = sum(s.get("market_cap", 0) or 0 for s in stks)
        w_chg = sum((s.get("change_rate") or 0) * (s.get("market_cap") or 0) for s in stks)
        w_chg = w_chg / total_cap if total_cap > 0 else 0
        sector_list.append({"name": board, "value": total_cap, "change_rate": round(w_chg, 4)})
        stock_map[board] = [
            {"name": s["name"], "value": s.get("market_cap") or 0, "change_rate": s.get("change_rate") or 0}
            for s in stks
        ]

    return sector_list, stock_map


def fetch_sector():
    return fetch_market_overview()


@st.cache_data(ttl=300)
def fetch_stock(symbol: str):
    from backend.models.stock import analyze_stock
    from backend.models.valuation import comprehensive_valuation
    stock = analyze_stock(symbol)
    val = comprehensive_valuation(symbol)
    return stock, val


def fetch_scanner(limit: int = 500):
    from backend.data.fetcher import get_fetcher
    from backend.models.scanner import scan_all
    fetcher = get_fetcher()
    stocks = fetcher.get_all_cn_stocks()
    symbols = [s["symbol"] for s in stocks[:limit]]
    return scan_all(symbols, limit=min(100, limit))


def fetch_lhb():
    """从缓存读取龙虎榜。"""
    data = _read_cache("lhb_snapshot.json")
    if data and data.get("records"):
        import pandas as pd
        df = pd.DataFrame(data["records"])
        # 过滤机构参与
        if "analysis" in df.columns:
            inst = df[df["analysis"].str.contains("机构", na=False)]
        else:
            inst = df.head(0)
        return df, inst
    # fallback: 实时
    from backend.data.lhb import get_daily_lhb, filter_institutional
    end = datetime.now()
    start = end - __import__('datetime').timedelta(days=5)
    df = get_daily_lhb(start.strftime("%Y%m%d"), end.strftime("%Y%m%d"))
    inst = filter_institutional(df)
    return df, inst


# ═══════════════════════════════════════════════
# 页面：市场总览
# ═══════════════════════════════════════════════

def render_market_overview():
    with st.spinner("加载中..."):
        data = fetch_market_overview()
        st.caption(f"📡 数据: {cache_age_str('sector_snapshot.json')} | 云图: {cache_age_str('stock_snapshot.json')} | 每30分钟自动刷新")

    # 大盘指数
    bm = data["broad_market"]
    cols = st.columns(len(bm))
    for i, (name, d) in enumerate(bm.items()):
        chg = d.get("change_rate")
        with cols[i]:
            st.metric(label=name, value=f"{chg:+.2f}%" if chg is not None else "-")

    # 市场温度
    mt = data["market_temperature"]
    c1, c2, c3 = st.columns(3)
    t = mt["temperature"]
    e = "🔴" if t >= 70 else ("🟡" if t >= 40 else "🟢")
    with c1: st.metric("市场温度", f"{e} {t}")
    with c2: st.metric("情绪", f"{mt['sentiment']}")
    with c3: st.metric("估值", f"{mt['valuation']}")
    st.caption(mt.get("description", ""))

    st.divider()

    # ── 大盘云图（个股级，可钻取）──
    st.subheader("☁️ 大盘云图")
    top_n = st.slider("市值前 N", 50, 300, 200, 50, key="cloud_n")

    with st.spinner(f"获取市值前 {top_n} 个股..."):
        from backend.models.cloud_map import build_echarts_cloud_map
        sector_list, stock_map = fetch_stock_cloud_data(top_n)
        html_str = build_echarts_cloud_map(sector_list, height="560px", sector_stocks=stock_map)
        st.components.v1.html(html_str, height=620, scrolling=False)
    st.caption("面积 ∝ 市值 | 红涨绿跌 | 点击板块方块 → 展开个股")


# ═══════════════════════════════════════════════
# 页面：板块异动
# ═══════════════════════════════════════════════

def render_sector():
    with st.spinner("加载中..."):
        data = fetch_sector()

    sectors = data["sectors"]
    top_n = st.selectbox("展示数量", [10, 20, 30], index=1)

    rows = []
    for i, s in enumerate(sectors[:top_n], 1):
        chg = s.get("change_rate")
        ytd = s.get("ytd_change_rate")
        rows.append({
            "#": i, "板块": s["name"], "行业": s["category"],
            "涨跌": f"{chg:+.2f}%" if chg is not None else "-",
            "YTD": f"{ytd:+.2f}%" if ytd is not None else "-",
            "换手": f"{s.get('turnover_rate', 0) or 0:.2f}%",
        })

    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True, height=650)

    # 涨幅前/后五
    c1, c2 = st.columns(2)
    with c1:
        st.subheader("🔥 涨幅前五")
        for s in data["top_gainers"]:
            st.write(f"**{s['name']}** `{s['change_rate']:+.2f}%`")
    with c2:
        st.subheader("❄️ 跌幅前五")
        for s in data["top_losers"]:
            st.write(f"**{s['name']}** `{s['change_rate']:+.2f}%`")


# ═══════════════════════════════════════════════
# 页面：个股分析
# ═══════════════════════════════════════════════

def render_stock():
    code = st.text_input("股票代码", placeholder="600519.SH / 000858.SZ / 300750.SZ")
    if not code:
        st.info("👆 输入代码查询，如 `600519.SH`（茅台）")
        return

    with st.spinner(f"分析 {code}..."):
        try:
            stock, val = fetch_stock(code)
        except Exception as e:
            st.error(f"查询失败: {e}")
            return

    if "error" in stock:
        st.error(stock["error"])
        return

    basic = stock["basic"]
    fund = stock["fundamentals"]
    mkt = stock["market"]

    st.header(f"{basic['name_cn']} `{basic['symbol']}`")

    c1, c2, c3, c4, c5 = st.columns(5)
    chg = mkt.get("change_rate")
    with c1: st.metric("最新价", f"{mkt.get('last_done', '-')}", delta=f"{chg:+.2f}%" if chg else None)
    with c2: st.metric("PE(TTM)", f"{fund.get('pe_ttm', '-')}")
    with c3: st.metric("PB", f"{fund.get('pb', '-')}")
    mv = fund.get("total_market_value")
    with c4: st.metric("市值(亿)", f"{float(mv)/1e8:.0f}" if mv else "-")
    div = fund.get("dividend_ratio_ttm")
    with c5: st.metric("股息率", f"{div:.2f}%" if div else "-")

    c1, c2, c3, c4 = st.columns(4)
    with c1: st.metric("EPS(TTM)", f"{fund.get('eps_ttm', '-')}")
    with c2: st.metric("BPS", f"{fund.get('bps', '-')}")
    ytd = mkt.get("ytd_change_rate")
    with c3: st.metric("YTD", f"{ytd:+.2f}%" if ytd else "-")
    to = mkt.get("turnover")
    with c4: st.metric("成交额(亿)", f"{float(to)/1e8:.2f}" if to else "-")

    st.divider()
    st.subheader("💰 估值")
    if val.get("verdict"):
        margin = val.get("margin_of_safety")
        if margin is not None:
            emoji = "🟢" if margin > 0.1 else ("🟡" if margin > -0.1 else "🔴")
            st.markdown(f"### {emoji} {val['verdict']}（安全边际 {margin*100:+.1f}%）")

        with st.expander("各模型详情"):
            st.write(f"类型: {val.get('stock_type')}, 公允价: {val.get('composite_fair_price')}")
            for key, m in val.get("models", {}).items():
                st.write(f"- **{m.get('model', key)}**: {m.get('status', '-')}")

    # ── 财报上传 & Claude 分析 ──
    st.divider()
    st.subheader("📄 财报分析（Claude Code）")

    report_dir = Path(__file__).resolve().parent.parent / "data" / "reports" / code.replace(".", "_")
    existing = list(report_dir.glob("*")) if report_dir.exists() else []
    if existing:
        st.caption(f"已上传: {', '.join(f.name for f in existing)}")

    uploaded = st.file_uploader(
        "上传财报（PDF/Excel/CSV/文本）",
        type=["pdf", "xlsx", "csv", "txt"],
        key=f"upload_{code}",
        help="上传利润表、资产负债表、现金流量表等财报文件",
    )

    if uploaded:
        report_dir.mkdir(parents=True, exist_ok=True)
        save_path = report_dir / uploaded.name
        save_path.write_bytes(uploaded.read())
        st.success(f"已保存: {uploaded.name}")

    if st.button("🤖 Claude 深度估值分析", type="secondary", help="使用Claude Code读取财报+市场数据，输出完整估值报告"):
        # 检查是否有之前的分析结果
        analysis_file = Path(__file__).resolve().parent.parent / "data" / f"analysis_{code.replace('.', '_')}.json"
        if analysis_file.exists():
            with open(analysis_file) as f:
                prev = json.loads(f.read())
            if st.button("查看上次分析结果"):
                st.json(prev)
        else:
            st.info("💡 在服务器终端运行以下命令触发 Claude 分析：")
            cmd = f"cd {Path(__file__).resolve().parent.parent} && python scripts/analyze_report.py --symbol {code}"
            if existing:
                report_path = str(existing[0])
                cmd += f" --report {report_path}"
            st.code(cmd, language="bash")
            st.caption("Claude Code 会读取财报 + 实时数据，使用 valuation-analysis 技能输出结构化估值报告（JSON）")


# ═══════════════════════════════════════════════
# 页面：异动扫描
# ═══════════════════════════════════════════════

def render_scanner():
    scan_limit = st.selectbox("扫描范围", [100, 300, 500, 1000], index=1)
    if st.button("🔍 开始扫描", type="primary", use_container_width=True):
        with st.spinner(f"扫描前 {scan_limit} 只..."):
            try:
                result = fetch_scanner(scan_limit)
            except Exception as e:
                st.error(f"扫描失败: {e}")
                return

        lud = result["limit_up_down"]
        st.subheader(f"🔴🟢 涨跌停 ({len(lud)} 只)")
        if lud:
            rows = [{"代码": s["symbol"], "类型": s["type"], "涨跌": f"{s['change_rate']:+.2f}%"} for s in lud[:15]]
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        else:
            st.caption("无")

        shadow = result["long_lower_shadow"]
        st.subheader(f"📏 长下影线 ({len(shadow)} 只)")
        if shadow:
            rows = [{"代码": s["symbol"], "下影占比": f"{s['lower_shadow_pct']:.0f}%", "翻红": "🔴" if s["turned_red"] else "-"} for s in shadow[:15]]
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        else:
            st.caption("无")

        vol = result["sudden_volume"]
        st.subheader(f"📊 放量 ({len(vol)} 只)")
        if vol:
            rows = [{"代码": s["symbol"], "量比": f"{s['volume_ratio']:.1f}倍", "涨跌": f"{s.get('change_rate', 0) or 0:+.2f}%"} for s in vol[:15]]
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        else:
            st.caption("无")
    else:
        st.info("👆 点击按钮开始扫描")


# ═══════════════════════════════════════════════
# 页面：龙虎榜
# ═══════════════════════════════════════════════

def render_lhb():
    st.subheader("🐉 龙虎榜 — 涨停板聚焦")
    st.caption(f"数据: {cache_age_str('lhb_snapshot.json')} | 每30分钟自动刷新")

    try:
        df, inst = fetch_lhb()
    except Exception as e:
        st.error(f"加载失败: {e}")
        return

    if "reason" not in df.columns or len(df) == 0:
        st.caption("无数据")
        return

    # 筛选涨停相关
    limit_up = df[df["reason"].str.contains("涨幅|涨停", na=False)]

    st.metric("涨停板上榜数", f"{len(limit_up)} 只")

    show_inst = st.checkbox("只看机构参与", value=True)
    if show_inst and "analysis" in limit_up.columns:
        limit_up = limit_up[limit_up["analysis"].str.contains("机构", na=False)]

    if len(limit_up) == 0:
        st.caption("无符合条件的数据")
        return

    display = limit_up.nlargest(min(20, len(limit_up)), "net_buy")

    st.subheader(f"📋 涨停板龙虎榜（{len(display)} 条，点击展开详情）")

    for idx, (_, r) in enumerate(display.iterrows()):
        sym = r.get("symbol", "?")
        name = r.get("name", "?")
        date = r.get("date", "?")
        chg = r.get("change_pct", 0)
        net = (r.get("net_buy", 0) or 0) / 1e4
        buy_amt = (r.get("buy_amount", 0) or 0) / 1e4
        sell_amt = (r.get("sell_amount", 0) or 0) / 1e4
        reason = r.get("reason", "")
        analysis = r.get("analysis", "")
        lhb_turnover = (r.get("lhb_turnover", 0) or 0) / 1e4
        total_turnover = (r.get("total_turnover", 0) or 0) / 1e4
        float_mv = (r.get("float_market_value", 0) or 0) / 1e8
        turnover_rate = r.get("turnover_rate", 0)
        ret_1d = r.get("ret_1d")
        ret_2d = r.get("ret_2d")
        ret_5d = r.get("ret_5d")

        # 标签
        if "连续三个交易日内" in str(reason) and "涨幅" in str(reason):
            tag = "🔥 连板"
        elif "日涨幅" in str(reason):
            tag = "📈 涨停"
        elif "日跌幅" in str(reason):
            tag = "📉 跌停"
        elif "换手" in str(reason):
            tag = "🔄 高换手"
        elif "振幅" in str(reason):
            tag = "↕️ 高振幅"
        else:
            tag = "📋"

        sign = "+" if net > 0 else ""
        net_color = "#ef5350" if net > 0 else "#26a69a"

        with st.expander(f"{tag} {sym} {name} | 涨跌{chg:+.2f}% | 净买{sign}{net:.0f}万 | {str(reason)[:50]}", expanded=(idx == 0)):
            c1, c2, c3 = st.columns(3)
            with c1:
                st.metric("涨跌幅", f"{chg:+.2f}%")
                st.metric("收盘价", f"{r.get('close', '-')}")
                st.metric("上榜日期", str(date))
            with c2:
                st.metric("龙虎榜净买额", f"{sign}{net:.0f}万", delta_color="normal")
                st.metric("龙虎榜买入额", f"{buy_amt:.0f}万")
                st.metric("龙虎榜卖出额", f"{sell_amt:.0f}万")
            with c3:
                st.metric("流通市值", f"{float_mv:.1f}亿")
                st.metric("换手率", f"{turnover_rate:.2f}%")
                lhb_pct = (lhb_turnover / total_turnover * 100) if total_turnover > 0 else 0
                st.metric("龙虎榜占比", f"{lhb_pct:.1f}%")

            st.markdown(f"**解读**: {analysis}")
            st.markdown(f"**上榜原因**: {reason}")

            # 上榜后表现
            rets = []
            if ret_1d is not None and not (isinstance(ret_1d, float) and ret_1d != ret_1d):
                rets.append(f"T+1: {ret_1d:+.2f}%")
            if ret_2d is not None and not (isinstance(ret_2d, float) and ret_2d != ret_2d):
                rets.append(f"T+2: {ret_2d:+.2f}%")
            if ret_5d is not None and not (isinstance(ret_5d, float) and ret_5d != ret_5d):
                rets.append(f"T+5: {ret_5d:+.2f}%")
            if rets:
                st.caption("上榜后表现: " + " | ".join(rets))

    # 底部说明
    with st.expander("📖 上榜原因详解"):
        st.markdown("""
| 原因关键词 | 含义 |
|---|---|
| 日涨幅偏离值达到7% | 当日涨跌幅超过对应指数涨跌幅7%以上 → 涨停板 |
| 日跌幅偏离值达到7% | 当日跌幅超过对应指数跌幅7%以上 → 跌停板 |
| 连续三个交易日内涨幅偏离值累计达20% | 3天累计涨超指数20% → 连板妖股 |
| 日换手率达到20% | 当日成交占总流通股20%以上 → 筹码交换活跃 |
| 日振幅达到15% | 最高最低价差超15% → 多空激烈（含天地板） |
| 无价格涨跌幅限制 | 新股上市首日 |
""")


# ═══════════════════════════════════════════════
# 页面：技术分析
# ═══════════════════════════════════════════════

@st.cache_data(ttl=600)
def fetch_technical_scan(top_n: int = 200, scan_type: str = "oversold"):
    """获取市值前 N 股票的技术指标扫描。"""
    from backend.data.fetcher import get_fetcher
    from backend.models.technical import scan_oversold, scan_overbought

    fetcher = get_fetcher()
    stocks = fetcher.get_all_cn_stocks()

    # 先取市值排序（用缓存数据）
    all_data = []
    batch_size = 150
    symbols = [s["symbol"] for s in stocks]
    for i in range(0, min(len(symbols), 2000), batch_size):
        batch = symbols[i:i + batch_size]
        try:
            results = fetcher.get_calc_indexes(batch)
            all_data.extend(results)
        except Exception:
            continue

    valid = [d for d in all_data if d.get("total_market_value")]
    valid.sort(key=lambda x: x.get("total_market_value", 0), reverse=True)
    top_symbols = [d["symbol"] for d in valid[:top_n]]

    st.info(f"正在对市值前 {len(top_symbols)} 只股票做技术分析...（约需 1-2 分钟）")

    if scan_type == "oversold":
        return scan_oversold(top_symbols)
    else:
        return scan_overbought(top_symbols)


def render_technical():
    st.subheader("📈 技术分析 — 超跌/超买扫描")

    scan_type = st.radio("扫描类型", ["超跌(底部信号)", "超买(顶部信号)"], horizontal=True)
    top_n = st.slider("扫描范围（市值前N）", 50, 300, 150, 50, key="tech_n")

    if st.button("🔍 开始技术扫描", type="primary", use_container_width=True):
        stype = "oversold" if "超跌" in scan_type else "overbought"
        with st.spinner(f"扫描中...（逐只计算K线指标）"):
            try:
                hits = fetch_technical_scan(top_n, stype)
            except Exception as e:
                st.error(f"扫描失败: {e}")
                return

        if not hits:
            st.success("未发现符合条件的信号")
            return

        st.subheader(f"📊 信号列表（{len(hits)} 只，按信号强度排序）")

        # 加估值安全边际
        from backend.models.valuation import comprehensive_valuation
        name_map = {}
        try:
            fetcher = __import__('backend.data.fetcher', fromlist=['get_fetcher']).get_fetcher()
            stocks = fetcher.get_all_cn_stocks()
            name_map = {s["symbol"]: s["name_cn"] for s in stocks}
        except Exception:
            pass

        rows = []
        for h in hits[:20]:
            sym = h["symbol"]
            name = name_map.get(sym, sym)
            signals_str = " · ".join(h.get("signals", []))
            rsi_str = f"{h['rsi']:.0f}" if h.get("rsi") else "-"
            bb_str = f"{h['bb_position']:.0f}%" if h.get("bb_position") else "-"
            kdj_str = f"{h['kdj_k']:.0f}" if h.get("kdj_k") else "-"
            chg5_str = f"{h['change_5d']:+.1f}%" if h.get("change_5d") else "-"

            rows.append({
                "代码": sym,
                "名称": name,
                "信号强度": "⭐" * h["score"],
                "RSI": rsi_str,
                "布林%": bb_str,
                "K": kdj_str,
                "5日": chg5_str,
                "均线": h.get("ma_trend", "-"),
                "信号详情": signals_str,
            })

        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True, height=650)

        # 提示：估值需要手动查询
        st.info("💡 点击上方「🔍 个股」tab，输入代码查看完整估值和安全边际")
    else:
        st.info("👆 点击按钮开始扫描。会逐只拉取K线计算RSI/MACD/布林/KDJ/均线。")
        st.caption("超跌条件（2个以上共振）：RSI<30 / 布林触下轨 / K<20 / 空头排列 / 5日跌>10%")


# ═══════════════════════════════════════════════
# 路由
# ═══════════════════════════════════════════════

with tabs[0]: render_market_overview()
with tabs[1]: render_sector()
with tabs[2]: render_stock()
with tabs[3]: render_scanner()
with tabs[4]: render_lhb()
with tabs[5]: render_technical()
