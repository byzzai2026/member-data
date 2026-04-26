#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
═══════════════════════════════════════════════════════
  周子AI · 流量数据管理系统 · 核心服务
═══════════════════════════════════════════════════════
一个文件搞定所有后端逻辑，后期想改哪里都能直接定位。

目录说明：
  app.py          ← 你正在看
  config.yaml     ← 配置（目标/团队/管理员密码）
  data.db         ← SQLite 数据库（首次运行自动创建）
  templates/      ← 页面模板（改 UI 在这里）
  static/         ← 样式和 JS

路由总览（后期加功能直接照这个格式加就行）：
  /              → 大屏仪表盘
  /form/account  → 学员账号报备表单
  /form/video    → 学员每日视频提交
  /form/credit   → 学员每日客资填报
  /admin         → 管理员后台（看全量数据+导出）
  /api/stats     → 仪表盘数据（JSON）
"""

import os
import sqlite3
import io
import csv
from datetime import datetime, date
from functools import wraps

import yaml
from flask import (
    Flask, render_template, request, redirect, url_for,
    jsonify, session, send_file, flash
)

from llm import generate_copies

# ─────────────────────────────────────────────
# 初始化
# ─────────────────────────────────────────────
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
# Zeabur 环境下：DB_PATH 指向持久化卷的挂载路径，避免重启丢数据
DB_PATH = os.environ.get("DB_PATH") or os.path.join(BASE_DIR, "data.db")
CFG_PATH = os.path.join(BASE_DIR, "config.yaml")


def load_config():
    with open(CFG_PATH, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


CFG = load_config()

# 环境变量覆盖敏感配置（生产环境用环境变量更安全）
if os.environ.get("DEEPSEEK_API_KEY"):
    CFG["deepseek_api_key"] = os.environ["DEEPSEEK_API_KEY"]
if os.environ.get("ADMIN_PASSWORD"):
    CFG["admin_password"] = os.environ["ADMIN_PASSWORD"]

app = Flask(__name__, template_folder="templates", static_folder="static")
app.secret_key = "byzzai-" + CFG.get("admin_password", "change-me")


# 全局注入 cfg 到所有模板，省得每次 render_template 都传
@app.context_processor
def inject_cfg():
    return {"cfg": CFG}


# ─────────────────────────────────────────────
# 数据库：建表 / 连接
# ─────────────────────────────────────────────
def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    """首次启动时自动建表。已有表不重建。"""
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS accounts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            name TEXT NOT NULL,              -- 运营人姓名
            team TEXT NOT NULL,              -- 归属小组
            platform TEXT NOT NULL,          -- 平台（抖音/视频号/快手）
            account_name TEXT,               -- 账号昵称
            account_id TEXT,                 -- 账号ID
            profile_url TEXT,                -- 主页链接
            followers INTEGER DEFAULT 0,     -- 粉丝数
            attribution TEXT,                -- 归因ID（BZBB/YWBB/OPC1/OPC2/JASI）
            note TEXT
        );

        CREATE TABLE IF NOT EXISTS videos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            record_date DATE NOT NULL,       -- 数据归属日期
            name TEXT NOT NULL,
            team TEXT NOT NULL,
            douyin_count INTEGER DEFAULT 0,  -- 当日抖音发布数
            shipinhao_count INTEGER DEFAULT 0, -- 当日视频号发布数
            kuaishou_count INTEGER DEFAULT 0,  -- 当日快手发布数
            note TEXT
        );

        CREATE TABLE IF NOT EXISTS credits (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            record_date DATE NOT NULL,
            name TEXT NOT NULL,
            team TEXT NOT NULL,
            count INTEGER DEFAULT 0,         -- 当日引流到企微的客资人数
            note TEXT
        );

        CREATE INDEX IF NOT EXISTS idx_videos_date ON videos(record_date);
        CREATE INDEX IF NOT EXISTS idx_videos_name ON videos(name);
        CREATE INDEX IF NOT EXISTS idx_credits_date ON credits(record_date);
        CREATE INDEX IF NOT EXISTS idx_credits_name ON credits(name);

        -- ──── AI 文案智能体相关表 ────
        CREATE TABLE IF NOT EXISTS profiles (
            name TEXT PRIMARY KEY,           -- 学员姓名（唯一）
            age_range TEXT,                  -- 年龄段
            hometown TEXT,                   -- 家乡/城市
            career TEXT,                     -- 过往职业/经历
            strengths TEXT,                  -- 擅长话题
            style TEXT,                      -- 出镜风格
            interests TEXT,                  -- 其他兴趣
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS copies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            for_name TEXT,                   -- 专属给谁
            for_date DATE,                   -- 属于哪天
            platform TEXT,                   -- 抖音/视频号/快手
            hook TEXT,
            content TEXT,
            cta TEXT,
            tags TEXT,
            source TEXT,                     -- llm / mock
            used INTEGER DEFAULT 0,          -- 学员是否用过
            note TEXT
        );

        CREATE TABLE IF NOT EXISTS hot_samples (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            content TEXT NOT NULL,           -- 爆款文案/标题
            platform TEXT,
            likes INTEGER DEFAULT 0,
            active INTEGER DEFAULT 1,        -- 是否参与生成
            note TEXT
        );

        CREATE INDEX IF NOT EXISTS idx_copies_for ON copies(for_name, for_date);
        """)


init_db()


# ─────────────────────────────────────────────
# 工具函数
# ─────────────────────────────────────────────
def today_str():
    return date.today().isoformat()


def days_until_deadline():
    deadline = datetime.strptime(CFG["goal"]["deadline"], "%Y-%m-%d").date()
    return (deadline - date.today()).days


def admin_required(f):
    @wraps(f)
    def wrap(*args, **kwargs):
        if not session.get("admin"):
            return redirect(url_for("admin_login", next=request.path))
        return f(*args, **kwargs)
    return wrap


# ─────────────────────────────────────────────
# 路由：仪表盘（首页 = 对全员公开的大屏）
# ─────────────────────────────────────────────
@app.route("/")
def dashboard():
    return render_template("dashboard.html", cfg=CFG)


@app.route("/api/stats")
def api_stats():
    """仪表盘数据。前端拉这个接口画图。"""
    with db() as c:
        # 累计视频数
        row = c.execute("""
            SELECT COALESCE(SUM(douyin_count + shipinhao_count + kuaishou_count), 0) AS total
            FROM videos
        """).fetchone()
        total_videos = row["total"]

        # 累计客资
        row = c.execute("SELECT COALESCE(SUM(count), 0) AS total FROM credits").fetchone()
        total_credits = row["total"]

        # 今日视频 / 客资
        today = today_str()
        row = c.execute("""
            SELECT
              COALESCE(SUM(douyin_count), 0) AS douyin,
              COALESCE(SUM(shipinhao_count), 0) AS shipinhao,
              COALESCE(SUM(kuaishou_count), 0) AS kuaishou,
              COUNT(DISTINCT name) AS creators
            FROM videos WHERE record_date = ?
        """, (today,)).fetchone()
        today_douyin = row["douyin"]
        today_shipinhao = row["shipinhao"]
        today_kuaishou = row["kuaishou"]
        today_creators = row["creators"]
        today_videos = today_douyin + today_shipinhao + today_kuaishou

        row = c.execute(
            "SELECT COALESCE(SUM(count), 0) AS total FROM credits WHERE record_date = ?",
            (today,)
        ).fetchone()
        today_credits = row["total"]

        # 个人发布 TOP 10
        top_videos = c.execute("""
            SELECT name, SUM(douyin_count + shipinhao_count + kuaishou_count) AS total
            FROM videos GROUP BY name ORDER BY total DESC LIMIT 10
        """).fetchall()

        # 个人客资 TOP 10
        top_credits = c.execute("""
            SELECT name, SUM(count) AS total
            FROM credits GROUP BY name ORDER BY total DESC LIMIT 10
        """).fetchall()

        # 近 14 天趋势
        trend_rows = c.execute("""
            SELECT record_date AS d,
                   SUM(douyin_count + shipinhao_count + kuaishou_count) AS v
            FROM videos
            WHERE record_date >= date('now', '-13 day')
            GROUP BY record_date ORDER BY record_date
        """).fetchall()
        trend_credits_rows = c.execute("""
            SELECT record_date AS d, SUM(count) AS v
            FROM credits
            WHERE record_date >= date('now', '-13 day')
            GROUP BY record_date ORDER BY record_date
        """).fetchall()

        # 按组别排行
        team_stats = c.execute("""
            SELECT team,
                   COALESCE(SUM(douyin_count + shipinhao_count + kuaishou_count), 0) AS videos,
                   COUNT(DISTINCT name) AS people
            FROM videos GROUP BY team ORDER BY videos DESC
        """).fetchall()

    tgt_v = CFG["goal"]["target_videos"]
    tgt_c = CFG["goal"]["target_credits"]
    days_left = days_until_deadline()

    return jsonify({
        "deadline": CFG["goal"]["deadline"],
        "days_left": days_left,
        "target_videos": tgt_v,
        "target_credits": tgt_c,
        "total_videos": total_videos,
        "total_credits": total_credits,
        "progress_videos": round(total_videos / tgt_v * 100, 2) if tgt_v else 0,
        "progress_credits": round(total_credits / tgt_c * 100, 2) if tgt_c else 0,
        "daily_target_videos": max((tgt_v - total_videos) // max(days_left, 1), 0),
        "daily_target_credits": max((tgt_c - total_credits) // max(days_left, 1), 0),
        "today": {
            "videos": today_videos,
            "credits": today_credits,
            "creators": today_creators,
            "by_platform": {
                "抖音": today_douyin,
                "视频号": today_shipinhao,
                "快手": today_kuaishou,
            }
        },
        "top_videos": [{"name": r["name"], "value": r["total"]} for r in top_videos],
        "top_credits": [{"name": r["name"], "value": r["total"]} for r in top_credits],
        "trend": {
            "days": [r["d"] for r in trend_rows],
            "videos": [r["v"] for r in trend_rows],
            "credits_days": [r["d"] for r in trend_credits_rows],
            "credits_values": [r["v"] for r in trend_credits_rows],
        },
        "teams": [{"name": r["team"], "videos": r["videos"], "people": r["people"]} for r in team_stats],
    })


# ─────────────────────────────────────────────
# 路由：3 个学员表单（公开，无需登录）
# ─────────────────────────────────────────────
@app.route("/form/account", methods=["GET", "POST"])
def form_account():
    if request.method == "POST":
        f = request.form
        with db() as c:
            c.execute("""
                INSERT INTO accounts(name, team, platform, account_name, account_id,
                                     profile_url, followers, attribution, note)
                VALUES(?,?,?,?,?,?,?,?,?)
            """, (
                f.get("name", "").strip(),
                f.get("team", "").strip(),
                f.get("platform", "").strip(),
                f.get("account_name", "").strip(),
                f.get("account_id", "").strip(),
                f.get("profile_url", "").strip(),
                int(f.get("followers") or 0),
                f.get("attribution", "").strip(),
                f.get("note", "").strip(),
            ))
        return render_template("form_success.html",
                               title="账号报备提交成功",
                               back_url=url_for("form_account"))
    return render_template("form_account.html", cfg=CFG)


@app.route("/form/video", methods=["GET", "POST"])
def form_video():
    if request.method == "POST":
        f = request.form
        with db() as c:
            c.execute("""
                INSERT INTO videos(record_date, name, team,
                                   douyin_count, shipinhao_count, kuaishou_count, note)
                VALUES(?,?,?,?,?,?,?)
            """, (
                f.get("record_date", today_str()),
                f.get("name", "").strip(),
                f.get("team", "").strip(),
                int(f.get("douyin_count") or 0),
                int(f.get("shipinhao_count") or 0),
                int(f.get("kuaishou_count") or 0),
                f.get("note", "").strip(),
            ))
        return render_template("form_success.html",
                               title="视频数据提交成功 · 辛苦啦",
                               back_url=url_for("form_video"))
    return render_template("form_video.html", cfg=CFG, today=today_str())


@app.route("/form/credit", methods=["GET", "POST"])
def form_credit():
    if request.method == "POST":
        f = request.form
        with db() as c:
            c.execute("""
                INSERT INTO credits(record_date, name, team, count, note)
                VALUES(?,?,?,?,?)
            """, (
                f.get("record_date", today_str()),
                f.get("name", "").strip(),
                f.get("team", "").strip(),
                int(f.get("count") or 0),
                f.get("note", "").strip(),
            ))
        return render_template("form_success.html",
                               title="今日客资已提交 · 辛苦啦",
                               back_url=url_for("form_credit"))
    return render_template("form_credit.html", cfg=CFG, today=today_str())


# ─────────────────────────────────────────────
# 路由：管理员后台（要密码）
# ─────────────────────────────────────────────
@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    error = None
    if request.method == "POST":
        if request.form.get("password") == CFG["admin_password"]:
            session["admin"] = True
            return redirect(request.args.get("next") or url_for("admin_home"))
        error = "密码错误"
    return render_template("admin_login.html", cfg=CFG, error=error)


@app.route("/admin/logout")
def admin_logout():
    session.pop("admin", None)
    return redirect(url_for("dashboard"))


@app.route("/admin")
@admin_required
def admin_home():
    with db() as c:
        counts = {
            "accounts": c.execute("SELECT COUNT(*) c FROM accounts").fetchone()["c"],
            "videos": c.execute("SELECT COUNT(*) c FROM videos").fetchone()["c"],
            "credits": c.execute("SELECT COUNT(*) c FROM credits").fetchone()["c"],
        }
        recent_videos = c.execute("""
            SELECT * FROM videos ORDER BY created_at DESC LIMIT 20
        """).fetchall()
        recent_credits = c.execute("""
            SELECT * FROM credits ORDER BY created_at DESC LIMIT 20
        """).fetchall()
    return render_template("admin.html", cfg=CFG,
                           counts=counts,
                           recent_videos=recent_videos,
                           recent_credits=recent_credits)


@app.route("/admin/export/<table>")
@admin_required
def admin_export(table):
    """导出 CSV（Excel 能直接打开）"""
    valid = {"accounts", "videos", "credits"}
    if table not in valid:
        return "未知的表名", 400
    with db() as c:
        rows = c.execute(f"SELECT * FROM {table} ORDER BY id DESC").fetchall()
    if not rows:
        return "暂无数据可导出", 200
    headers = list(rows[0].keys())
    buf = io.StringIO()
    buf.write("\ufeff")  # BOM，让 Excel 正确显示中文
    w = csv.writer(buf)
    w.writerow(headers)
    for r in rows:
        w.writerow([r[h] for h in headers])
    buf.seek(0)
    return send_file(
        io.BytesIO(buf.getvalue().encode("utf-8-sig")),
        mimetype="text/csv; charset=utf-8",
        as_attachment=True,
        download_name=f"{table}_{today_str()}.csv",
    )


# ═════════════════════════════════════════════
# AI 文案智能体路由
# ═════════════════════════════════════════════

AGE_RANGES = ["< 45", "45-55", "55-65", "65+"]
STYLES = ["温和亲切", "真实故事", "理性干货", "激励鼓舞", "幽默活泼"]


@app.route("/profile/setup", methods=["GET", "POST"])
def profile_setup():
    """学员个人画像 · 8 题 · 填一次就行"""
    if request.method == "POST":
        f = request.form
        name = f.get("name", "").strip()
        if not name:
            flash("请填姓名", "error")
            return redirect(url_for("profile_setup"))
        with db() as c:
            c.execute("""
                INSERT INTO profiles(name, age_range, hometown, career,
                                     strengths, style, interests, updated_at)
                VALUES(?,?,?,?,?,?,?,CURRENT_TIMESTAMP)
                ON CONFLICT(name) DO UPDATE SET
                    age_range=excluded.age_range,
                    hometown=excluded.hometown,
                    career=excluded.career,
                    strengths=excluded.strengths,
                    style=excluded.style,
                    interests=excluded.interests,
                    updated_at=CURRENT_TIMESTAMP
            """, (
                name,
                f.get("age_range", ""),
                f.get("hometown", ""),
                f.get("career", ""),
                f.get("strengths", ""),
                f.get("style", ""),
                f.get("interests", ""),
            ))
        return redirect(url_for("copy_today", name=name))

    # GET：查是否已有，有就预填
    name = request.args.get("name", "").strip()
    existing = None
    if name:
        with db() as c:
            row = c.execute("SELECT * FROM profiles WHERE name=?", (name,)).fetchone()
            existing = dict(row) if row else None
    return render_template("profile_setup.html",
                           existing=existing,
                           age_ranges=AGE_RANGES,
                           styles=STYLES)


@app.route("/copy/today")
def copy_today():
    """今日专属文案 · 先查缓存，没有就调 LLM 生成"""
    name = request.args.get("name", "").strip()
    if not name:
        return render_template("copy_enter_name.html")

    with db() as c:
        profile = c.execute("SELECT * FROM profiles WHERE name=?", (name,)).fetchone()
        if not profile:
            # 没画像 → 去填画像
            return redirect(url_for("profile_setup", name=name))
        profile = dict(profile)

        today = today_str()
        # 先查缓存
        rows = c.execute("""
            SELECT * FROM copies WHERE for_name=? AND for_date=?
            ORDER BY id ASC
        """, (name, today)).fetchall()
        cached = [dict(r) for r in rows]

    if not cached:
        # 生成一批（新鲜货）
        cached = _generate_and_save(name, profile, today)

    # 计算今日已用额度
    quota = CFG.get("copy_daily_quota", 3)
    used_batches = len(set(r["created_at"][:19] for r in cached)) if cached else 0

    return render_template("copy_today.html",
                           copies=cached,
                           profile=profile,
                           name=name,
                           today=today,
                           quota=quota,
                           used_batches=used_batches)


@app.route("/copy/refresh")
def copy_refresh():
    """刷新：再生成一批（受额度限制）"""
    name = request.args.get("name", "").strip()
    if not name:
        return redirect(url_for("copy_today"))

    with db() as c:
        profile = c.execute("SELECT * FROM profiles WHERE name=?", (name,)).fetchone()
        if not profile:
            return redirect(url_for("profile_setup", name=name))
        profile = dict(profile)

        today = today_str()
        existing = c.execute(
            "SELECT COUNT(DISTINCT substr(created_at, 1, 19)) AS n FROM copies WHERE for_name=? AND for_date=?",
            (name, today)
        ).fetchone()["n"]

    quota = CFG.get("copy_daily_quota", 3)
    if existing >= quota:
        return render_template("copy_quota_exceeded.html", name=name, quota=quota)

    _generate_and_save(name, profile, today)
    return redirect(url_for("copy_today", name=name))


def _generate_and_save(name: str, profile: dict, day: str) -> list:
    """调 LLM 生成并入库，返回当天全部文案"""
    with db() as c:
        samples = c.execute(
            "SELECT content FROM hot_samples WHERE active=1 ORDER BY RANDOM() LIMIT 10"
        ).fetchall()
    hot_texts = [r["content"] for r in samples]

    n = CFG.get("copy_per_batch", 10)
    api_key = CFG.get("deepseek_api_key", "")
    items, source = generate_copies(api_key, profile, n=n, hot_samples=hot_texts)

    with db() as c:
        for it in items:
            c.execute("""
                INSERT INTO copies(for_name, for_date, platform, hook, content, cta, tags, source, note)
                VALUES(?,?,?,?,?,?,?,?,?)
            """, (
                name, day, it.get("platform", ""),
                it.get("hook", ""), it.get("content", ""),
                it.get("cta", ""), it.get("tags", ""),
                source, it.get("_error", ""),
            ))
        rows = c.execute(
            "SELECT * FROM copies WHERE for_name=? AND for_date=? ORDER BY id ASC",
            (name, day)
        ).fetchall()
    return [dict(r) for r in rows]


@app.route("/copy/used/<int:cid>", methods=["POST"])
def copy_mark_used(cid):
    with db() as c:
        c.execute("UPDATE copies SET used=1 WHERE id=?", (cid,))
    return jsonify({"ok": True})


# ──── 管理员：爆款素材库 ────
@app.route("/admin/copy", methods=["GET", "POST"])
@admin_required
def admin_copy():
    if request.method == "POST":
        action = request.form.get("action", "")
        if action == "add":
            with db() as c:
                c.execute("""
                    INSERT INTO hot_samples(content, platform, likes, note)
                    VALUES(?,?,?,?)
                """, (
                    request.form.get("content", "").strip(),
                    request.form.get("platform", ""),
                    int(request.form.get("likes") or 0),
                    request.form.get("note", ""),
                ))
        elif action == "delete":
            sid = int(request.form.get("id") or 0)
            if sid:
                with db() as c:
                    c.execute("DELETE FROM hot_samples WHERE id=?", (sid,))
        return redirect(url_for("admin_copy"))

    with db() as c:
        samples = c.execute("SELECT * FROM hot_samples ORDER BY id DESC").fetchall()
        recent = c.execute("""
            SELECT * FROM copies ORDER BY id DESC LIMIT 30
        """).fetchall()
        stats = c.execute("""
            SELECT
              COUNT(DISTINCT for_name) AS users,
              COUNT(*) AS total,
              SUM(CASE WHEN source='llm' THEN 1 ELSE 0 END) AS llm_count,
              SUM(CASE WHEN source='mock' THEN 1 ELSE 0 END) AS mock_count
            FROM copies
        """).fetchone()
    return render_template("admin_copy.html",
                           samples=samples, recent=recent, stats=dict(stats))


# ─────────────────────────────────────────────
# 错误页
# ─────────────────────────────────────────────
@app.errorhandler(404)
def not_found(e):
    return render_template("error.html", code=404, msg="页面不存在"), 404


# ─────────────────────────────────────────────
# 启动
# ─────────────────────────────────────────────
if __name__ == "__main__":
    s = CFG["server"]
    # Zeabur / 云平台通过环境变量 PORT 指定监听端口
    port = int(os.environ.get("PORT", s["port"]))
    host = s["host"]
    print()
    print("━" * 60)
    print(f"  🚀 {CFG['site_title']}  启动中")
    print("━" * 60)
    print(f"  仪表盘:      http://localhost:{port}/")
    print(f"  账号报备:    http://localhost:{port}/form/account")
    print(f"  视频提交:    http://localhost:{port}/form/video")
    print(f"  客资填报:    http://localhost:{port}/form/credit")
    print(f"  填画像:      http://localhost:{port}/profile/setup")
    print(f"  AI 文案:     http://localhost:{port}/copy/today?name=你的名字")
    print(f"  管理后台:    http://localhost:{port}/admin")
    print(f"    (默认密码在 config.yaml)")
    print("━" * 60)
    print()
    app.run(host=host, port=port, debug=s.get("debug", False))
