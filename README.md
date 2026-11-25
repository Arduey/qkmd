# qkmd · Quicker 动作文档图床

把 Markdown 文档渲染成 PNG 图片，用 **Quicker 动作 id** 作为地址最后一段。
作者在后台写文档，用户访问 `https://你的域名/动作id` 拿到的就是一张排版好的图片——
适合直接贴到 Quicker 动作介绍里（那里只支持图片，不支持 Markdown）。

- 技术栈：FastAPI + MySQL + Pillow
- 不开放注册，只有一个管理员
- 图片宽度、高清倍数、卡片样式、文末固定内容都在后台调整
- 后台可预览全部文档，并自动拉取动作的真实名称

## 快速开始

需要 **Python 3.10+**，实测到 **3.13**。
上限不是硬限制，但 Python 越新，越可能撞上某个依赖的旧版本还没适配（见下方「常见的启动失败」）。

```bash
pip install -r requirements.txt
python run.py            # 默认 0.0.0.0:8000，可用 PORT 环境变量覆盖
```

首次打开会进入**安装向导**，两步填完即可：

1. **数据库**：MySQL 主机 / 端口 / 库名 / 账号 / 密码。
   库不存在会自动创建，表自动建好。
2. **管理员与出图**：管理员账号密码、图片宽度、文末固定内容。

不需要手工建库建表、不需要改配置文件、不需要跑迁移命令。

## 使用

| 操作 | 地址 |
| --- | --- |
| 后台 | `/admin` |
| 安装 | `/install`（仅首次） |
| 文档图片 | `/{动作id}` |

- 新建/编辑文档时左侧写 Markdown，右侧**实时预览**渲染结果。
- 文档名就是动作 id（如 `0e21e127-769b-45a1-8237-478fce2fc838`），**可随时改名**：
  在编辑页直接改动作 id 保存即可。改名会保留文档内容与已抓取的动作名称，
  但**旧链接立即失效**（返回占位图），引用旧地址的地方需要同步更新。
- 文档内容为空或文档不存在时，一律渲染成 `# 内容暂未创建` 再加文末固定内容，
  **仍然返回 200 + 图片**，不会给动作介绍留下破图。

### 动作名称

后台列表里每个文档会显示 Quicker 动作的真实名称，来源：

```
GET https://getquicker.net/open/api/actions/getactioninfo?id=动作id
```

取返回 JSON 里的 `data.title`。

- 自动更新：文档级别 **30 分钟内最多一次**，命中缓存不发请求。
- 手动更新：列表页「手动更新名称」按钮，**无时间限制**，一次刷新全部文档。
- 名称和动作 id 分开显示：名称是接口给的中文标题，动作 id 是链接本身。

## 设置项

后台 `/admin/settings`：

| 项 | 说明 |
| --- | --- |
| 图片宽度 | 360–2400px，**只决定每行多少字**，字号固定不缩放，超出自动换行 |
| 高清倍数 | 1–4×，只提高像素密度，版式比例不变；默认 2× |
| 默认卡片样式 | 8 套内置样式，**全局统一**，不提供单篇覆盖 |
| 文末固定内容 | Markdown，追加到每篇文档末尾；内容为空的文档也会带 |
| 站点副标题 | 只显示在后台顶栏，不影响图片 |
| 管理员密码 | 留空表示不修改 |

## 卡片样式（不同内容不同风格）

内置 6 套样式，后台「设置」里选默认，单篇文档可在编辑页覆盖。

| id | 名称 | 说明 |
| --- | --- | --- |
| `default` | 简约白 | 干净的通明白底，接近 GitHub 文档 |
| `paper` | 纸感米黄 | 暖白纸底，像书页 |
| `dark` | 深色 | 深灰底浅字，适合 dark 界面截图 |
| `magazine` | 杂志 | 大标题 + 顶部红色色条，冲击力强 |
| `mint` | 薄荷 | 淡青底 + 绿色强调 |
| `mono` | 黑白 | 纯黑白灰，正式说明 |
| `green` | 自然绿 | 还原 md2card 自然风：绿标题、虚线卡片、圆形序号、🍃 符号 |
| `linear` | Linear 暗色 | 官方色板：四级深灰分层 + 品牌紫强调 + Inter 字体 |

优先级：**单篇指定 > 全局默认 > 内置默认（default）**。
单篇在编辑页的「卡片样式」里选「跟随默认」即可回到全局。

### 样式能改什么

样式不是真的 CSS（图片是 Pillow 逐笔画的，不是浏览器截图），而是把
CSS 的一个子集映射成参数，定义在 `app/render.py` 的 `Theme` 里：

- 颜色：正文/标题/链接/边框/代码块/引用/表头斑马纹/背景
- 排版：正文字号、行高、H1–H3 字号、标题整体缩放、字间距
- 间距：内边距、段间距、块间距
- 外观：圆角、卡片描边、顶部色条、线性渐变背景

想加自己的风格，在 `app/themes.py` 的 `THEMES` 里加一条即可，
不用改渲染代码。例如：

```python
"brand": Theme(
    page_bg="#0f172a", fg="#e2e8f0", heading_color="#38bdf8",
    code_bg="#1e293b", table_head="#1e293b",
    title_bar="#38bdf8", title_bar_height=5, padding=40,
),
```

### 能做 / 不能做

图片是 Pillow 逐笔画的，没有浏览器内核。完整清单见 `app/capabilities.py`。

**能做**：纯色、线性渐变背景、圆角、实线/虚线描边、柔和阴影、顶部色条、
字号/行高/字间距、标题分级、**emoji 列表符号**、**圆形序号徽章**、
表格隔行变色与虚线全框、表格对齐、引用块色条/圆角/阴影。

**不能做**：伪元素 `::before`/`::after`、CSS Grid 多列、任意 CSS 选择器、
`:hover`、媒体查询、复杂多色标渐变。

> 换句话说：**同一份 CSS 复制进来不会自动生效**，要把意图翻译成 Theme 参数。
> 想加风格就改 `app/themes.py`，不用碰渲染代码。

如果确实需要任意 CSS 生效，唯一办法是引入 playwright + Chromium（约 300MB），
但服务器内存和部署复杂度会明显上升，已评估后放弃。

### Linear 风格（`linear` 主题）

配色**直接取自 linear.app 的 CSS 变量**，不是凭印象调的：

| 用途 | 变量 | 值 |
| --- | --- | --- |
| 页面底 | `--color-bg-level-1` | `#0f1011` |
| 卡片底 | `--color-bg-level-2` | `#141516` |
| 代码块 | `--color-bg-level-3` | `#191a1b` |
| 正文 | `--color-fg-primary` | `#f7f8f8` |
| 次要文字 | `--color-fg-tertiary` | `#8a8f98` |
| 链接 | `--color-link-primary` | `#828fff` |
| 品牌紫 | `--color-accent` | `#7170ff` |
| 边框 | `--color-border-primary` | `#23252a` |

字体用 **Inter**（Linear 的界面字体）：西文走 Inter，中文自动回退 Noto Sans SC，
中英混排不会出现字形割裂。正文 15px、行高 1.6，比默认主题更紧凑。

### emoji 支持

`assets/fonts/NotoEmoji-Regular.ttf`（877KB，矢量轮廓版）已内置，
`bullet_char` 可以直接写 🍃🌿✨ 这类 emoji。

注意：不能用 Noto **Color** Emoji（CBDT 彩色位图字体），Pillow/FreeType
加载会报 `unknown file format`。所以 emoji 是**单色**的，颜色跟
`bullet_color` / 当前文字色一致。

## 排版：字号固定，靠换行适配宽度

这一点很关键，容易误解：

- **宽度只决定一行放多少字**，不会让字变大变小
- 文字超出宽度**自动换行**
- 字号由样式和「高清倍数」决定

所以把宽度从 900 调到 1400 是「这行能放更多字」，不是「字变大」。
实测同一段文字：

| 宽度 | 字号 | 图片宽 | 文字行数 |
| --- | --- | --- | --- |
| 500 | 32px | 1000 | 159 |
| 900 | 32px | 1800 | 96 |
| 1800 | 32px | 3600 | 62 |

## 清晰度（图片觉得糊就调这里）

图片模糊几乎都是**像素密度不够**，不是渲染算法的问题。900px 宽时正文只有 16px，
图被放大展示、或在高分屏上看，文字就会发虚。

于是把「宽度」和「倍数」分开：

- **宽度** = 显示宽度，决定版式（每行多少字）
- **倍数** = 只提高像素密度，版式比例完全不变

实际出图宽度 = 宽度 × 倍数。实测同一内容、页面上占 1200px 宽时的锐度：

| 倍数 | 出图宽 | 锐度 | 文件 |
| --- | --- | --- | --- |
| 1× | 900px | 102（放大 1.33× 后发虚） | 20KB |
| 2× | 1800px | 124 | 46KB |
| 3× | 2700px | 130 | 73KB |

默认 **2×**（清晰度和体积的平衡点）。如果图片在动作介绍里被放得很大，
或者主要在手机/高分屏上看，调到 3× 更合适。

> 注意不要把「宽度」调大来追求清晰——那会让字号一起变大、每行字数变少，排版就变了。
> 要清晰度就调倍数。

超过 6000px 的画布会被自动压回（`MAX_CANVAS_WIDTH`），避免 2400px × 4× 渲出巨图。

## 渲染支持

标题、段落、粗体/斜体/删除线、行内代码、围栏代码块、无序/有序列表、
引用块、分隔线、表格、链接（带下划线）。

字体按字符回退，中文用 Noto Sans SC，代码用 DejaVu Sans Mono：

```
assets/fonts/NotoSansSC-Regular.otf
assets/fonts/NotoSansSC-Bold.otf
assets/fonts/DejaVuSansMono.ttf
assets/fonts/DejaVuSansMono-Bold.ttf
```

代码里出现中文、正文里出现生僻符号都不会出豆腐块。

## 数据与文件

```
instance/config.json    安装时自动生成，含数据库连接、密钥、站点设置（权限 600）
instance/*.db           仅在测试用 SQLite 时出现
```

渲染结果在进程内存里缓存（键 = 动作id + 内容 + 宽度 + 文末），
改设置或改内容会自动失效，不需要手动清缓存。

## 测试

```bash
python -m pytest tests/ -q
```

覆盖：渲染器（宽度/限幅/空内容/中文覆盖）、安装向导全流程、后台保存与列表、
名称同步的三种情况（30 分钟内跳过 / 过期刷新 / 失败上报）、公开链接出图与占位兜底。

## 部署（宝塔「Python 项目」按表单填）

下面按面板表单的字段逐个说明。**有两个字段填错会直接起不来**，先看这两条：

> ⚠️ **「通讯协议」必须选 `asgi`**。FastAPI 是 ASGI 应用，选 `wsgi` 时
> gunicorn 的默认 sync worker 会按 `wsgi(environ, start_response)` 两参数调用它，
> 直接抛 `TypeError: FastAPI.__call__() missing 1 required positional argument: 'send'`，
> 表现为站点 502、日志里一片报错。
>
> ⚠️ **「启动方式」不要选 `uwsgi`**。uwsgi 只支持 WSGI，同样跑不了 FastAPI。

### 字段对照

| 表单字段 | 填什么 | 说明 |
| --- | --- | --- |
| 项目名称 | `qkmd` | 只用于面板显示，随意 |
| 项目端口 | `8000` | **必须与进程实际监听的端口一致**，nginx 反代会指向它 |
| Python环境 | 选 3.10 以上的环境 | 代码用了 `str \| None` 联合类型，SQLAlchemy 会在运行期解析 |
| 启动方式 | `命令行启动`（推荐）或 `gunicorn` | 下面分别说明 |
| 项目路径 | 代码所在目录，如 `/www/wwwroot/qkmd` | 该目录下应能看到 `app/`、`assets/`、`requirements.txt` |
| 入口文件 | `app/main.py` | 与「应用名称」拼成 `app.main:app` |
| 通讯协议 | **`asgi`** | 见上方警告 |
| 应用名称 | `app` | 与「入口文件」拼成 `模块:变量` |
| 环境变量 | `无` | 不需要额外变量 |
| 启动用户 | `www` | 见下方「目录权限」 |
| 安装依赖包 | `requirements.txt` | 相对项目路径；面板会执行 `pip install -r` |
| 项目初始化命令 | **留空** | 不需要建表/迁移，安装向导会自动建库建表 |

入口文件与应用名称的拼法（几种都能用，`main.py`、`run.py` 也导出了 `app`）：

| 入口文件 | 应用名称 | 实际加载目标 |
| --- | --- | --- |
| `app/main.py` | `app` | `app.main:app` |
| `main.py` | `app` | `main:app` |
| `run.py` | `app` | `run:app` |

### 启动方式 A：命令行启动（推荐）

坑最少，端口和参数都自己掌控。启动命令：

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000 \
  --workers 2 --proxy-headers --forwarded-allow-ips=*
```

- `--proxy-headers --forwarded-allow-ips=*` 让后台显示的链接是 `https://域名/动作id`
  而不是 `http://127.0.0.1:8000/...`（面板通常在 nginx 后面）。
- `--workers 2` 起两个进程；配置与渲染缓存已按跨进程安全设计（见下方「多进程」）。
- 想用项目自带的启动器，命令也可以写 `python run.py`，它读 `PORT` / `HOST` 环境变量。

### 启动方式 B：gunicorn

面板会用 `gunicorn` 拉起进程，需要把上面两个字段填对：

- 通讯协议：`asgi`（面板据此换上 ASGI worker class）
- 入口文件 `app/main.py` + 应用名称 `app`

`gunicorn` 已加入 `requirements.txt`。启动后如果站点 502，先看面板日志：
若报 `Worker class ... not found` 或 `TypeError ... 'send'`，说明 worker class
没换成 ASGI 的，改用「命令行启动」即可绕开。

### 目录权限

安装向导要往 `instance/` 写配置文件，**该目录必须对启动用户可写**：

```bash
cd /www/wwwroot/qkmd
mkdir -p instance && chown -R www:www instance && chmod 750 instance
```

`instance/config.json` 里有数据库密码，程序会把它设成 `600`。

### 反向代理

站点的 nginx 配置（宝塔「网站 → 设置 → 反向代理」指向上面的项目端口）：

```nginx
location / {
    proxy_pass http://127.0.0.1:8000;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Real-IP $remote_addr;
}
```

图片响应用的是 `Cache-Control: public, max-age=60` + `ETag`，不要在这一层再加长缓存，
否则改了文档内容要等很久才生效。

### 部署后自检

1. 打开 `https://你的域名/` → 首次应自动跳到 `/install`
2. 第 1 步填 MySQL（库不存在会自动建），第 2 步建管理员并设图片宽度、高清倍数、文末内容
3. 进后台 → 新建文档 → 填动作 id 和 Markdown → 保存
4. 打开 `https://你的域名/动作id` → 应返回一张 PNG
5. 随便打开一个不存在的 id → 也应返回「内容暂未创建」的图片（不是 404）

### 多进程

`--workers N` 时多个进程各自持有内存缓存，已做如下处理：

- **配置**：按文件 `mtime + size` 指纹判断失效，任进程写盘后其它进程立即读到
  （否则会出现「装完了别的 worker 还跳 /install」「改宽度不生效」）。
- **渲染**：字体对象按线程隔离，结果缓存加锁，同内容同宽度输出稳定。
- **渲染耗时**：属于 CPU 密集操作，路由用同步 `def` 交给线程池，不阻塞事件循环。

### 常见的启动失败

进程起不来时先看面板日志。启动前会自动做一次环境自检（`app/preflight.py`），
缺依赖或版本不匹配会直接打印中文提示，不必去猜 traceback。

**① `AssertionError: Class ... SQLCoreOperations ... directly inherits TypingOnly
but has additional attributes {'__static_attributes__', '__firstlineno__'}`**

这是 **SQLAlchemy 版本太旧 + Python 太新**。Python 3.13 起解释器会给每个类自动注入
`__static_attributes__`，3.14 起注入 `__firstlineno__`；SQLAlchemy 2.0.x 的 `TypingOnly`
检查没排除这两个名字，所以 `import sqlalchemy` 当场断言失败。

```bash
pip install -U "SQLAlchemy>=2.1"
```

`requirements.txt` 已把下限卡到 `SQLAlchemy>=2.1`。若面板里「安装依赖包」跑过仍有此错，
多半是装了但没升级（旧版本还在），到项目的虚拟环境里手动执行上面这条命令。

**② `ModuleNotFoundError: No module named 'xxx'`**

面板里「安装依赖包」没填或没跑成功。填 `requirements.txt` 重装，
或进虚拟环境执行 `pip install -r requirements.txt`。

易漏的包名与 import 名不一致，报错信息里显示的是 import 名：

| 报错里的名字 | 实际要装 |
| --- | --- |
| `fontTools` | `fonttools`（注意全小写） |
| `PIL` | `Pillow` |
| `sqlalchemy` | `SQLAlchemy` |
| `pymysql` | `PyMySQL` |
| `markdown_it` | `markdown-it-py` |
| `multipart` | `python-multipart` |
| `jinja2` | `Jinja2` |

`tests/test_requirements.py` 会自动扫描代码里的 import 与 `requirements.txt` 比对，
少写任何一个都会让测试失败，所以正常不会漏。

**③ `TypeError: FastAPI.__call__() missing 1 required positional argument: 'send'`**

「通讯协议」选成了 `wsgi`。FastAPI 是 ASGI 应用，必须选 `asgi`。

**④ 站点 502，日志里 worker 一直重启**

看日志第一段 traceback，通常是上面 ①②③ 之一。也可以先用「命令行启动」把
`uvicorn app.main:app --host 127.0.0.1 --port 8000` 跑一遍，报错会直接印在终端上。
