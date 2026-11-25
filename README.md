# qkmd · Quicker 动作文档图床

把 Markdown 文档渲染成 PNG 图片，用 **Quicker 动作 id** 作为地址最后一段。
作者在后台写文档，用户访问 `https://你的域名/动作id` 拿到的就是一张排版好的图片——
适合直接贴到 Quicker 动作介绍里（那里只支持图片，不支持 Markdown）。

- 技术栈：FastAPI + MySQL + Pillow
- 不开放注册，只有一个管理员
- 图片宽度、文末固定内容都在后台调整
- 后台可预览全部文档，并自动拉取动作的真实名称

## 快速开始

需要 **Python 3.10+**（模型里用了 `str | None` 这类联合类型，SQLAlchemy 会在运行期解析它们）。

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
- 文档名就是动作 id（如 `0e21e127-769b-45a1-8237-478fce2fc838`），保存后不可改名。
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
| 图片宽度 | 360–2400px，所有文档统一按此宽度出图，版式等比缩放 |
| 文末固定内容 | Markdown，追加到每篇文档末尾；内容为空的文档也会带 |
| 站点副标题 | 只显示在后台顶栏，不影响图片 |
| 管理员密码 | 留空表示不修改 |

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

## 部署提示

`run.py` 读取 `PORT` / `HOST` 环境变量。生产环境建议用反向代理把域名指向它：

```nginx
location / {
    proxy_pass http://127.0.0.1:8000;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header X-Real-IP $remote_addr;
}
```

`instance/` 目录必须对进程可写（安装向导要往里写配置）。
