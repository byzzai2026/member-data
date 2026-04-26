# 周子AI · 流量数据管理系统

> 自建替代飞书多维表格的流量运营数据平台
> 目标：5/28 前 10 万视频 + 10 万客资

---

## 🚀 启动

**Mac 双击**：`start.command`（首次自动装依赖，之后 2 秒起服务）

或命令行：
```bash
cd ~/member-data
python3 app.py
```

服务起来后浏览器访问 http://localhost:8000

---

## 🔗 核心链接

| 页面 | 用途 | 谁看 |
|------|------|------|
| `/` | 大屏仪表盘（倒计时 + 进度 + TOP） | 全员都可看 |
| `/form/account` | 账号报备表单 | 学员每个账号填一次 |
| `/form/video` | 每日视频数据提交 | 学员每日填 |
| `/form/credit` | 每日客资填报 | 学员每晚填 |
| `/admin` | 管理后台（全量数据 + 导出） | 你（密码在 config.yaml） |

---

## ⚙️ 怎么改配置

所有能改的参数都在 **`config.yaml`** 一个文件里：

```yaml
goal:
  deadline: "2026-05-28"      # 改截止日
  target_videos: 100000        # 改目标数
  target_credits: 100000

teams:                          # 加组/减组直接改这里
  - "一组"
  - "二组"
  ...

admin_password: "byzzai2026"    # 改成你自己的密码

server:
  port: 8000                    # 改服务端口
```

改完**重启**（关掉终端再双击 start.command）就生效。

---

## 📁 文件结构

```
member-data/
├── app.py              ← 所有后端逻辑（1 个文件）
├── config.yaml         ← 所有配置
├── data.db             ← SQLite 数据库（自动生成）
├── start.command       ← Mac 双击启动
├── requirements.txt    ← Python 依赖
├── templates/          ← 所有页面（改 UI 就在这里）
│   ├── base.html
│   ├── dashboard.html  ← 仪表盘
│   ├── form_account.html
│   ├── form_video.html
│   ├── form_credit.html
│   ├── form_success.html
│   ├── admin.html
│   ├── admin_login.html
│   └── error.html
└── static/style.css
```

---

## 📤 让学员远程也能访问（部署）

默认只能本机访问。发给会员需要部署到公网，3 种方案：

### 方案 1：内网穿透（最快，免费，适合试用）
```bash
# 一次装：
brew install ngrok
# 每次跑：
ngrok http 8000
# 会给你一个 https://xxx.ngrok-free.app 的公开链接，复制发给会员
```

### 方案 2：国内云服务器（最稳，长期用）
- 腾讯云/阿里云轻量服务器（约 60 元/月）
- 上传 `member-data/` 整个目录
- 用 `nohup python3 app.py &` 常驻
- 绑定域名 + 配 HTTPS（搜"Nginx + Certbot"）

### 方案 3：免费云平台（Zeabur/Railway）
- 把目录推 GitHub
- 在 Zeabur/Railway 一键部署 Flask 应用
- 自动分配 HTTPS 域名

需要哪种部署方式跟我说，我给你逐步指南。

---

## 💾 数据备份

所有数据都在 `data.db` 一个文件里。定期复制一份到云盘就是备份。

```bash
# 备份
cp data.db "data_backup_$(date +%Y%m%d).db"

# 恢复
cp data_backup_20260423.db data.db
```

---

## 🛠 后期扩展

### 想加新字段？
1. 在 `app.py` 的 `init_db()` 里加列（或直接 `ALTER TABLE`）
2. 在对应的 `templates/form_xxx.html` 里加表单项
3. 在路由的 POST 处理里读这个字段

### 想加新统计？
1. 在 `app.py` 的 `/api/stats` 路由里加 SQL 查询
2. 在 `dashboard.html` 里加卡片/图表

### 想加团队看板（按组筛选）？
1. 复制 `dashboard.html` 成 `team_dashboard.html`
2. 加 URL 参数 `?team=xxx`
3. SQL 加 WHERE team=? 过滤

---

## 🐛 常见问题

**端口被占用**：改 `config.yaml` 的 `server.port`

**依赖装不上**：`python3 -m pip install --user --upgrade pip` 再重跑

**数据库损坏**：`rm data.db`，重启会自动重建（**会丢数据**）

**想清空测试数据重新开**：
```bash
cd ~/member-data
rm data.db
python3 app.py  # 自动重建空库
```
