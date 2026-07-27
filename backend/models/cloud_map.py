"""大盘云图 — ECharts 交互式 Treemap。

参考实现:
- FrankBGao/HeatMap_Echart_for_TuShare (GitHub)
- 东方财富大盘云图 https://quote.eastmoney.com/

核心设计:
- 矩形面积 = 板块/个股在全局中的市值/成交额占比
- 矩形颜色 = 加权涨跌幅（红涨绿跌，白平盘）
- 点击板块 → 下钻个股（需行业分类数据）
"""
import json
import math
from loguru import logger


def build_echarts_cloud_map(
    sectors: list[dict],
    width: str = "100%",
    height: str = "600px",
    sector_stocks: dict[str, list[dict]] | None = None,
) -> str:
    """
    构建 ECharts 交互式云图 HTML。

    Args:
        sectors: [{"name": "食品饮料", "change_rate": 1.5, "market_cap": 5e12, "turnover": 4.1e10}, ...]
                  market_cap 决定面积（优先），turnover 为 fallback
        sector_stocks: {"食品饮料": [{"symbol":"600519","name":"茅台","change_rate":-0.6,"market_cap":2e12},...]}
                       不传则板块不可下钻
    """
    if not sectors:
        return _error_html("暂无板块数据")

    # 用市值决定面积，没有市值则用成交额
    all_sizes = [s.get("market_cap") or s.get("turnover") or 1e8 for s in sectors]
    all_changes = [s.get("change_rate") or 0 for s in sectors]
    if sector_stocks:
        for stks in sector_stocks.values():
            for stk in (stks or [])[:30]:
                all_changes.append(stk.get("change_rate") or 0)

    max_abs_chg = max(abs(min(all_changes)), abs(max(all_changes)), 0.01)

    # 构建 treemap 数据
    treemap_data = []
    for i, s in enumerate(sectors):
        name = s.get("name", f"板块{i}")
        size = all_sizes[i]
        chg = all_changes[i]

        children = None
        if sector_stocks and name in sector_stocks:
            children = []
            for stk in (sector_stocks[name] or [])[:30]:
                children.append({
                    "name": stk.get("name", stk.get("symbol", "?")),
                    "value": stk.get("market_cap") or stk.get("turnover") or 1e6,
                    "change_rate": stk.get("change_rate") or 0,
                })

        treemap_data.append({
            "name": name,
            "value": size,
            "change_rate": chg,
            "children": children,
        })

    return _render_html(treemap_data, max_abs_chg, width, height)


def _error_html(msg: str) -> str:
    return f"<html><body style='background:#0E1117;color:#aaa;display:flex;align-items:center;justify-content:center;height:100%'><p>{msg}</p></body></html>"


def _render_html(
    treemap_data: list[dict],
    max_abs_chg: float,
    width: str,
    height: str,
) -> str:
    """渲染 ECharts 交互 treemap HTML。"""

    data_json = json.dumps(treemap_data, ensure_ascii=False)

    html = f'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<script src="https://cdn.bootcdn.net/ajax/libs/echarts/5.4.3/echarts.min.js"></script>
<style>
  *{{margin:0;padding:0;box-sizing:border-box}}
  body{{background:#0E1117;font-family:-apple-system,BlinkMacSystemFont,"Noto Sans CJK SC","PingFang SC",sans-serif;overflow:hidden}}
  #chart{{width:{width};height:{height}}}
  #breadcrumb{{color:#aaa;padding:6px 10px;font-size:12px;min-height:22px;line-height:22px;user-select:none}}
  #breadcrumb .link{{color:#4FC3F7;cursor:pointer}}
  #breadcrumb .link:hover{{text-decoration:underline}}
</style>
</head>
<body>
<div id="breadcrumb"></div>
<div id="chart"></div>
<script>
var rawData = {data_json};
var maxAbsChg = {max_abs_chg};
var currentLevel = 0;

// --- 给每个节点预计算颜色 ---
function applyColors(nodes) {{
    nodes.forEach(function(n) {{
        var chg = n.change_rate || 0;
        var r = Math.max(-1, Math.min(1, chg / maxAbsChg));
        var R, G, B;
        if (r > 0.002) {{
            var s = Math.pow(Math.abs(r), 0.55);
            R = Math.round(210 + 35 * s);
            G = Math.round(80 + 140 * (1 - s));
            B = Math.round(60 + 130 * (1 - s));
        }} else if (r < -0.002) {{
            var s = Math.pow(Math.abs(r), 0.55);
            R = Math.round(70 + 130 * (1 - s));
            G = Math.round(175 + 55 * s);
            B = Math.round(70 + 110 * (1 - s));
        }} else {{
            R = 185; G = 185; B = 185;
        }}
        n.itemStyle = {{ color: 'rgb(' + R + ',' + G + ',' + B + ')' }};
        if (n.children) applyColors(n.children);
    }});
}}
applyColors(rawData);

// --- 构建 ECharts 配置 ---
function buildOption(data, drillable) {{
    return {{
        tooltip: {{
            backgroundColor: 'rgba(20,22,28,0.95)',
            borderColor: '#333',
            textStyle: {{ color: '#ddd', fontSize: 12 }},
            formatter: function(p) {{
                if (!p.data || !p.data.name) return '';
                var chg = p.data.change_rate || 0;
                var sign = chg > 0 ? '+' : '';
                var val = p.value || 0;
                var valStr = val >= 1e8 ? (val/1e8).toFixed(1)+'亿'
                           : val >= 1e4 ? (val/1e4).toFixed(0)+'万'
                           : val.toFixed(0);
                var tip = '<b>' + p.data.name + '</b><br/>'
                        + '涨跌: <span style="color:' + (chg>=0?'#ef5350':'#26a69a') + ';font-weight:bold">' + sign + chg.toFixed(2) + '%</span><br/>'
                        + '规模: ' + valStr;
                if (drillable) {{
                    tip += '<br/><span style="color:#888;font-size:11px">🖱 点击查看个股 →</span>';
                }}
                return tip;
            }}
        }},
        series: [{{
            type: 'treemap',
            width: '100%',
            height: '100%',
            roam: false,
            nodeClick: 'link',
            breadcrumb: {{ show: false }},
            squareRatio: 1.0,
            label: {{
                show: true,
                position: 'insideTopLeft',
                distance: 4,
                fontSize: 13,
                fontWeight: 'bold',
                color: '#fff',
                textShadowBlur: 3,
                textShadowColor: 'rgba(0,0,0,0.6)',
                formatter: function(p) {{
                    var chg = p.data.change_rate || 0;
                    var sign = chg > 0 ? '+' : '';
                    var n = p.name || '';
                    if (n.length > 7) n = n.substring(0,6)+'…';
                    return n + '\\n' + sign + chg.toFixed(1) + '%';
                }}
            }},
            itemStyle: {{
                borderColor: '#0E1117',
                borderWidth: 2,
                gapWidth: 2,
            }},
            levels: [
                {{ itemStyle: {{ borderWidth: 3, gapWidth: 3 }} }},
                {{ itemStyle: {{ borderWidth: 1, gapWidth: 1 }}, label: {{ fontSize: 10 }} }}
            ],
            data: data,
        }}]
    }};
}}

// --- 初始化 ---
var chart = echarts.init(document.getElementById('chart'), 'dark');
chart.setOption(buildOption(rawData, true));

function updateBreadcrumb(level, name) {{
    var bc = document.getElementById('breadcrumb');
    if (level === 0) {{
        bc.innerHTML = '<span class="link" onclick="drillUp()">📊 全部板块</span>';
    }} else {{
        bc.innerHTML = '<span class="link" onclick="drillUp()">📊 全部板块</span> &gt; <b>' + name + '</b>';
    }}
}}
updateBreadcrumb(0);

// --- 下钻 ---
chart.on('click', function(params) {{
    if (currentLevel === 0 && params.data) {{
        if (params.data.children && params.data.children.length > 0) {{
            currentLevel = 1;
            chart.setOption(buildOption(params.data.children, false), true);
            updateBreadcrumb(1, params.data.name);
        }}
    }}
}});

function drillUp() {{
    if (currentLevel === 1) {{
        currentLevel = 0;
        chart.setOption(buildOption(rawData, true), true);
        updateBreadcrumb(0);
    }}
}}

window.addEventListener('resize', function(){{ chart.resize(); }});
</script>
</body>
</html>'''
    return html


def generate_stock_level_cloud(
    stocks: list[dict],
    group_by: str = "sector",
    width: str = "100%",
    height: str = "600px",
) -> str:
    """
    个股级云图 — 所有股票作为 treemap 叶子。
    需要行业分类数据。

    Args:
        stocks: [{"symbol":"600519","name":"茅台","sector":"食品饮料","change_rate":-0.6,"market_cap":2e12},...]
    """
    if not stocks:
        return _error_html("暂无所选板块的个股数据")

    sectors = {}
    for s in stocks:
        sec = s.get(group_by, "其他")
        sectors.setdefault(sec, []).append(s)

    sector_list = []
    stock_map = {}
    for sec_name, stks in sectors.items():
        total_cap = sum(stk.get("market_cap") or stk.get("turnover") or 0 for stk in stks)
        total_chg_num = sum(
            (stk.get("change_rate") or 0) * (stk.get("market_cap") or stk.get("turnover") or 0)
            for stk in stks
        )
        weighted_chg = total_chg_num / total_cap if total_cap > 0 else 0

        sector_list.append({
            "name": sec_name,
            "value": total_cap,
            "change_rate": round(weighted_chg, 4),
        })
        stock_map[sec_name] = [
            {
                "name": stk.get("name", stk.get("symbol", "?")),
                "value": stk.get("market_cap") or stk.get("turnover") or 1e6,
                "change_rate": stk.get("change_rate") or 0,
            }
            for stk in stks[:20]
        ]

    return build_echarts_cloud_map(sector_list, width, height, stock_map)
