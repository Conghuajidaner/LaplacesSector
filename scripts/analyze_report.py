#!/usr/bin/env python3
"""
Claude Code 估值分析触发器。

用法:
  python scripts/analyze_report.py --symbol 600519.SH [--report data/reports/600519_2025.pdf]

工作流:
  1. 读取财报文件（PDF/文本）
  2. 从缓存读取实时市场数据
  3. 组装 prompt 调用 Claude Code
  4. Claude Code 使用 .claude/skills/valuation-analysis.md 技能
  5. 输出结构化估值报告 JSON
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))


def build_prompt(symbol: str, report_path: str | None = None) -> str:
    """组装给 Claude Code 的完整 prompt。"""

    # 1. 读取实时市场数据
    stock_data = _get_stock_data(symbol)

    # 2. 基础 prompt
    parts = [
        "请使用 valuation-analysis 技能，对以下股票进行完整估值分析。",
        "",
        f"## 目标股票: {symbol}",
        "",
        "## 实时市场数据",
        "```json",
        json.dumps(stock_data, ensure_ascii=False, indent=2),
        "```",
    ]

    # 3. 财报数据（如果有）
    if report_path:
        report_file = Path(report_path)
        if report_file.exists():
            if report_file.suffix.lower() == ".pdf":
                parts.append(f"\n## 财报数据\n请读取以下财报文件: {report_path}")
            else:
                report_text = report_file.read_text()
                parts.extend([
                    "\n## 财报数据",
                    "```",
                    report_text[:8000],  # 限制长度
                    "```",
                ])
    else:
        # 检查是否有该股票的财报目录
        report_dir = PROJECT_ROOT / "data" / "reports" / symbol.replace(".", "_")
        if report_dir.exists():
            files = list(report_dir.glob("*"))
            if files:
                parts.append(f"\n## 财报文件\n以下财报文件可用: {[f.name for f in files]}")
                parts.append("请读取上述文件中的财务数据。")

    parts.extend([
        "",
        "## 要求",
        "- 使用 valuation-analysis 技能进行完整分析",
        "- 输出结构化 JSON（包含 financial_summary, valuation, trend, verdict）",
        "- 如果财报数据不足，诚实标注 confidence 和 data_quality",
        "- 给出明确的公允价区间和操作建议",
    ])

    return "\n".join(parts)


def _get_stock_data(symbol: str) -> dict:
    """从缓存获取股票的实时市场数据。"""
    cache_path = PROJECT_ROOT / "data" / "stock_snapshot.json"
    if not cache_path.exists():
        return {"error": "无市场数据缓存，请先运行 sync.py"}

    with open(cache_path) as f:
        data = json.load(f)

    for s in data.get("stocks", []):
        if s.get("symbol") == symbol:
            return {
                "symbol": s["symbol"],
                "name": s.get("name"),
                "change_rate": s.get("change_rate"),
                "ytd_change_rate": s.get("ytd_change_rate"),
                "pe_ttm": s.get("pe_ttm"),
                "pb": s.get("pb"),
                "market_cap": s.get("market_cap"),
                "turnover": s.get("turnover"),
                "turnover_rate": s.get("turnover_rate"),
                "dividend_ratio": s.get("dividend_ratio"),
            }

    return {"error": f"缓存中未找到 {symbol}"}


def run_claude_analysis(symbol: str, report_path: str | None = None, output: str | None = None):
    """
    调用 Claude Code 进行估值分析。

    需要确保:
    - Claude Code CLI 已安装可用
    - 当前目录是 LaplacesSector 项目根目录
    - .claude/skills/valuation-analysis.md 已存在
    """
    prompt = build_prompt(symbol, report_path)
    prompt_file = PROJECT_ROOT / "data" / f"prompt_{symbol.replace('.', '_')}.txt"
    prompt_file.parent.mkdir(exist_ok=True)
    prompt_file.write_text(prompt)

    cmd = [
        "claude",
        "-p", prompt,
        "--skill", "valuation-analysis",
        "--output-format", "json",
    ]

    print(f"🚀 调用 Claude Code 分析 {symbol}...")
    print(f"   命令: claude -p <prompt> --skill valuation-analysis")
    print(f"   Prompt 已保存: {prompt_file}")
    print()

    try:
        result = subprocess.run(cmd, capture_output=True, text=True, cwd=str(PROJECT_ROOT), timeout=300)
        if result.returncode != 0:
            print(f"❌ Claude Code 返回非零: {result.returncode}")
            print(f"   stderr: {result.stderr[:500]}")
            return None

        # 尝试解析 JSON 输出
        json_str = result.stdout.strip()
        try:
            analysis = json.loads(json_str)
        except json.JSONDecodeError:
            # 可能夹带了其他文本，尝试提取 JSON 块
            import re
            match = re.search(r'```json\s*([\s\S]*?)\s*```', json_str)
            if match:
                analysis = json.loads(match.group(1))
            else:
                # 保存原始输出
                analysis = {"raw_output": json_str, "parse_error": True}

        # 保存结果
        out_path = Path(output) if output else PROJECT_ROOT / "data" / f"analysis_{symbol.replace('.', '_')}.json"
        out_path.write_text(json.dumps(analysis, ensure_ascii=False, indent=2))
        print(f"✅ 分析结果已保存: {out_path}")

        return analysis

    except subprocess.TimeoutExpired:
        print("❌ Claude Code 超时（300s）")
        return None
    except FileNotFoundError:
        print("❌ 未找到 claude CLI，请确认已安装 Claude Code")
        return None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Claude Code 估值分析触发器")
    parser.add_argument("--symbol", required=True, help="股票代码，如 600519.SH")
    parser.add_argument("--report", help="财报文件路径")
    parser.add_argument("--output", help="输出 JSON 路径")
    args = parser.parse_args()

    run_claude_analysis(args.symbol, args.report, args.output)
