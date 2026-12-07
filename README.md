# GaussDB AI Portal

面向 **GaussDB 开发 · 测试 · 运维全流程** 的 AI 工程与知识门户（纯浅色高管汇报与组会协同版）。

**零第三方依赖（纯 Python 3 标准库 + SQLite WAL），无需 Docker、无需 `pip install`。**

## 核心功能（4 页签）

1. **能力点亮地图**：开发 / 测试 / 运维全流程点亮进度、三域环形仪表（点击快跳泳道）、详细/紧凑双视图、✨ 优势点 & 🚧 组会卡点双榜、卡片直达关联工程链接。
2. **知识责任田**：统一 Git 知识总仓导航，按模块展示 **源码逆向 / 设计正向 / 经验汇聚** 三路覆盖率与完成状态。
3. **AI 能力市场**：集中展示团队共建的 `Code Review`、`Bug-Digger`、`AI Coding`、慢 SQL 诊断、MCP 工具等，支持检索与一键复制调用命令。
4. **工程平台导航**：研/测/运内部基础设施与共建规范统一入口。

### 协同与数据保障
- **实时持久化**：SQLite WAL 模式（`data/portal.db`），改完即全员同步；
- **并发防覆盖**：基于 `revision` 的乐观锁（冲突自动提示刷新）；
- **操作留痕与回滚**：内置 `audit_log`，支持查看最近修改记录并一键回滚；
- **可选写保护**：通过环境变量 `PORTAL_EDIT_TOKEN` 开启“全员免登只读 + 口令编辑”。

## 目录结构

```text
gaussdb-ai-portal/
├── server.py           # 零依赖 HTTP + SQLite 服务端
├── seed.json           # 首次启动初始化数据
├── static/
│   └── index.html      # 4 页签纯浅色前端页面
├── deploy.sh           # Linux 一键 systemd 守护部署脚本
├── .gitignore
└── README.md
```

## 快速启动

```bash
PORT=8080 python3 server.py
```

浏览器访问 `http://localhost:8080`。

### 开启编辑口令（可选）

```bash
PORT=8080 PORTAL_EDIT_TOKEN="your-secret-token" python3 server.py
```

### Linux 一键部署（systemd 守护）

```bash
cp -r . /opt/gaussdb-portal
bash /opt/gaussdb-portal/deploy.sh
```
