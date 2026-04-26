#!/bin/bash
# 双击启动器（Mac）
# 首次运行会装依赖，之后直接启动
set -e
cd "$(dirname "$0")"

clear
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "   周子AI · 流量数据管理系统  启动中..."
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

if ! command -v python3 &> /dev/null; then
    echo "❌ 未找到 python3，请先安装：https://www.python.org/downloads/"
    read -p "按回车退出..."
    exit 1
fi

# 首次运行装依赖
if ! python3 -c "import flask, yaml, openpyxl" &> /dev/null; then
    echo "→ 首次运行，正在安装依赖（约 30 秒）..."
    python3 -m pip install --user -r requirements.txt --quiet
fi

echo ""
echo "✅ 启动中，浏览器应会自动打开..."
echo "   （Ctrl+C 可停止服务）"
echo ""

# 延迟 1 秒后自动打开浏览器
( sleep 1 && open "http://localhost:8000" ) &

python3 app.py
