# 三项目整合方案

> 将 bilidownload / autosocialmedia-remake / smartread 三个项目统一为一个本地应用

---

## 一、现有资产盘点

### 1. bilidownload（他山石 App 1.0）
| 维度 | 内容 |
|------|------|
| **定位** | 视频/音频下载工具 |
| **后端** | Python FastAPI + yt-dlp + aiosqlite（异步 SQLite，非 SQLAlchemy） |
| **前端** | 单文件 HTML（原生 JS，无框架依赖，约 1200 行） |
| **核心能力** | URL 解析预览、多格式下载（MP4/MP3/FLAC/M4A/WAV/Opus）、播放列表/合集批量、关键词过滤、Cookie 管理（浏览器提取/文件导入）、WebSocket 实时进度、SQLite 下载历史、知识图谱（vis-network 基础节点/边 CRUD）、音频转录（预留接口） |
| **站点支持** | B站 / YouTube / Twitter / 抖音 等数千站点（yt-dlp 引擎） |
| **当前状态** | 功能可用，代码质量良好，适合作为 MVP 起点 |

### 2. autosocialmedia-remake（拾光记 v2.0）
| 维度 | 内容 |
|------|------|
| **定位** | AI 社交媒体内容创作与发布 |
| **后端** | Python FastAPI + SQLite，10 个路由（auth/inspirations/contents/generation/publishing/settings/souls/knowledge/series/dashboard） |
| **前端** | 单文件 HTML（prototype.html / v2 / v3 三版迭代原型），非正式产品 UI |
| **核心能力** | **灵感管理**（whispers 读写分类）、**内容生成**（MiniMax API + OpenRouter 生成标题/文案/图片，备选 Pollinations.ai）、**发布调度**（social-auto-upload CLI 发布到小红书等平台）、**系列管理**、**账号管理**（多平台多账号 Cookie/Profile，Fernet 加密）、**知识资产**（知识节点 CRUD + 关联链接）、**Dashboard**（内容库存/发布统计/知识统计）、**小红书数据统计** |
| **目标平台** | 小红书（已实现）/ 可扩展其他 |
| **当前状态** | 多版原型验证中，前端需重写为正式 UI |
| **⚠️ 注意** | 仓库中包含两个与项目无关的文件（`CrowdStrike产品架构解析.md`、`HSA重构项目计划.md`），已于 2026-07-14 迁出到 `H:\董廷尉交接材料\HSA相关\`，整合时不纳入。 |

### 3. smartread（智读）
| 维度 | 内容 |
|------|------|
| **定位** | AI 赋能电子书阅读器 |
| **后端** | Python FastAPI + SQLAlchemy + ChromaDB + SQLite |
| **前端** | React + TypeScript + Tailwind（Vite） |
| **核心能力** | **电子书阅读器**（epub.js，epub/pdf/txt 导入）、**个性化词汇标注**（CEFR 分级/词频/已知词库/间隔复习）、**多模型群聊**（Kimi/MiniMax 适配层 + SSE 流式）、**RAG 问答引擎**（ChromaDB 向量检索）、**读书笔记整合**（片段标注/日终总结/全书总结）、**知识图谱**（跨书关联）、**生词本/词汇测试** |
| **技术栈** | React 前端 + FastAPI 后端 + SQLAlchemy ORM + ChromaDB 向量库 |

---

## 二、整合分析：共性 + 差异

### 技术栈共性
- ✅ 全部使用 **Python FastAPI** 作为后端框架
- ✅ 全部使用 **SQLite** 作为关系数据库
- ✅ 全部包含 **知识图谱/知识管理** 功能
- ✅ 全部支持 **REST API** 接口

### 技术栈差异
| 项目 | 前端框架 | 额外存储 | AI 集成 |
|------|---------|---------|---------|
| bilidownload | 原生 HTML/JS | - | - |
| autosocialmedia | 原生 HTML/JS | - | Minimax API（文案/图片生成） |
| smartread | React + Tailwind | ChromaDB（向量） | Kimi + MiniMax 多模型适配层 |

### 功能互补
```
bilidownload        autosocialmedia-remake        smartread
   │                       │                          │
   ├─ 视频下载             ├─ 文案/图片生成           ├─ 电子书阅读
   ├─ Cookie 管理         ├─ 发布调度                ├─ 词汇学习
   ├─ 批量解析             ├─ 系列管理                ├─ RAG 问答
   ├─ 知识图谱             ├─ 灵感管理                ├─ 笔记整合
   └─ WebSocket 进度       ├─ Dashboard               └─ 多模型聊天
                           └─ 知识资产
```

### 关键发现
1. **知识图谱**出现了两次：bilidownload 有 vis-network 前端图谱，smartread 有跨书知识图谱 + ChromaDB 向量检索，autosocialmedia 有知识资产 CRUD → **可统一为同一知识引擎**
2. **内容生成链**：autosocialmedia 从灵感 → 生成 → 发布，缺少"素材来源"；bilidownload 下载的视频/音频/字幕可以成为创作素材 → **天然上下游**
3. **AI 能力**：smartread 已有多模型适配层（Kimi/MiniMax），autosocialmedia 也有 Minimax 集成 → **可共享同一 AI Gateway**
4. **阅读→创作闭环**：smartread 中读书做的笔记/摘抄，可以直接成为 autosocialmedia 的"灵感"(whispers)，进而生成社交媒体内容

---

## 三、整合产品愿景

### 统一产品名：**拾光集**（暂定）
> 你的本地内容中枢 —— 下载、阅读、创作、发布，全在本地

### 核心闭环：获取 → 整理 → 发布运营

```
┌─────────────────────────────────────────────────────────────┐
│                     📥 获取知识                              │
│  ┌─────────────────────┐     ┌─────────────────────┐       │
│  │  bilidownload        │     │  smartread           │       │
│  │  视频/音频下载       │     │  电子书导入          │       │
│  │  B站/YouTube/抖音等  │     │  EPUB/PDF/TXT        │       │
│  └──────────┬──────────┘     └──────────┬──────────┘       │
│             │                           │                  │
└─────────────┼───────────────────────────┼──────────────────┘
              │                           │
              ▼                           ▼
┌─────────────────────────────────────────────────────────────┐
│                     🔧 整理创作                             │
│  ┌─────────────────────────────────────────────────┐       │
│  │  AI 分析引擎                                      │       │
│  │  音频转文字 · 字幕提取 · 文本向量化 → 知识库     │       │
│  └──────────────────────┬──────────────────────────┘       │
│                         ▼                                  │
│  ┌─────────────────────────────────────────────────┐       │
│  │  阅读笔记 · 个人感悟                              │       │
│  │  用户整理笔记 → AI 润色 → 生成文案/图片          │       │
│  └──────────────────────┬──────────────────────────┘       │
│                         │                                  │
│                         ▼                                  │
│  ┌─────────────────────────────────────────────────┐       │
│  │  AI 创作工作流                                    │       │
│  │  知识库 + 笔记 → AI 生成社交媒体内容              │       │
│  └─────────────────────────────────────────────────┘       │
└─────────────────────────┬──────────────────────────────────┘
                          │ 成品内容
                          ▼
┌─────────────────────────────────────────────────────────────┐
│                     📤 发布运营                             │
│  ┌─────────────────────┐   ┌─────────────────────┐         │
│  │  多平台发布          │   │  反馈监控与分析      │         │
│  │  小红书/B站/抖音等   │   │  阅读量/点赞/评论    │         │
│  └──────────┬──────────┘   └──────────┬──────────┘         │
│             │                         │                    │
│             ▼                         ▼                    │
│  ┌─────────────────────────────────────────────────┐       │
│  │  Soul 角色优化                                    │       │
│  │  正负反馈分析 → 调整人设/语气/内容方向            │       │
│  │  持续迭代，提升社媒影响力                          │       │
│  └─────────────────────────────────────────────────┘       │
└─────────────────────────────────────────────────────────────┘
```

### 统一数据流

```
用户行为流:
  发现内容 → 下载素材/导入图书 → AI 分析沉淀知识库
  → 阅读学习 → 笔记感悟 → AI 润色创作
  → 发布到社交媒体 → 监控反馈 → 优化 soul 角色 → 发现新内容...

技术流:
  yt-dlp / epub.js → ChromaDB 向量化 → AI Gateway(Kimi/MiniMax)
  → 文案/图片生成 → social-auto-upload 发布 → 反馈数据采集 → soul 配置优化
```

---

## 四、架构方案（三层结构）

### 概述

```
┌──────────────────────────────────────────────────────────────┐
│                    ① 本地应用（核心）                          │
│  打包为 exe / 双击即用 / 本地 SQLite + 文件存储               │
│  AI 可选：用自己的 API Key / 用代理服务                       │
│  内置自动更新 / 可选启用云同步                                │
│  ┌─────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐         │
│  │ 下载模块 │ │ 阅读模块  │ │ 创作模块  │ │ 发布模块  │         │
│  │bilidown │ │ smartread │ │ 拾光记   │ │ social-  │         │
│  │         │ │          │ │          │ │ auto-    │         │
│  │         │ │          │ │          │ │ upload   │         │
│  └─────────┘ └──────────┘ └──────────┘ └──────────┘         │
│  ┌─────────────────────────────────────────────────┐         │
│  │ 知识图谱 · ChromaDB · 本地 SQLite               │         │
│  └─────────────────────────────────────────────────┘         │
└──────────────────────┬───────────────────────────────────────┘
                       │（可选）
                       ▼
┌──────────────────────────────────────────────────────────────┐
│             ② 云同步服务（增值 · 我的服务器）                  │
│  用户注册账号 → 结构化数据跨设备同步                          │
│  注：大文件（视频/音频/图书源文件）不同步，仅存本地           │
│  服务器：PostgreSQL + 轻量同步 API                           │
│  免费额度 10MB → 付费扩容                                    │
│  模式参考 Obsidian Sync                                      │
└──────────────────────┬───────────────────────────────────────┘
                       │（可选）
                       ▼
┌──────────────────────────────────────────────────────────────┐
│             ③ AI API 代理（增值 · 按量付费）                  │
│  用户不自己申请 Key 时使用                                   │
│  预充值模式 / 透明加价 30-50%（含场景化 prompt 模板）         │
│  prompt 缓存降低重复消费                                     │
│  支付：微信支付（PayJS）/ 支付宝当面付                        │
└──────────────────────────────────────────────────────────────┘
```

### 4.1 目录结构

```
shiguangji/
├── src/                         # 主应用源码
│   ├── backend/                  # FastAPI 本地服务器
│   │   ├── main.py              # FastAPI 入口
│   │   ├── config.py            # 本地配置
│   │   ├── routers/
│   │   │   ├── download/         # bilidownload 下载
│   │   │   ├── reader/           # smartread 阅读
│   │   │   ├── creation/         # 创作
│   │   │   ├── publish/          # 发布
│   │   │   ├── knowledge/        # 知识图谱
│   │   │   └── auth/             # 认证
│   │   ├── services/
│   │   │   ├── ai_gateway.py     # AI 适配（本地 Key / 代理）
│   │   │   ├── rag_engine.py     # ChromaDB
│   │   │   ├── publisher.py      # 发布引擎
│   │   │   ├── sync_client.py    # 云同步客户端
│   │   │   └── updater.py        # 自动更新检查
│   │   ├── models/               # SQLAlchemy
│   │   └── data/                 # SQLite + 文件
│   └── frontend/                 # React + Tailwind
├── browser-extension/            # 浏览器扩展（独立）
├── scripts/                      # 打包脚本
│   ├── build-exe.ps1            # exe 打包
│   └── build-ext.ps1            # 扩展打包
├── cloud-services/               # 云服务（独立部署）
│   ├── sync-api/                 # 同步 API 服务器
│   ├── ai-proxy/                 # AI 代理服务器
│   └── update-server/            # 更新分发服务器
└── README.md
```

### 4.2 数据流

```
本地模式（离线）:
  浏览器扩展 → localhost API → 本地 SQLite + ChromaDB → 本地磁盘文件

同步模式（开启后）:
  本地变更 → sync_client → 云端 sync-api → PostgreSQL
  手机端 → 云端 sync-api → 拉取增量变更 → 本地缓存

AI 模式:
  ① 用自己的 Key: 应用 → Kimi/MiniMax 官方 API
  ② 用代理: 应用 → ai-proxy（认证+计费）→ Kimi/MiniMax 官方 API
```

### 4.3 自动更新机制

```
应用启动 → 检查 update-server → 有新版？
  ├── 是 → 后台下载新 exe → 下次启动时替换
  └── 否 → 正常启动

Windows: 用 PyInstaller 打包 → NSIS 安装器 → 增量更新
macOS: 用 py2app → .dmg 分发
```

### 4.4 浏览器扩展

扩展是**零摩擦的获取入口**，用户不需要打开主应用即可发送内容：

```
用户在 B站 看视频 → 点扩展图标 → 发送到本地应用下载队列
用户在网页看到好文章 → 右键"剪藏" → 存入待读列表
用户在 小红书 刷到灵感 → 点扩展 → 保存为 Whispers
用户在公众号读到内容 → 点扩展 → 存入知识库

通信机制: 扩展 ↔ localhost:8080 (本地应用后端)
数据: 仅发送 URL + 标题 + 摘要文本，不涉及文件传输
```

### 4.5 技术栈汇总

| 层 | 技术 | 说明 |
|----|------|------|
| **桌面框架** | **Tauri 2.0（推荐）** 或 PyInstaller + FastAPI | Tauri：Rust 壳 + Web 前端，exe 体积 ~10MB（PyInstaller ~80MB），原生系统托盘/自动更新。PyInstaller：零前端迁移成本但 UX 差（黑窗口、无系统托盘） |
| **前端** | 渐进迁移：原生 HTML/JS → React + Tailwind | Phase 1 沿用 bilidownload 现有 HTML，Phase 2 迁移至 React（基于 smartread 前端） |
| **本地数据库** | SQLite + aiosqlite（Phase 1）→ SQLAlchemy（Phase 2） | Phase 1 沿用 bilidownload 的 aiosqlite，后续统一 ORM |
| **向量引擎** | ChromaDB | 本地运行，无需外部服务，Phase 2 引入 |
| **云同步** | FastAPI + PostgreSQL | 独立部署在轻量云服务器，Phase 3 引入 |
| **AI 代理** | FastAPI + 缓存层 + 场景化 prompt | 独立部署或与同步同机 |
| **浏览器扩展** | Manifest V3 | Chrome/Edge 兼容，Phase 3 引入 |
| **自动更新** | Tauri 内置 updater / 自建 update-server | Tauri 原生支持增量更新签名验证 |

**技术选型关键决策**：

1. **Tauri vs PyInstaller**：PyInstaller 打包快但用户体验差（启动黑窗口、无系统托盘、exe 体积大），Tauri 需要学习 Rust 壳但长期收益大。建议 Phase 1 先用 PyInstaller 快速出 MVP，Phase 2 迁移到 Tauri。
2. **前端迁移策略**：不要一开始就重写前端。Phase 1 沿用 bilidownload 的成熟 HTML 界面，验证产品后再迁移 React，避免"重写陷阱"。
3. **数据库**：aiosqlite 在 bilidownload 中已验证稳定，Phase 1 不需要引入 SQLAlchemy 增加复杂度。

---

## 五、阶段实施路线图（MVP 优先，渐进验证）

> **核心原则**：不合并三个项目，而是逐步叠加模块。每个阶段都有明确的验证标准，不达标就不进入下一阶段。

### Phase 1：MVP — 他山石下载器（1-2 个月）

**目标**：把 bilidownload 打包为可分发的桌面应用，验证"有人愿意付费"。

| 步骤 | 内容 | 说明 |
|------|------|------|
| 1.1 | bilidownload 代码清理 + bug 修复 | 现有代码质量审计，修复已知问题 |
| 1.2 | 加入付费/授权机制 | 免费版知识图谱限 50 节点，Pro 解锁 |
| 1.3 | PyInstaller 打包为 exe | 快速出可分发版本，不追求完美 UX |
| 1.4 | 简单的自动更新检查 | 启动时检查版本，提示下载新版 |
| 1.5 | 用户协议 + 版权声明 | 法律基础覆盖 |

**验证标准**：
- 发布后 30 天内 ≥ 100 注册用户
- ≥ 1 个付费用户（哪怕只付 ¥9.9 捐赠）
- 用户反馈中"有用"占比 > 60%

**如果不达标**：重新审视产品定位和定价，而非继续堆功能。

### Phase 2：阅读 + AI 闭环（第 3-5 个月）

**前置条件**：Phase 1 验证通过（有付费用户）

| 步骤 | 内容 | 涉及项目 |
|------|------|---------|
| 2.1 | 后端统一：bilidownload + smartread 的 FastAPI 合并 | bilidownload + smartread |
| 2.2 | 数据库统一：aiosqlite → SQLAlchemy ORM | 全部 |
| 2.3 | 移植电子书阅读模块（epub.js + 词汇标注） | smartread |
| 2.4 | 移植 RAG 问答引擎（ChromaDB 向量检索） | smartread |
| 2.5 | AI Gateway 统一（Kimi/MiniMax 适配层） | smartread + autosocialmedia |
| 2.6 | Tauri 2.0 迁移（替换 PyInstaller） | 全部 |
| 2.7 | 前端迁移至 React + Tailwind | 全部 |
| 2.8 | 统一知识图谱（bilidownload 图谱 + smartread 跨书图谱合并） | 全部 |

**验证标准**：
- 月活 ≥ 500
- 付费转化率 > 2%
- 用户平均留存 > 7 天

### Phase 3：创作 + 发布（第 6-8 个月）

**前置条件**：Phase 2 验证通过（月活 500+，留存良好）

| 步骤 | 内容 | 涉及项目 |
|------|------|---------|
| 3.1 | 移植创作模块（灵感管理 + AI 文案/图片生成） | autosocialmedia |
| 3.2 | 移植发布模块（social-auto-upload 集成） | autosocialmedia |
| 3.3 | 笔记→灵感转化（读书笔记一键变为创作素材） | 跨模块 |
| 3.4 | 统一 Dashboard + 响应式布局 | 全部 |
| 3.5 | PWA 支持（手机可安装到桌面） | 全部 |

**验证标准**：
- 月活 ≥ 2000
- 年收入 > ¥5 万
- 至少 10 个用户完成了"下载→阅读→创作→发布"全链路

### Phase 4：浏览器扩展 + 云服务（第 9-12 个月）

**前置条件**：Phase 3 验证通过（全链路有人用）

| 步骤 | 内容 |
|------|------|
| 4.1 | Chrome 浏览器扩展（发送到下载/剪藏/灵感捕获） |
| 4.2 | 云同步 API 服务器（PostgreSQL + 增量同步协议） |
| 4.3 | sync_client + 同步冲突处理 + 设置页面 |
| 4.4 | AI 代理 API 服务器 + 预充值系统 + 支付对接（PayJS/支付宝） |
| 4.5 | 插件 SDK 开放（社区贡献的起点） |

### Phase 5：反馈闭环 + 增强（持续）

| 功能 | 描述 |
|------|------|
| 下载/图书→AI 分析 | 音频转文字、字幕提取、文本向量化→统一知识库 |
| 笔记→创作 | 笔记/感悟一键 AI 润色生成社媒文案 |
| 反馈监控 | 多平台发布数据采集→Soul 角色优化 |
| Soul 角色市场 | 预设社媒人设模板 |
| 多站点发布 | 从小红书扩展到 B站/抖音/微博/公众号 |
| 内容日历 | 可视化排期 + 多平台联动 |
| AI 自动化流水线 | 素材下载→AI 分析→创作→发布全自动 |

**与原方案的关键差异**：

| 维度 | 原方案 | 修正后 |
|------|--------|--------|
| Phase 1 范围 | 三个项目同时合并 | 仅 bilidownload 单独打包 |
| Phase 1 时间 | 3-4 周 | 1-2 个月（现实） |
| 验证时机 | 全部做完后 | 每个 Phase 结束时 |
| 前端策略 | 一开始就迁移 React | Phase 1 沿用 HTML，Phase 2 再迁移 |
| 桌面框架 | 仅 PyInstaller | Phase 1 PyInstaller，Phase 2 迁移 Tauri |
| 数据库 | 一开始就用 SQLAlchemy | Phase 1 沿用 aiosqlite，Phase 2 再统一 |
| 失败策略 | 无 | 每阶段设验证标准，不达标则调整方向 |

---

## 六、统一数据模型（核心表）

```sql
-- 统一用户
users (id, name, email, settings_json)

-- 下载记录（来自 bilidownload）
downloads (id, user_id, url, title, thumbnail, format, status, progress, file_path, created_at)

-- 书籍（来自 smartread）
books (id, user_id, title, author, file_path, format, processing_status, created_at)

-- 阅读笔记/摘抄（来自 smartread）
notes (id, user_id, book_id, chapter, content, note_type, created_at)
-- notes 可直接转为 whispers ↓

-- 灵感（来自 autosocialmedia）
whispers (id, user_id, source, source_type, content, category, tone, status, created_at)
-- source_type: 'manual' / 'note' / 'download' / 'ai'

-- 内容（来自 autosocialmedia）
contents (id, user_id, whisper_ids, title, copy, image_urls, platforms, status, scheduled_at, created_at)

-- 知识节点（统一图谱）
knowledge_nodes (id, user_id, graph_id, type, label, properties, created_at)
knowledge_edges (id, source_id, target_id, relationship, weight, graph_id)

-- 平台账号
platform_accounts (id, user_id, platform, account, cookies, browser, status)

-- 同步相关（启用云同步后）
sync_accounts (id, email, password_hash, sync_token, storage_used, storage_limit, plan_type)
sync_log (id, table_name, record_id, action, changed_at, synced_at)
-- 同步范围：笔记/图谱/灵感/设置/下载记录，不同步大文件
```

---

## 七、关键决策建议

| 决策 | 建议 | 理由 |
|------|------|------|
| **分发形式** | Phase 1: PyInstaller → Phase 2: Tauri 2.0 | PyInstaller 快速出 MVP，Tauri 提供专业 UX（系统托盘、签名更新、小体积） |
| **自动更新** | Tauri 内置 updater（Phase 2）| 原生支持增量更新和签名验证，比自建 update-server 可靠 |
| **前端框架** | 渐进迁移：HTML/JS → React + Tailwind | 避免"重写陷阱"，先用成熟界面验证产品 |
| **后端框架** | FastAPI（三个项目一致） | 无需额外学习，内嵌为本地服务 |
| **本地数据库** | Phase 1: aiosqlite → Phase 2: SQLAlchemy + SQLite | 渐进迁移，不一步到位增加复杂度 |
| **向量引擎** | ChromaDB（本地运行） | 无需外部服务，用户数据不离开本机 |
| **云同步** | 自建同步 API + PostgreSQL（Phase 4） | 仅同步结构化数据，大文件不同步；冲突用"最后写入胜出" |
| **AI 模式** | 两种：用自己的 Key / 用代理（加价 30-50%） | 代理提供场景化 prompt 模板作为差异点，不仅是 API 转发 |
| **支付** | PayJS（微信）/ 支付宝当面付 | 个人可接入，无需营业执照（支付宝当面付） |
| **浏览器扩展** | Manifest V3（Phase 4） | Chrome/Edge 兼容，Phase 4 再开发 |
| **CI/CD** | GitHub Actions + 自动化测试 | 闭源产品的质量保障 |
| **核心原则** | MVP 优先，渐进验证 | 每个 Phase 设验证标准，不达标不进入下一阶段 |

---

## 八、风险与缓解

| 风险 | 严重度 | 缓解 |
|------|-------|------|
| **做完了没人买** | ⚠️⚠️ 最高 | MVP 先行验证：Phase 1 仅打包 bilidownload，30 天内无付费用户则调整方向而非继续堆功能 |
| **闭源后社区贡献为零** | 中 | 付费用户群反馈驱动；Phase 4 开放插件 SDK，将"功能集合"变为"平台" |
| **PyInstaller → Tauri 迁移成本** | 中 | Phase 1 不追求 PyInstaller 完美 UX，Phase 2 迁移时前后端分离架构降低影响 |
| **前端重写陷阱** | 中 | 渐进迁移：Phase 1 沿用 HTML，Phase 2 基于 smartread React 扩展，不从头重写 |
| **移动端适配工作量** | 中高 | Phase 3 才开始考虑移动端，用 PWA + 响应式而非原生 App |
| **云同步开发成本被低估** | 中高 | 增量同步协议 + 冲突解决 + 加密传输，实际工作量是预估的 2-3 倍；Phase 4 才启动，用"最后写入胜出"简化冲突 |
| **AI API 成本转嫁不清** | 中 | 代理模式预充值，用户先付款后消费，不垫资；场景化 prompt 模板提供加价合理性 |
| **支付对接门槛** | 低 | 支付宝当面付个人可接入（0.6%费率），前期手动充值也可过渡 |
| **yt-dlp 版本更新** | 低 | exe 打包时锁定 yt-dlp 版本，自动更新推送新版本 |
| **social-auto-upload 被平台封杀** | 中高 | 准备 B 计划：人工确认后发布模式 + 关注官方 API 开放情况 |
| **三项目代码质量参差** | 中 | 不一步合并，而是逐模块移植；每个模块移植时统一代码风格 + 补充测试 |
| **数据丢失风险（用户本地）** | 中 | 提供数据导出/备份功能 + 云同步用户自动备份 |
| **三项目整合的"胶水代码"膨胀** | 中 | 统一数据模型（见第六节），用 SQLAlchemy ORM 做抽象层；避免在模块间写大量适配代码 |
