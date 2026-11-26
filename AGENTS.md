# qkmd — Quicker 动作文档图床

把 Markdown 文档渲染成 PNG，用 **Quicker 动作 id** 作为 URL 最后一段。
作者在后台写文档，用户访问 `https://域名/动作id` 直接得到一张排版好的图片
（适合贴到只支持图片的 Quicker 动作介绍里）。

技术栈：FastAPI + SQLAlchemy/MySQL + Pillow（纯 Python 绘制，无浏览器内核）。

## Project

- 入口：`app/main.py` 装配路由；`main.py` / `run.py` 是兼容层（见「坑」）
- 后台：`/admin`（单管理员，不开放注册）；首次访问走 `/install` 安装向导
- 公开链接：`GET /{action_id}` → `image/png`（不存在或内容为空也返回占位图，绝不 404）
- 运行时配置：`instance/config.json`（安装向导写入，**不入库**；程序会 chmod 600）
- 数据表：`documents`（主键 `action_id`）、`admin_user`

## Commands

```bash
pip install -r requirements.txt
python run.py                      # 0.0.0.0:8000，读 PORT / QKMD_PORT
uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 2 --proxy-headers --forwarded-allow-ips=*
python -m pytest tests/ -q         # 全量（当前 172 项）
python -m pytest tests/test_themes.py -q
```

无 lint / 格式化工具配置。代码注释与用户可见文案一律中文。

## Architecture

| 模块 | 职责 |
| --- | --- |
| `app/main.py` | FastAPI 装配、静态挂载、异常处理（`NotFound` 落占位图、`NeedLogin` 跳登录） |
| `app/render.py` | **核心**：Markdown 块 → 绘制指令 → PNG。`Layout` 管布局，`Theme` 是样式参数 |
| `app/mdparse.py` | markdown-it token 流 → 强类型块（Heading/Paragraph/ListBlock/Table/Quote/CodeBlock/HR） |
| `app/fonts.py` | 字符级字体回退：按 cmap 选第一个能显示该字符的字体，**按线程缓存** |
| `app/themes.py` | 内置 8 套主题（default/paper/dark/magazine/mint/mono/green/linear） |
| `app/routes/{install,admin,public}.py` | 安装向导 / 后台 / 公开出图 |
| `app/sitesettings.py` | 站点设置读写（宽度、倍数、主题、文末、保留名），public 与 admin 共用 |
| `app/config.py` | `instance/config.json` 读写，按 **mtime+size 指纹**失效缓存 |
| `app/db.py` | 引擎管理 + 建表 + `_ADDED_COLUMNS` 轻量迁移 |
| `app/preflight.py` | 启动自检：Python 版本、缺依赖、SQLAlchemy 版本不兼容 → 中文可执行提示 |

## Conventions

### 渲染尺寸：三个概念不能混
- `width` 卡片宽度，**只决定一行放多少字，不影响字号**
- `factor` 高清倍数（1–4，默认 2），**只有它放大字号**，保证高清不糊
- `canvas_w = width × factor`，硬上限 `MAX_CANVAS_WIDTH = 6000`

### 绘制顺序：背景必须先于文字
`self.ops` 是按序执行的指令列表。**先 `blocks()` 写文字、后 `rect()` 画底色 = 文字被盖住**。
引用块和列表项都踩过这个坑。正确写法：记 `text_from = len(self.ops)`，
把背景指令收集到 `bg_ops`，再 `self.ops[text_from:text_from] = bg_ops` 插到文字前。

### 垂直居中要用真实字形 bbox
文字按基线定位，墨迹相对行框不对称。不要用 `para_gap` 估算，读字体真实 bbox：
```python
bb = font.getbbox("字", anchor="ls")
skew = (line_h - (asc + bb[3])) - (asc + bb[1])
bottom_pad = max(0, vpad - skew)
```

### 字体
- 全部在 `assets/fonts/`，**不要引入 CDN 或系统字体**
- 中文 Noto Sans SC / 等宽 DejaVu Sans Mono / emoji Noto Emoji（**矢量版**）
- `font_family="inter"` 时西文走 Inter、中文自动回退 Noto Sans SC（Linear 主题用）
- **NotoColorEmoji（CBDT 位图）Pillow 加载不了**，会报 `unknown file format`；只能用单色矢量版

### 其它约束
- 渲染是 CPU 密集：路由用同步 `def`，交给 Starlette 线程池，**不要写 `async def`**
- Pillow 的 `FreeTypeFont` 非线程安全：字体对象**按线程缓存**，结果缓存加锁
- 配置缓存必须按文件指纹失效，否则多 worker 下安装结果互不可见
- 改 `Theme` 字段或主题集合，必须同步更新 `tests/test_themes.py`
- 加依赖**必须**同时改 `requirements.txt` —— `tests/test_requirements.py` 用 AST 扫描校验
- `action_id` 是主键，改名用「建新行→删旧行」，保留 `title`/`title_fetched_at`/`created_at`

## Notes

### 易踩的坑（都真实发生过）
1. **`__static_attributes__` 崩溃**：Python 3.13+ 配 SQLAlchemy 2.0.x，`import sqlalchemy` 即断言失败。已卡 `SQLAlchemy>=2.1`
2. **fontTools 漏声明**：import 名 `fontTools` / PyPI 名 `fonttools`（全小写）
3. **宝塔表单**：通讯协议必须 `asgi`（选 `wsgi` 会 `TypeError ... 'send'`）；入口文件填
   `app/main.py`+应用名称 `app`、或 `main.py`+`app`、或 `run.py`+`app` 都能加载
4. **站点前有 CDN**（`Alt-Svc: quic`、弱 ETag `W/"..."`），排查线上问题先确认是源站还是缓存
5. **语义易混**：`quote_center` 默认 **False**（水平左对齐）；垂直居中由 `quote_padding_y` 保证

### 部署
- 服务器用 **Python 3.15**（很新）；`instance/` 必须对启动用户可写
- 改代码后**必须重启项目**才生效，否则跑的还是旧代码
- 推送方式：FTP `100.66.149.7:21`（用户 `qkmd`）；脚本在会话临时目录 `sync.js` / `verify2.js`
- GitHub `Arduey/qkmd` 长期 443 不通，本地产出提交待推

### 列表页 UI
- 卡片 `minmax(200px)`，预览区 `aspect-ratio: 1/1` 正方形
- 缩略图 `object-fit: cover` + `object-position: top center`（**放大填满**，宽幅图会被裁左右）
- 标题强制单行 + 省略号；`.idrow` 做输入框与按钮底边对齐（`.row` 的 `flex:1` 会破坏布局）
- 卡片样式**统一走全局设置**，不支持单篇覆盖（`documents.theme` 列已停用）
