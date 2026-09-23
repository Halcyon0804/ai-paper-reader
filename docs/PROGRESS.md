# AI Paper Reader 开发进度

更新时间：2026-09-22

## 当前阶段

当前阶段：**阅读体验优化（Round 11 字号 / 缩放 / 文本重排，Round 12 导航侧栏与阅读位置）已完成，核心阅读、RAG 与选中文字操作保持可用**。

已经可以完成下面这条真实链路：

```text
上传 PDF
→ PyMuPDF 逐页解析
→ 保留 PDF 页码
→ 页内 Chunk
→ Ollama qwen3-embedding:0.6b
→ SQLite 持久化向量
→ Top-K 语义检索
→ 证据编号与受控上下文
→ DeepSeek 结构化回答
→ 后端引用校验与真实页码映射
→ React-PDF 显示论文页面
→ 前端展示回答和论文原文证据
→ 点击引用跳转对应 PDF 页
→ 选择 PDF 原文
→ 后端校验选中文字与真实页码
→ 本地 Ollama qwen3.5:4b 翻译 / DeepSeek 解释与总结
→ SSE 流式返回与实时生成进度
→ 右侧展示结果、原文与来源页码
```

## 已完成

### 项目基础

- React 19 + TypeScript + Vite 前端
- FastAPI 后端
- D 盘论文、数据库和模型存储
- `.env` 配置与密钥隔离
- DeepSeek OpenAI-compatible LLM Provider
- Ollama LLM / Embedding Provider

### PDF 与数据

- PDF 上传、大小与格式校验
- 中英文文本 PDF 逐页解析
- 双栏论文按栏重建阅读顺序（递归 XY-cut），左右栏与图注不再交错在同一行
- 文档、页面、Chunk SQLite 数据结构
- 扫描件识别为 `requires_ocr`
- 页码、字符起止位置与内容哈希追踪

### Chunk 与检索

- Chunk 不跨 PDF 页
- 中英文自然边界切分
- 重叠窗口
- Ollama 本地 Embedding
- `float32` SQLite 向量索引
- Top-K 余弦相似度检索
- Hit@K / Recall@K / MRR 页码评测 API
- 支持多正确页问题的真实论文评测集与命令行评测脚本
- 模型变更与索引失效检测

### 前端 Web Demo

- PDF 拖拽/选择上传
- 最近论文列表
- 页数、文本页、Chunk、索引状态
- 一键创建本地向量索引
- 中文/英文论文问答
- DeepSeek 回答与拒答状态展示
- 结果展示真实页码、证据编号、Chunk、相似度和原文
- FastAPI、Ollama 与 DeepSeek 状态提示
- 桌面和移动端响应式布局

### RAG 与引用校验

- `POST /api/documents/{document_id}/ask` 问答接口
- Top-K 检索结果构建受控上下文
- `C1`、`C2` 等证据编号
- DeepSeek JSON 结构化回答
- 后端拒绝未知证据编号和无引用结论
- 正文证据编号与结构化引用合并校验
- 证据编号映射真实 PDF 页码和原文
- 证据不足时安全拒答

### PDF 阅读器

- 只能通过文档 ID 读取 PDF 的安全文件接口
- 文件路径限制在配置的论文存储目录内
- React-PDF / PDF.js 按需加载
- PDF Canvas、文本层和注释层
- 上一页、下一页和页码输入
- 75%–200% 缩放
- 点击回答引用跳转到对应 PDF 页
- 桌面端 PDF 阅读器与 AI 结果面板保持同一视口高度并独立滚动
- 窄屏自动切换为单列阅读布局

### 文本选择与 AI 操作

- PDF 文本层支持鼠标选择
- 浮动工具栏提供“翻译 / 解释 / 总结”
- `POST /api/documents/{document_id}/selection-action` 接口
- `POST /api/documents/{document_id}/selection-action/stream` SSE 流式接口
- 后端拒绝不属于指定 PDF 页的伪造文本
- 跨空白与 PDF 断行连字符的来源匹配
- 翻译使用本地 Ollama `qwen3.5:4b`，论文原文不需发送给云端
- 解释与总结使用 DeepSeek，只依据选中的论文原文处理
- 翻译 Provider 与主 LLM Provider 独立配置，本地翻译失败时不会静默改用云端
- 本地翻译默认设置 `TRANSLATION_THINK=false`，避免 thinking 轨迹耗尽生成时间后返回空正文
- 右侧实时显示来源校验、模型请求和生成阶段，并逐段显示翻译内容
- 右侧显示 AI 结果、已校验原文、模型和来源页码
- 点击结果页码可返回 PDF 对应页面
- 选中整段摘要或正文时，即使 PDF.js 文本层与解析文本存在行内差异也不会被误判为来源不符

## 已验证

- 后端自动化测试：`71 passed`
- 前端 `npm.cmd run lint`：通过
- 前端 `npm.cmd run build`：通过
- Ollama `qwen3-embedding:0.6b`：可用
- Ollama `qwen3.5:4b`：可用，作为本地翻译模型
- 真实 Embedding：1024 维
- 三题真实检索评测：Recall@1 = `3/3`
- 16 题英文检索原始基线：Hit@1 = `50.0%`、Hit@3 = `81.2%`、Hit@5 = `93.8%`、MRR = `0.6844`
- Query 指令优化后英文评测：Hit@1 = `62.5%`、Hit@3 = `87.5%`、Hit@5 = `100%`、MRR = `0.7677`
- 中文跨语言评测：Hit@1 = `50.0%`、Hit@3 = `93.8%`、Hit@5 = `100%`、MRR = `0.7104`
- Query 指令可通过 `.env` 独立配置，不影响文档向量，也不需要重建索引
- 多正确页问题评测：同时记录 Hit@K、宏平均 Recall@K、首个正确排名和 MRR
- RAG 最终验收集：6 道有答案问题 + 3 道无依据问题
- RAG 真实验收：整体 `9/9`、有据回答率 `100%`、概念通过率 `100%`、正确拒答率 `100%`
- RAG 评测支持复用已保存回答重新评分，调整标注时不重复消耗 API
- 浏览器真实检索：数据集问题 Top-1 命中 PDF 第 2 页
- 真实 RAG：DeepSeek 中文回答成功，引用 `C1` 映射 PDF 第 2 页
- 真实拒答：证据不足时返回 `refused=true`
- 浏览器端到端：回答、模型状态、引用页码和原文证据均正常显示
- 浏览器 PDF：真实论文第 1–2 页渲染、文本层和 125% 缩放通过
- 浏览器引用跳转：回答的“第 2 页”引用成功定位到 PDF 第 2 页
- 真实选中文本 API：PDF 第 1 页英文经本地 `qwen3.5:4b` 成功翻译，响应标记 `ollama / qwen3.5:4b`
- 本地翻译热身实测：同一 PDF 第 1 页句子在 `1.09s` 内返回完整译文
- 真实 SSE 翻译：依次收到 `verified` / `requesting` / `generating` / `token` / `done`，逐段内容与本地模型信息完整
- 本地翻译基准：4 题质量、模型路由和来源校验均为 `4/4`
- 本地翻译热态延迟：首 token 中位数 `0.16s`、P95 `0.26s`；总耗时中位数 `0.81s`、P95 `0.85s`
- 已导入 Transformer、LLaVA、ViT 和 ResNet 四篇公开论文，共 74 页，全部完成文本解析与本地向量索引
- 四篇新论文的 Top-1 语义检索冒烟验证全部返回相关页，详见 `docs/PAPER_LIBRARY.md`
- 阅读工作区右侧 Paper Assistant 宽度由最高 400px 扩大为响应式 480–640px，并提高回答、来源与输入字号
- 真实解释 API：同一段 PDF 第 1 页原文经 DeepSeek 成功解释，响应标记 `openai_compatible / deepseek-flash`
- 浏览器文本选择：浮动“翻译 / 解释 / 总结”工具栏正常出现
- 浏览器翻译：已校验原文和第 1 页来源正常显示；切换本地翻译后后端 API 已实机验证
- Ollama 模型：`qwen3.5:4b` (3.4 GB) 与 `qwen3-embedding:0.6b` (639 MB)
- 双栏文本修复：ResNet 第 1 页“摘要”与“1. Introduction”整段选择的来源校验由失败变为通过
- 跨栏选择修复：从摘要拖到右栏正文的长选择会带上 Figure 1 的坐标轴文字，其顺序与页面阅读顺序不同；长选择改为同时按词表覆盖率校验，ResNet 第 1 页从摘要到右栏的 164 种连续选择范围全部通过
- 重新解析全部 8 篇论文并重建切片：ResNet 12 页/65 切片、ViT 22 页/75 切片、LLaVA 25 页/97 切片、Attention 15 页/47 切片、2502.15820v2 9 页/31 切片
- 切片内容不再混入图注与相邻栏文字，检索证据可读性提升
- 重新解析后本地向量索引已清空，需要在阅读工作区重新点击“创建索引”

## Round 11 — 阅读体验优化

本轮针对真实用户反馈优化，改动全部围绕“阅读是长任务，交互不能按单次操作设计”这一判断。功能差距分析见 [FEATURE_GAPS.md](FEATURE_GAPS.md)。

### 结果区不再互相覆盖

- 原文缺陷：`App.tsx` 中原先维护 `ragAnswer` 与 `selectionResult` 两个状态，结果区是 `selectionResult ? ... : ragAnswer ? ...` 的互斥分支，且 `handleSearch` 会执行 `setSelectionResult(null)`。因此提一个问题就会清掉译文。
- 现在改为统一的结果卡片列表 `ResultEntry[]`，命中 `kind` 为 `selection`（翻译 / 解释 / 总结）或 `rag`（问答）。
- 每次新增结果只替换**同类型且未钉住**的上一张卡片；点击「钉住」后该卡片永不被自动替换，也不会被「清空未钉住」清除。
- 生成新一轮结果时，进度卡显示在结果列表顶部，已有卡片不再被隐藏。
- 单张卡片可单独移除（×）。
- 历史记录恢复行为也改为追加结果卡片，不再清空另一类结果。

### 字号可调（2026-09-22 修订：改为「号」档位并拆分两套）

- 首版为四档（中 / 大 / 特大 / 超大）；按用户对照文献工具反馈后改为离散「号」档位：`12 / 14 / 16 / 18 / 20 / 22 / 24 / 26 号`，与常见翻译工具的尺寸菜单一致。
- 拆成**两个互相独立**的字号，因为读原文和读译文是两种任务：

| 目标 | 变量 | 默认 | 控制入口 | localStorage 键 |
|---|---|---|---|---|
| PDF 文本重排正文 | `--reading-*` | 16 号 | PDF 工具栏（文本模式） | `ai-paper-reader.reading-size` |
| 译文 / 回答 / 引用原文 / 笔记 | `--result-*` | 18 号 | 结果区标题栏「字号」下拉 | `ai-paper-reader.result-size` |

- 变量由 `reading.ts` 的 `readingMetrics()` 计算后写成 `.app-shell` 的内联样式，不再使用 `data-reading-size` 属性选择器，支持任意档位。
- 共享组件 `ReadingSizeSelect.tsx`（原生 `<select>`，保留键盘可达性）同时用于 PDF 工具栏与结果区。
- 顶栏原先的「A− / 字号 / A＋」已移除，避免与工具栏控件重复。
- 界面基础字号保持 11px 起。

### 只保留纵向滚动

- `.pdf-viewport` 由 `overflow: auto` 改为 `overflow-x: hidden; overflow-y: auto`。
- 页面宽度默认由容器宽度决定（`renderedWidth`），100% 及以下的适应模式下不会产生横向滚动条。
- 横向滚动只在用户显式放大到超过视口宽度时出现（见下节），因此 `.pdf-viewport.is-zoomed` 才恢复 `overflow-x: auto`。

### PDF 页面缩放

- 缩放控件的选项为 `自身尺寸 / 页面尺寸 / 50% / 75% / 100% / 125% / 150% / 200% / 300% / 400% / 800%`，即桌面 PDF 阅读器的常见预设。
- 逻辑集中在 `zoom.ts`：`ZoomValue = 'width' | 'page' | number`；`自身尺寸` 等于适应宽度、`页面尺寸` 等于整页适应；数字档位按页面**原始**宽度（`page.originalWidth`）乘以百分比渲染，因此 100% 就是页面自身的物理尺寸。
- UI 在 `ZoomMenu.tsx`：一个「当前档位 ▾」触发按钮 + `−` / `＋` 逐档微调，菜单内高亮当前档位，支持 Esc 与点击外部关闭。
- 档位写入 `localStorage`（键 `ai-paper-reader.pdf-zoom`）。`−` / `＋` 从适应模式出发时会先落在相邻预设上，不会跳档。
- 触发按钮在适应模式下会同时显示解析出的实际百分比（例如「自身尺寸 127%」）。
- 需要横向滚动时 `.pdf-viewport.is-zoomed` 生效：`overflow-x: auto`、文档改为左对齐、页面取消 `max-width: 100%`，避免放大后出现无法滚到的左侧裁切。

### 文本重排阅读模式

- 阅读器新增「原文 / 文本」模式切换。
- 文本模式使用 `GET /api/documents/{id}/pages` 返回的逐页解析文本，按容器宽度重排为单栏，字号由阅读字号档位控制。改字号只改变行长与行高，不会产生横向滚动。
- 全部页面纵向连续排列，滚动时自动同步当前页码。
- 证据跳转在文本模式下用 `<mark>` 高亮；先按证据前缀直接匹配，失败后回退到「连续词序列 + `\s+` 正则」，以吸收换行与空白差异。无法匹配时沿用「已跳到页码，未能自动定位原文」提示。
- 文本模式下仍可划词，浮动「翻译 / 解释 / 总结」工具条可用；来源校验逻辑复用原有后端校验。
- 页面无文本（扫描件）时明确提示并引导切回原文模式。

### 笔记颜色

- `Note` 模型新增 `color` 字段，取值 `amber` / `rose` / `sky` / `mint` / `violet`，默认 `amber`。
- `initialize_database()` 增加轻量迁移：SQLite 下检测 `notes` 表缺少 `color` 列时执行 `ALTER TABLE notes ADD COLUMN color VARCHAR(16) NOT NULL DEFAULT 'amber'`，已有笔记自动落到默认色，不需要重建数据库。
- 后端校验未知颜色（返回 422）。
- 前端新增五色选择器，笔记条目左侧显示对应色条，编辑时回填原色。

### 导航侧栏：缩略图与目录

- PDF 工具栏最左侧新增两个面板按钮（缩略图 / 目录），对应 `PdfSidePanel.tsx`；再次点击同一按钮即收起，面板内也有收起箭头。
- **缩略图**：按 `numPages` 渲染每一页的缩略图，当前页高亮（左侧色条 + 边框），点击即跳页，跳页后自动把当前缩略图滚到中间。
- 面板顶部有缩略图尺寸滑块（76–216px，可拖动也可用 `−` / `＋`），面板宽度随缩略图宽度变化；档位写入 `localStorage`（键 `ai-paper-reader.thumb-width`），滑块的读写与钳制在 `zoom.ts`。
- 缩略图用独立的 `<Document>`，react-pdf 的 documentCache 会按 `file` 复用同一个 PDFDocumentProxy，不会重复解析；每个缩略图再用 `IntersectionObserver` 延迟挂载（`rootMargin: 320px`），长论文不会一次性渲染几十个 canvas。
- **目录**：优先读取 PDF 内嵌大纲（`pdf.getOutline()` + `getDestination()` / `getPageIndex()` 解析出真实页码），保留层级缩进。
- 多数 arXiv 论文没有内嵌书签，此时回退到 `inferOutlineFromPages()` 从逐页解析文本推断章节（`outline.ts`）：
  - 接受规范写法的章节名（Title Case 与全大写两种形态，如 `Introduction` / `INTRODUCTION`，另支持 `A Appendix` 字母前缀），严格大小写可以排除表格里的 `method` 这类小写标签；
  - 接受 `3.1. Residual Learning` 这类编号标题，**并校验同级的 `1、2、3…` 编号连续**，正文里的 `1) ...` 列表项过不了这一关；
  - 标题正文部分再做「无标点、无数字、≤12 词、不以 is/we/that 等虚词开头」的过滤，用来剔除 `4. Our model is trained end to end` 这类句子；
  - 少于 3 条时视为识别失败，直接显示「没有内嵌书签，也没能识别出章节」，不展示噪声。
- 真实论文实测：LLaVA 25 页识别出 8 条、ViT 22 页 11 条、ResNet 12 页 12 条（含 `3.1`–`3.4`、`4.1` 等子节层级）。推断出的目录会明确标注「PDF 未内嵌书签，以下目录由正文标题推断」。

### 返回上次阅读页面与阅读位置记忆

- 阅读器右侧新增悬浮竖排按钮「返回上次阅读页面」，仅在**发生过跳转**时出现：逐页翻页（±1）不会设置返回目标，点击缩略图 / 目录 / 引用跳转 / 手动输入页码后才会出现，避免一直打扰。
- 阅读位置按论文记录在 `localStorage`（`readPosition.ts`，键 `ai-paper-reader.read-positions`，最多 80 条），重新打开论文时自动回到上次那一页，并在提示条显示「已回到上次阅读的第 N 页」。

### 修复：选择缩放百分比后页面不停闪烁、加载不出来

- 原因：`<Page onLoadSuccess>` 回调里的 `page.width` / `page.height` 是**已经按请求宽度缩放后**的尺寸（react-pdf 用 `getViewport({ scale })` 定义这两个 getter），代码却把它当成原始宽度写回 `pageNaturalWidth`；而渲染宽度又按 `pageNaturalWidth × 百分比` 计算，于是每渲染一次宽度就乘一次百分比，页面无限变宽并持续重渲染。
- 修复：改用 `page.originalWidth` / `page.originalHeight`，并在写回 state 前做差值比较，尺寸不再变化时直接返回同一个值，彻底切断重渲染环。


### 本轮验证

- 后端自动化测试：`84 passed`（新增笔记颜色与轻量迁移两条用例）
- 前端 `npm.cmd run lint`：`0 warnings and 0 errors`
- 前端 `npm.cmd run build`：通过
- 真实后端冒烟：`/api/health` 正常；`/api/documents` 返回 4 篇论文；`/api/documents/{id}/pages?limit=300` 返回 25 页且首頁 `has_text=true`；`POST /notes` 指定 `violet` 返回 `color=violet`；非法颜色返回 `422`
- 轻量迁移已在真实数据库上生效（`notes` 表成功补列）

### 尚未验证

- 浏览器端视觉与交互回归：本机没有可用的浏览器内核（`ms-playwright` 目录下无 Chromium，全局也未安装 `agent-browser`），安装需要约 500MB 且 C 盘空间紧张，因此本轮未做截图验证。需要人工在浏览器中确认字号档位、结果区钉住、文本模式与笔记颜色四项的观感。

## Round 13 — 笔记锚定、缩略图滚动与可拖拽侧栏

### 笔记摘录与双向定位

- 选中 PDF 原文后，工具栏多出「笔记」按钮；点击后选中文字成为笔记的**摘录**（`quote`），并自动带上所在页码，右侧笔记面板随即打开。
- 笔记列表里每条摘录会以引用块显示；点「定位」跳到该页并复用引用高亮逻辑把摘录原文标出来（双向定位）。
- 缩略图页码上有笔记的页面显示一个琥珀色小圆点。
- **高亮是持久的，不只在点定位的那一刻**：新增 `frontend/src/noteHighlight.ts`，把「摘录 → 文本位置」的统一查找抽出来，原文模式用 `getClientRects()` 画出带笔记颜色的半透明方块，文本模式渲染成 `<mark class="reader-note-mark is-颜色">`；翻到该页就能看到自己标过的地方，点「定位」的那一条额外脉冲两下并自动滚到它。
- 匹配门槛：证据片段要求归一化后 ≥12 字符，笔记摘录放宽到 ≥8（读者可能只选了一个短语，宁可少漏也不要不高亮），并额外尝试 120/40 字符前缀与词序列回退以吸收换行差异。
- 多个标记重叠时按起点排序、先到先得，证据高亮优先级高于笔记，不会被笔记盖掉。

### 笔记筛选、置顶与导出

- 面板顶部可按颜色筛选（点同一色再取消）、勾选「只看第 N 页」、一键导出当前筛选结果为 Markdown 文件。
- 「置顶」改写同一条笔记的 `pinned` 字段，后端列表按 `pinned desc, created_at desc` 排序，置顶项浮到最前。

### 后端改动

- `Note` 增加 `quote: Text | null` 与 `pinned: Boolean NOT NULL DEFAULT 0`；`_SQLITE_ADDED_COLUMNS` 增加两条 `ALTER TABLE`，老数据库启动时自动补列。
- `NoteInput` / `NoteResponse` 同步增加 `quote`、`pinned`。

### 修复：缩略图下拉回弹、闪烁加载一次

原因有三处，一起修掉：

1. **高度靠 JS 现算**：缩略图框的高度是 `Math.round(width * aspect)`，一旦 `aspect` 还没取到或发生变化，整列高度随之变化，滚动位置被浏览器夹回去 → 改成 CSS `aspect-ratio`，高度只由宽度和比例决定，且骨架改为框自身的背景色，不再用子节点替换，出现 canvas 时布局零变化。
2. **一批缩略图同时挂载**：快速下拉时几十个 `<Page>` 同时进入 pdf.js 渲染队列，主线程卡住 → 新增 `thumbQueue.ts`，每帧最多放行两个挂载，`rootMargin` 提高到 480px 让缩略图提前就绪。
3. **浏览器滚动锚定**：`.pdf-thumb-list` 加 `overflow-anchor: none` + `overscroll-behavior: contain`；自动滚动到当前页的 effect 改为按 `tab:页码:宽度` 组成的 key 判断，只有真正翻页/切标签/改宽度时才滚动，普通拖拽不再被拉回。

### 侧栏可拖拽拉开

- 侧栏右边缘新增拖拽手柄（`role="separator"`，支持左右方向键微调 16px）。
- 宽度是**唯一**的尺寸来源：拖动或滑杆都改 `panelWidth`，缩略图宽度 = `panelWidth - 26`，因此拉宽侧栏时缩略图会一起变大（上限 420px）。
- 拖动过程中只写 DOM 的 `style.width`，松手才提交给 React，避免每帧重渲染所有已挂载的 canvas 导致手柄卡顿；宽度持久化在 `ai-paper-reader.panel-width`。

### 修复：高亮「重影」（一堆小方块叠在一起）

原因：PDF 文本层不是一段连续文本，而是**每个 PDF 文本段一个绝对定位的 `<span>`**，一行正常正文通常由 3–5 个 span 拼成，彼此还差一两个像素。`Range.getClientRects()` 会老老实实按 span 返回矩形，于是同一行冒出好几个小框；再叠上 `box-shadow` 的下划线／描边，就成了「重影」。

修法：

- 新增 `mergeRectangles()`（`noteHighlight.ts`）：按 `top` 分组、水平相接（间距 ≤6px）的矩形取并集，**每行只留一条干净的色带**。容差随矩形高度缩放，50%–400% 缩放下都成立；两栏排版中间有栏沟，间距远超 6px，不会被错误合并成跨栏色带。
- 笔记高亮与引用证据高亮**都**走这个合并，替换掉原来的逐 span 渲染。
- 视觉简化：去掉 `.note-highlight` / `.reader-note-mark` / `.reader-mark` 上的内阴影与描边（内联 `<mark>` 会按行断开，任何描边都会每行重复一次，同样是重影来源），只保留一层淡色平涂。
- 定位强调改为**只给第一行加脉冲环**，且动画结束回到完全透明，不会留下常驻的第二层轮廓。
- 同一条笔记被定位时不再叠加绘制引用证据矩形，避免同一段文字被涂两层。

### Ctrl + 滚轮只缩放论文

- 在 `.pdf-viewport` 上用**原生非被动监听**（`addEventListener('wheel', h, { passive: false })`）拦截 `ctrlKey` 的滚轮：React 的合成 `onWheel` 注册为 passive，`preventDefault()` 无效，拦不住浏览器的缩放手势。
- 只绑在页面视口上，所以缩略图、工具栏、助手面板上的 Ctrl+滚轮仍然是浏览器缩放——正好对应「除非鼠标不在论文界面」。
- 缩放以**鼠标位置为锚点**：先用 `zoomAnchorRef` 记下指针在页面内容坐标系里的位置，页面按新宽度渲染后在 `useLayoutEffect` 里把 `scrollLeft/scrollTop` 换算回去，光标下的那一点不会跑掉。
- 文本模式没有缩放概念，Ctrl+滚轮改为按档位调整正文字号（`stepReadingSize`）。

### 缩略图改为进入即全量预加载

- 去掉 `IntersectionObserver` 懒加载：面板一打开就把**所有页**排队渲染，`thumbQueue.ts` 每帧放行 3 个（后台静默完成，25 页约 8 帧）。往下滑不用等，往回翻不会重新渲染。
- 两个 Tab 现在都保持挂载，用 `hidden` 属性切换（配套 `[hidden] { display: none !important }` 压过 flex 的 display），切到目录再切回来不会重建缩略图。
- 缩略图框的高度仍由 CSS `aspect-ratio` 预留、骨架仍是框自身的背景，所以预加载过程中列表高度零变化，不会出现之前那种回弹。

### 目录分层折叠

- 默认只列出最浅层级；有下级的条目前面出现 `›` 箭头，点箭头展开/收起，点标题仍然跳转。
- 顶部提供「展开全部 / 收起全部」，底部提示"已折叠 N 个下级条目"。
- 折叠算法：遍历扁平 outline 数组，遇到未展开的分支就把 `level` 压成隐藏阈值，后续 `level` 更深的行全部跳过，直到遇到 `level` 不大于阈值的行再解除。缩进用 `level - 最浅层级`，避免 PDF 书签层级不从 0 开始时整体缩进一大截。
- 主视图仍是一次渲染一页（按需加载），没有改成预加载——用户明确说主画面可以加载。

### 排查：为什么「高亮没生效，只跳到页码」

实测证据：`notes` 表当时只有 `color`，没有 `quote` / `pinned`；运行中后端（8000 端口）的 `/openapi.json` 里 `NoteInput` 仍然只有 `content` / `pdf_page_number` 两个字段。

结论：**进程一直在跑旧的 FastAPI**。旧代码里 pydantic 会静默忽略多余字段，所以 `quote` 既没报错也没落库，前端拿到的笔记 `quote` 全是 `null`，自然只能跳页码。

处置：

- 用项目自身的迁移把列补上（`initialize_database()`，与启动时走的是同一段代码），复查已生效。
- 前端补上「为什么没高亮」的可见性：没有摘录时点「链接到原文」会提示原因；笔记条目显示「无摘录」标签；编辑这类笔记时给出补摘录指引。
- 「笔记」按钮在**编辑状态下**会把摘录补到正在编辑的那条笔记，而不是新建一条，这样迁移前写下的笔记也能获得锚点。

### 本轮验证

- 后端 `pytest -q`：`85 passed`（新增一条覆盖 quote 归一化、pinned 与置顶排序的用例）
- 前端 `npm.cmd run lint`：`0 warnings and 0 errors`
- 前端 `npm.cmd run build`：通过

### 尚未验证

- 仍无浏览器视觉回归（本机无 Chromium 内核，C 盘空间紧张）：笔记色块的实际观感、脉冲动画与重叠情形需要人工确认一次。

## Round 14 — 摘录高亮完整覆盖、安装包可用性与全文翻译

### 修复：长摘录只高亮前半段，位置也对不上

两个独立原因叠在一起。

**原因一（覆盖不全）**：`findTextRange` 把候选做成 `[full.slice(0, 240), full.slice(0, 120)]`，**归一化后的完整摘录从未参与匹配**。归一化会去掉空格与标点，240 个「有效字符」大致相当于 280–300 个原始字符，所以一段 300 字以上的摘录永远只亮前一小截。

**原因二（分句永远切不开）**：新加的分句回退把**已归一化**的字符串拿去按 `.` `!` `?` `;` 切分——可归一化恰恰把这些分隔符全删了，整段摘录因此只有一个「句子」，分句分支形同虚设，遇到 PDF 内容流顺序与阅读顺序不一致（双栏、图文混排）时只能退回 75% 前缀匹配，位置自然错。

修法（`noteHighlight.ts`）：

- 新增 `findTextRanges(layer, text, minLength)`，按优先级依次尝试：**完整摘录** → **逐句匹配**（用原始带标点文本切句，逐句在归一化后的页面文本里查找，允许乱序时回到串首重找，覆盖率 ≥60% 才采用）→ 递减前缀（75%/50%/30%）→ 词序列。返回**多个** `Range`，而不是只返回第一个。
- `findTextRange` 保留为「取第一个 Range」的兼容包装；引用证据高亮与笔记高亮都改用 `findTextRanges`。
- 新增 `collectHighlightRects(ranges, origin)` 统一把多个 Range 转成合并后的矩形列表，顺带修掉「框的位置不合适」：文本层 span 的高度包含 ascender/descender，整块涂色会明显高于字形并略偏上，现在按 `top + height×0.14`、`height×0.74` 收进字形中部，看起来才像马克笔划过的位置。
- `mergeRectangles` 的水平合并容差从固定 6px 改为 `max(6, height×0.3)`：两端对齐的行词间距很宽，固定容差会把一行拆成两条色带。
- 文本重排模式同步改进：`findQuoteSpans`（原 `findQuoteInText`）同样按完整 → 逐句 → 前缀 → 词序列匹配，一条笔记可以产生多个 `<mark>`。

验证方式见下方「本轮验证」——本机没有浏览器内核，改用「`tsc` 单文件编译 + Node 里 stub `createTreeWalker` / `createRange`」直接跑真实定位函数。

### 修复：安装包安装后无法创建索引、无法提问（按钮点不动）

**原因**：`canIndex = selectedDocument && chunkCount > 0 && embeddingStatus?.available`。朋友的机器没装 Ollama，`available` 恒为 `false`，按钮永久 `disabled`；`indexingReady` 同理让「Ask」也点不动。界面上没有任何解释，看起来就是坏了。另外前端 API 基址写死 `http://127.0.0.1:8000/api`，`.env` 改过 `APP_PORT` 就会整体连不上。

修法分三层，让功能真的可用而不只是「能点」：

1. **不再用模型可用性当禁用条件**：`canIndex` / `canAsk` 只要求论文已解析出 Chunk。点「创建本地索引」会真的发起请求，失败时把 `explainError` 的消息与后端给的 `hint` 拼在一起显示。
2. **侧栏「本地模型自检」**：论文库里常驻一个小面板，列出索引向量模型 / 问答模型 / 翻译模型各自的状态，带「重新检测」按钮；不可用时直接显示后端返回的修复命令（例如 `ollama pull qwen3-embedding:0.6b`）。全部就绪时面板自动隐藏。`GET /api/models/status` 因此新增 `hint` 字段。
3. **关键词检索兜底**：新增 `KeywordRetrievalService`，在向量索引不可用（或 embedding 服务直接不可达）时接管 `/ask`。打分为 TF-IDF 变体：词频饱和（`min(tf, 4)`）乘 IDF，再按 `sqrt(chunk_len / 600)` 做长度归一；中文按单字 + 双字切分，英文按词。回答带 `retrieval_mode: "vector" | "keyword"`，前端在回答卡片上提示「本次使用关键词检索」。
4. **API 基址**：未显式配置 `VITE_API_BASE_URL` 时，开发环境用 `http://127.0.0.1:8000/api`，打包产物改用**同源相对路径 `/api`**（打包后由后端托管网页），端口改成什么都跟着走。

### 新增：全文翻译（独立窗口）

- 后端 `POST /api/documents/{document_id}/full-translation/stream`：SSE 按页推送。`FullTranslationService` 把论文切成「块」（默认 2600 字符，按句边界切，超长单句再按字符切），逐块调用翻译 Provider，事件为 `plan` / `block_start` / `token` / `block_done` / `page_done` / `done`，单段失败发 `block_error` 继续，连续失败 3 次才整体 `error` 中止。
- 前端新增第二个 Vite 入口 `translate.html` + `src/translationMain.tsx` + `src/FullTranslation.tsx`，阅读器标题栏的「全文翻译」用 `window.open` 打开 `/translate.html?doc=<id>`。
- 窗口内按页列出：「已翻译 / 翻译中 / 等待翻译」三态，流式 token 用 `ref` 缓冲 + 120ms 节流刷新（否则每个 token 一次 `setState` 会拖慢长文），可展开「对照原文」。
- 已完成的页面写入 `localStorage`（键 `ai-paper-reader.full-translation.<document_id>`），支持**继续翻译**、**重新翻译**、**停止**（`AbortController`）与**导出 Markdown**。字号复用结果区的 `--result-*` 档位。

### 本轮验证

- 后端 `pytest -q`：**94 passed**（新增 `test_keyword_retrieval.py` 5 条、`test_full_translation.py` 4 条，覆盖中文关键词检索、RAG 降级与 `retrieval_mode`、分块不丢字、SSE 逐页顺序与页段限制）
- 前端 `npm.cmd run lint`：`0 warnings and 0 errors`
- 前端 `npm.cmd run build`：通过（产物含 `dist/index.html` 与 `dist/translate.html` 两个入口）
- `noteHighlight` 定位逻辑：用 `tsc` 单文件编译后在 Node 里 stub DOM 跑真实函数，7 项断言全通过——连续摘录、**>1150 字符长摘录完整覆盖**、乱序双句两段都定位、跨页无关文本不误命中、短摘录仍可命中

### 尚未验证

- 全文翻译窗口的实时观感（流式节流是否跟手、对照原文的展开高度）与长文（50 页以上）下的整体耗时，需要一次真实论文的人工确认。
- 打包版在「无 Ollama」机器上的实际表现（自检面板文案、关键词检索的回答质量）需要一次实机验证。

## Round 15 — 修复：PDF 里的引用链接点击无反应

**原因**：注释层渲染是正常的，坏在导航链路上。pdf.js 给每个 `/Link` 注释生成一个 `<a>`，内部引用（正文里的 `[12]`、「见第 3 节」）在 `LinkAnnotationElement._bindLink` 里绑的是：

```js
link.href = linkService.getDestinationHash(destination)   // react-pdf 实现返回 '#'
link.onclick = () => { if (destination) linkService.goToDestination(destination); return false }
```

`goToDestination` 解析出目标页后调用 `Document.viewer.scrollPageIntoView`，而 react-pdf 这个方法只认两条路：

```js
if (onItemClick) { onItemClick({ dest, pageIndex, pageNumber }); return }
const page = pages.current[pageIndex]
if (page) { page.scrollIntoView(); return }
warning(false, 'An internal link leading to page N was clicked, but …')
```

本应用一次只挂载**一页**（`<Page pageNumber={pageNumber}>`），`pages.current` 里只有当前页那一格，而且从未给 `<Document>` 传过 `onItemClick`。于是每次点引用都落进 `warning(false, …)`：控制台一条警告，界面上什么也不发生。

顺带排除的干扰项：`.annotationLayer` 在 pdf.js 自带样式里是 `pointer-events: none` + `section { pointer-events: auto }`、`z-index: 3`，高于 `.textLayer`（`z-index: 0`）；本项目的 `.note-highlight`（4 / 聚焦时 6）与 `.evidence-highlight`（5）都是 `pointer-events: none`，点击没有被遮住。`.textLayer.selecting ~ .annotationLayer section { pointer-events: none }` 这条「选中期间禁用链接」的规则在这一版 pdf.js 里根本没被触发（源码里搜不到 `selecting`），也不是原因。

**修法**（`PdfViewer.tsx` + 新增 `src/pdfLinks.ts`）：

1. `<Document>` 补 `onItemClick={handleCitationJump}`，内部引用改为跳到目标页；同时补 `externalLinkTarget="_blank"` + `externalLinkRel="noopener noreferrer"`，DOI 之类的外部链接在新窗口打开——此前 `target` 为空，点一下会把整个单页应用导航走。
2. **精确落点**：`dest` 数组带 PDF 用户空间坐标（原点在左下角），`destinationTop` 取 `XYZ` 的第 2 个参数、`FitH` / `FitBH` 的第 1 个参数，`destinationShare` 用目标页的 `view` 把它换算成「页面高度的百分之几」（y 轴翻转），`destinationScrollTop` 再定出滚动位置，落点放在视口上方三分之一处而不是贴顶。
3. **时序**：目标页挂载后才量得到高度，所以跳页时先把 `PendingDestination` 存进 ref，等该页文本层渲染完成（`textLayerVersion` 变化）再消费；页面还没挂载就返回 `false` 留到下一轮重试；此刻用户若已翻到别页则直接丢弃。
4. **可解释性**：`onGetAnnotationsSuccess` 统计本页真正可点的链接数（`subtype === 'Link'` 且带 `url` / `dest` / `action`，与 pdf.js 是否真的生成 `<a>` 一致），工具栏显示「可点击引用 N」或「本页无引用链接」。论文本身没做超链接时（arXiv 常见、扫描版必然如此）不会跳转，这句提示就是答案。跳转成功后另有一句 4 秒的「已跳到引用位置 · 第 N 页」。
5. 样式：`.annotationLayer .linkAnnotation > a { cursor: pointer }`——内部引用的 `href` 只是 `#`，补上指针光标；悬停高亮沿用 pdf.js 自带的黄色方块。

### 本轮验证

- 前端 `npm.cmd run lint`：`0 warnings and 0 errors`
- 前端 `npm.cmd run build`：通过（117 modules transformed）
- `pdfLinks` 断言：`tsc` 单文件编译后在 Node 里跑真实函数，**28 项全通过**——`XYZ` / `FitH` / `FitBH` 取值、字符串 dest 与缺坐标返回 `null`、y 轴翻转后页面中点 = 0.5、越界坐标钳制到 0 / 1、落点位于视口上方三分之一、无坐标时只定位到页、负数滚动位置钳到 0、链接计数只统计能真正绑定的 `/Link`

### 尚未验证

- 真实论文里点引用的实际观感（本机没有浏览器内核，无法做点击回归）：跳转落点是否合适、外部链接新窗口行为、工具栏「可点击引用 N」的显示是否符合预期。

## Round 16 — 修复：一键重启的 .bat 直接被 cmd 解析坏

**现象**：双击「重启开发环境.bat」，窗口里只打印一句 `'tle' 不是内部或外部命令，也不是可运行的程序或批处理文件。`，紧接着就是 `请按任意键继续. . .`；前后端一个都没起来，浏览器停在 `127.0.0.1:5173` 拒绝连接。

**原因**：批处理文件的换行是 **LF（`0A`）**，而不是 Windows 批处理要求的 **CRLF（`0D 0A`）**，同时第 3 行还是带中文的 `title AI 论文阅读器 · 开发环境重启`。cmd.exe 的批处理解析器在 LF-only 文件上会和多字节字符错位：`title` 的前两个字母被吞掉、剩下的 `tle` 被当成命令名，**并且紧接着的 `powershell …` 那一行一起被吞** —— 所以脚本主体从未执行，只有一个 `pause` 在等按键。对照项目里一直好用的 `Start.bat`：CRLF，且内容**全是 ASCII**（中文提示都在 `start.ps1` 里）。

**修法**：

- `重启开发环境.bat` 与 `scripts/package/Restart.bat` 重写为 **CRLF + 纯 ASCII**，与 `Start.bat` 同构：`@echo off` / `chcp 65001 >nul` / `cd /d "%~dp0"` / 英文 `title` / `powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0…"`。
- 逐字节校验：两份文件 `crlf=7` / `crlf=6`、`lf-only=0`、`non-ascii=0`。用户可见的中文提示仍由 `.ps1` 输出（`.ps1` 带 UTF-8 BOM，不受影响）。
- 打包链路本来就安全：`build_windows_package.py` 用 `shutil.copy2` 逐字节复制 `Start.bat` / `Restart.bat`，不会改写换行；只有 `start.ps1` 走 `copy_text()`。已把修好的 `重启.bat`、`start.ps1`、`使用说明.txt` 同步进 `dist/AI_Paper_Reader/`。

### 本轮验证

- 两份 `.bat` 字节级检查：CRLF-only、零非 ASCII 字节，与可正常工作的 `Start.bat` 同构。
- 实际拉起服务并探测：5173 恢复监听（PID 8896），`GET /` 返回 200；`/src/main.tsx`、`/src/PdfViewer.tsx`、`/src/pdfLinks.ts` 均 200（Vite 正常编译本轮改动）；8000 上用户原有的 uvicorn `/api/health` 返回 200。

### 尚未验证

- 双击 `.bat` 本身无法在本机沙箱里验证（工具环境禁止调用 `cmd.exe`），只能靠字节级同构比对；下次由用户双击确认。
- `dist/AI_Paper_Reader/AI_Paper_Reader.exe` 仍是 2026-09-22 0:11 的构建，**不含 Round 14 的降级检索 / 全文翻译与 Round 15 的引用跳转**；要给朋友新版需重新跑 `scripts/build_windows_package.py`。

## Round 17 — 拖拽平移、工具栏文本溢出、缩略图分栏与换页闪烁

**本轮四个问题**（均来自实机截图反馈）：

| # | 现象 | 根因 | 修法 |
| --- | --- | --- | --- |
| 1 | 放大后看不到右侧内容，没有顺手的方式平移 | 原文模式只有滚动条，没有抓手式平移 | 新增手型工具按钮 + 中键拖拽 + 页面外灰色空白拖拽三入口 |
| 2 | 工具栏「原文 / 文本」文字超出色块 | `.pdf-toolbar` 是 `flex-wrap: wrap`，控件默认可收缩，空间紧张时按钮被压成一字一行 | 工具栏直接子项 `flex-shrink: 0`，模式切换按钮加 `white-space: nowrap` |
| 3 | 缩略图展开后始终一列，宽面板里大片留白 | 缩略图宽度按「面板宽度 − 内缩」单列计算，没有分栏概念 | 新增 `thumbLayout()` 按可用宽度算 1~3 列，面板上限 520 → 760 |
| 4 | 点缩略图换页时，工具栏和侧栏跟着一起闪烁刷新 | `<Page>` 加载期间会 suspend，而全应用唯一的 `<Suspense>` 边界包着整个懒加载 `PdfViewer` | `Document` / `Page` 全部改 `suspense={false}`，加载态交给各自的 `loading` prop，局部化 |

### 拖拽平移（需求 1）

- 三个入口共用 `handleViewportPointerDown`：手型工具已开启时左键、任意模式下中键、以及点在页面外灰色空白处（`!target.closest('.react-pdf__Page')`）。
- 按下后挂 window 级 `pointermove` / `pointerup` / `pointercancel`，直接写 `viewport.scrollLeft` / `scrollTop`，不走 React 状态，因此拖动过程不触发重渲染。
- **不误伤既有交互**：`.annotationLayer a`（引用链接）与 `.selection-toolbar`（选中文字浮条）在 `target.closest()` 里被排除；`is-pan-ready` 只在 `panMode && mode === 'pdf'` 时生效，文本重排模式既不显示抓手也不禁止选词。
- 拖动开始时清掉当前选区和悬停笔记（`setActiveSelection(null)` / `setHoveredNote(null)`），避免拖完残留一个错位的浮条。

### 工具栏文字溢出（需求 2）

- `flex-shrink: 0` 加在 `.pdf-toolbar > :not(.pdf-toolbar-spacer)` 上 —— 只保护真实控件，间隔器仍可自由伸缩吸收空间。
- 模式切换按钮补 `white-space: nowrap` 与 `padding: 0 11px`，保证「原文」「文本」始终是一行。

### 缩略图分栏（需求 3）

```ts
export const THUMB_COLUMN_GAP = 12
export const THUMB_COLUMN_WIDTH = 150
export const MAX_THUMB_COLUMNS = 3
export const MAX_PANEL_WIDTH = 760      // 原为 520

export function thumbLayout(panelWidth: number): ThumbLayout {
  const available = Math.max(MIN_THUMB_WIDTH, clampPanelWidth(panelWidth) - PANEL_TO_THUMB_INSET)
  const wanted = Math.round(available / THUMB_COLUMN_WIDTH)
  const columns = Math.min(Math.max(wanted, 1), MAX_THUMB_COLUMNS)
  const width = Math.floor((available - (columns - 1) * THUMB_COLUMN_GAP) / columns)
  return { columns, width: clampThumbWidth(width) }
}
```

- 布局用 CSS Grid：`grid-template-columns: repeat(var(--thumb-columns, 1), minmax(0, 1fr))`，列数通过内联 `--thumb-columns` 传入。
- **关键细节**：react-pdf 会在列表里插入自己的包装元素（`.pdf-thumb-document`）。给它 `display: contents`，否则它会变成一个占满整行的布局盒，分栏直接失效。空状态 `.pdf-side-empty` 用 `grid-column: 1 / -1` 横跨整行。
- 顺手做了两处翻页性能优化：`PageThumbnail` 改 `React.memo`；`onSelectPage` 用 ref 转成稳定回调（`selectRef` / `selectPage`），翻页时不再重渲染全部缩略图 canvas。
- 自动滚动改用 `getBoundingClientRect()` 相对计算。原来依赖 `offsetTop`，在列表变成多列网格后 `offsetTop` 的含义已经不同，会出现滚错位置。

### 换页闪烁（需求 4）

`App.tsx:1028` 的那个 `<Suspense>` 是应用里唯一一个，包住了整个懒加载的 `PdfViewer`。react-pdf 的 `<Page>` 在页面加载期间会 suspend，这个 suspend 会一路上冒到那个最外层边界，于是 fallback 把工具栏、侧栏整体替换掉 —— 用户看到的就是「一起闪烁刷新」。

修法是把加载状态局部化：`PdfViewer` 里的 `Document` / `Page`，以及 `PdfSidePanel` 缩略图里的 `Document` / `Page`，全部显式声明 `suspense={false}`，改用各自的 `loading` prop 承担占位。这样换页只重画 PDF 画布区，工具栏和侧栏完全不受影响。

### 本轮验证

- `npm run lint`：`Found 0 warnings and 0 errors`。
- `npm run build`：`117 modules transformed`，`built in 1.56s`，`tsc -b` 无报错。
- dev server 上四个改动模块（`PdfViewer.tsx` / `PdfSidePanel.tsx` / `zoom.ts` / `App.css`）均返回 200，Vite 编译无报错。
- `zoom.ts` 用 `tsc` 单文件编译后在 Node 里跑分栏断言，**25 项全通过**：列数边界（240→1 列 / 300→2 列 / 450→3 列）、每列宽度与面板宽度匹配、异常入参回落、以及所有面板宽度下列都放得下。
- 自测中修掉两个断言暴露的问题：`thumbLayout(NaN)` 曾返回 `columns: NaN`（`Math.round(NaN)` 穿透了 `Math.min/Math.max`），已让 `available` 走 `clampPanelWidth` 兜底；`thumbLayout(5000)` 的期望值因面板上限调成 760 而更新。

### 尚未验证

- 拖拽手感、分栏视觉效果、换页是否真的不再闪烁 —— 这三项都需要真实浏览器，本机没有 Chromium 内核（`AppData\Local\ms-playwright` 下无浏览器），无法做视觉回归，等用户实机确认。
- 手型工具与文本选中在同一页面上的边界情况（例如拖到一半滑出 viewport）未做自动化覆盖，指针事件依赖 window 级监听兜底。

### Round 17 补丁 — 「原文 / 文本」文字超出选中框（CSS 优先级）

**现象**：上一轮的 `flex-shrink: 0` + `white-space: nowrap` 之后，按钮不再被压成竖排，但文字改成了**横着溢出色块**：「原文」撑出白色胶囊之外，「文本」被推到右边，两个分段控件的胶囊都不贴合文字。

**根因**：`App.css` 里同一个文件内的一场优先级冲突，和 Round 11 踩过的是同一个坑，只是当时漏了这两个控件。

| 规则 | 行号 | 特异性 |
| --- | --- | --- |
| `.reader-mode-switch button { width: auto; padding: 0 11px; }` | 774（旧） | (0,1,1) |
| `.pdf-toolbar button { width: 28px; height: 28px; }` | 1152（旧） | (0,1,1) |

特异性相同，**后者位置更靠后所以生效** —— 「原文 / 文本」按钮被强行压成 **28px 宽**，而它左右各有 11px 内边距，内容盒只剩 6px；再叠上 `white-space: nowrap`，24px 宽的两个汉字只能从胶囊里横着溢出去。旧版没有 `nowrap`，同样的宽度会让文字**换行成一字一行**，这其实就是用户上一轮报的「文字超出来了」 —— 同一个根因的两种表现。

`.reader-panel-switch`（缩略图 / 目录图标按钮）也中招，`width: 30px` 被压成 28px。

**修法**：给这两个分段控件的全部规则加上 `.pdf-toolbar` 前缀，特异性升到 (0,2,1)，不再依赖文件内的书写顺序：

```css
.pdf-toolbar .reader-mode-switch button { width: auto; min-width: 46px; padding: 0 11px; white-space: nowrap; }
.pdf-toolbar .reader-panel-switch button { width: 30px; }
```

顺带给按钮加 `display: grid; place-items: center` 与 `min-width: 46px`，让两个汉字稳定居中、两个档位宽度一致不跳动。文件里这两段都留了注释说明**前缀不能删**（全项目 `.pdf-toolbar button` 那条通用规则还有两处、位置都在后面）。

**同类风险排查**：工具栏里的 `.zoom-menu` / `.zoom-trigger` / `.pdf-pan-toggle` 早就是 `.pdf-toolbar` 前缀（Round 11 的产物），`.size-select select` 不会被 `.pdf-toolbar input` 命中，所以本轮只有这两个分段控件受影响。

**验证**：`npm run lint` → `0 warnings and 0 errors`；`npm run build` → `117 modules transformed` + `built in 2.90s`。用 grep 复核了三条规则的**行号与特异性**（779 行 (0,2,1) 对 1158 行 (0,1,1)），确认新规则不受书写顺序影响。视觉仍需用户实机确认（本机无浏览器内核）。

### Round 17 补丁 — 重新打包 Windows 分发

`dist/AI_Paper_Reader/AI_Paper_Reader.exe` 与 `dist/AI_Paper_Reader_Windows_x64.zip` 之前都停在 **2026-09-22 00:11**，不含 Round 14（安装包降级检索 / 全文翻译）、Round 15（引用跳转）、Round 17 的任何改动 —— 因为前端产物是用 `--add-data frontend/dist:web` **打进 exe** 的，所以重新打包必须重跑构建。

用 `scripts/build_windows_package.py --no-frontend-build` 重打包（前端先单独 `npm run build`，因为脚本内部按裸名 `npm.cmd` 调 PATH，而本机 npm 不在 PATH）。产物：`dist/AI_Paper_Reader/` 文件夹 + `dist/AI_Paper_Reader_Windows_x64.zip`。

同时给 `scripts/package/使用说明.txt` 补了一条 FAQ：**「本地模型自检」三个模型都显示未就绪**怎么办 —— 按「Ollama 没启动」和「环境里的代理变量没生效」两类分别给处置办法，并给出用 `curl` 验证 Key 的一行命令。朋友拿到的第一份文档就会讲到这个坑。

## 尚未完成

### PDF 阅读体验

- 在 PDF 页面中高亮证据（原文模式下已完成，文本重排模式下为 `<mark>` 高亮）
- 连续滚动阅读模式（文本重排模式已支持整篇连续纵向滚动；原文模式仍是单页）
- 放大字号时的分栏重排（当前文本模式为单栏顺排）
- 原文模式的「选框缩放」（缩略图与百分比缩放已完成，拖框放大选区未做）

### 翻译、解释与总结

选中文本的翻译、解释、总结和真实页码绑定已经完成，整篇论文翻译已在 Round 14 落地（独立窗口、按页流式、可续译与导出）。仍缺少：

- 对选中文本继续追问
- 全篇译文的术语一致性校验（当前按块独立翻译，长文里同一术语可能出现不同译法）

### RAG 问答

- 流式回答 UI（当前只有选中文字操作走 SSE，问答仍是一次性返回）
- 跨论文的多轮会话管理（当前只携带最近 3 轮同篇论文问答）

### 其他未完成项

- OCR
- 多论文联合检索
- 大规模专用向量数据库
- 扩充到更多论文的检索与回答质量评测集
- 登录、云同步与协作
- 笔记的页面内多色高亮批注（当前笔记可摘录原文并回跳高亮，但不在页面上留下持久的多色标记）

## 下一步开发顺序

### Git 稳定快照（已完成）

仓库已有首次提交，信息为：

```text
feat: complete PDF parsing and semantic retrieval pipeline
```

提交号为 `3c54869`。`.env` 已被忽略；后续开发改动仍在工作区，尚未形成新的提交。

### Round 6 — DeepSeek RAG Answer + Citation Validation（已完成）

优先完成项目的核心问答链路：

```text
Question
→ Local Embedding
→ Top-K Retrieval
→ Context Builder
→ DeepSeek API
→ Structured Answer
→ Citation Validation
→ Final Response
```

已完成：

1. 定义问题、回答、证据和引用的数据结构。
2. Context Builder 为命中 chunk 分配证据编号（如 `C1`、`C2`），保留文档 ID、页码和原文。
3. 约束 DeepSeek 只能依据提供的证据回答，并引用证据编号；证据不足时明确拒答。
4. 通过现有 `LLMProvider` 调用 DeepSeek。
5. 解析并校验结构化回答。
6. 后端根据证据编号映射真实 PDF 页码，不信任模型自行编写的页码。
7. 增加 RAG 问答接口，并让前端展示回答、引用页码和原文证据。
8. 增加 Mock 测试、API 集成测试和真实 DeepSeek 验证。

本轮没有加入 PDF.js、文本选择、翻译工具栏、笔记、OCR或多论文联合检索。

### Round 7 — PDF Viewer（已完成）

- [x] 增加安全的 PDF 文件读取接口。
- [x] 接入 PDF.js / `react-pdf`，支持页面显示、切换和缩放。
- [x] 保留可选中的 PDF 文本层。
- [x] 点击引用跳转到真实 PDF 页码。

### Round 8 — 文本选择与翻译/解释/总结（已完成）

- [x] 支持选择 PDF 中的文本并记录所在页码。
- [x] 增加“翻译 / 解释 / 总结”浮动工具栏。
- [x] 使用本地 `qwen3.5:4b` 翻译选中文本，使用 DeepSeek 进行解释与总结。
- [x] 后端核对选中文字确实来自指定 PDF 页。
- [x] 结果保留原文、动作类型和真实 PDF 页码。

第一版只处理用户选中的文本，不做整篇论文一次性翻译。

### Round 9 — 引用跳转与原文高亮

- [x] 点击引用跳转到对应 PDF 页。
- [x] 点击 RAG 引用或选中文字来源时，在 PDF 文本层匹配、滚动并黄色高亮对应片段；同页重复点击和缩放后可重新定位。
- [x] 无法在文字层精确匹配时只跳到页码，并明确提示“未能自动定位原文”，不显示错误高亮。

前端工作暂缓。当前优先完成真实论文的检索、RAG 拒答和引用真实性验收。

### Round 10 — 笔记、历史、OCR 与评测

- [x] 按论文保存单次问答、翻译、解释和总结的结果与来源快照，并在右侧恢复。
- [x] 按论文保存、编辑和删除页码关联笔记；右侧笔记面板可跳回 PDF 页。
- [x] 连续追问可携带最近 3 轮同篇论文问答，后端按论文校验历史记录；每次仍重新检索 PDF 证据并验证引用。
- OCR 队列和扫描版 PDF 提示。
- [x] 论文标题重命名（不修改原始 PDF 文件）。
- [x] 论文删除与 PDF、索引、笔记和问答历史的关联清理；界面要求用户二次确认。
- 真实论文检索与回答质量评测。

当前已新增 2502.15820v2 的中英文各 16 题页码级检索集、批量评测接口和命令行脚本。Query 侧任务指令已经消除英文评测中唯一的 Top-5 漏检，并将英文 Hit@1 从 `50.0%` 提升到 `62.5%`、MRR 从 `0.6844` 提升到 `0.7677`；中文跨语言评测 Hit@5 也达到 `100%`。RAG 端新增 6 道有答案问题和 3 道无依据问题，当前真实结果为 `9/9`，引用页、必要概念和拒答均通过。本地翻译路由与评测也已完成：翻译使用 `qwen3.5:4b`，4 题真实 SSE 基准均通过；解释、总结和 RAG 问答继续使用 DeepSeek。问答与选中文字结果现已持久化；下一步应重建昨天重新解析的论文索引，并将检索、RAG 与翻译评测扩展到第二篇不同领域论文。

2026-09-22 更新：上段提到的重建索引已完成。5 篇文本论文补建了本地向量索引（47、31、31、31、3 个 chunks），状态均为 ready；另 3 篇原本已索引。新增引用原文高亮、按论文删除及关联数据清理、多轮追问；现有论文未被删除。笔记与重命名也已完成。后端 82 个测试通过，前端 lint 与构建通过。仍待完成：第二篇不同领域论文的系统评测，以及扫描 PDF 的 OCR。当前机器没有 Tesseract 语言数据，官方数据源的本机 TLS 下载失败；因此 OCR 尚不能可靠启用，不能把扫描件标为已完成。

## Round 6 验收结果

- [x] 问题经过 Top-K 检索后调用 DeepSeek 生成回答。
- [x] 回答中的引用只能对应实际检索到的证据。
- [x] 后端返回真实 PDF 页码和原文证据。
- [x] 证据不足时明确拒答，不编造结论或页码。
- [x] DeepSeek 不可用时显示安全错误，API Key 不出现在前端或日志中。
- [x] 原有上传、Chunk、索引和检索测试继续通过，并新增 RAG Mock 与 API 测试。

## 页面文本维护

解析逻辑变更（例如按栏重建阅读顺序）后，用下面的命令让已导入论文重新生成页面文本和切片：

```powershell
.\.venv\python.exe .\scripts\reparse_documents.py
```

可加 `--document-id <id>` 只处理单篇论文。该命令会清空受影响文档的本地向量索引，需要在阅读工作区重新点击“创建索引”后再做检索或问答。

## 打包分发（Windows 绿色版）

生成可以发给其他人的绿色版（对方无需安装 Python）：

```powershell
.\.venv\python.exe .\scripts\build_windows_package.py
```

产物：

- `dist/AI_Paper_Reader/`：解压即用的程序目录，约 83 MB
- `dist/AI_Paper_Reader_Windows_x64.zip`：分发包，约 42 MB

对方的使用方式：解压后双击「启动.bat」。首次运行引导填写 DeepSeek API Key、检查 Ollama、下载 embedding 模型 `qwen3-embedding:0.6b`（约 640MB，仅首次），并可询问是否下载本地翻译模型 `qwen3.5:4b`（约 3.4GB）；配置完成后自动打开浏览器。

打包实现：

- 后端用 PyInstaller 冻结为 `AI_Paper_Reader.exe`，前端构建产物打包进 `web/`，由同一进程同一端口提供，因此不需要 CORS 与第二个服务
- 数据与配置写在程序目录下的 `data/` 与 `.env`，整体删除即可卸载
- 需要显式收集 OpenSSL 的 `libssl-3-x64.dll`，否则冻结后的程序在 `import ssl` 时崩溃
- `--assemble-only` 只刷新分发目录，适合修改启动脚本后快速重新打包

## 当前运行方式

后端：

```powershell
.\.venv\python.exe -m uvicorn app.main:app --app-dir .\backend --reload --host 127.0.0.1 --port 8000
```

前端：

```powershell
Set-Location .\frontend
npm.cmd run dev
```

浏览器：<http://127.0.0.1:5173>

### 一键重启（推荐）

改动后端代码、新增路由，或动了 `vite.config.ts` 之后都需要重启这两个进程。双击项目根目录的 **「重启开发环境.bat」** 即可，它会：

1. 结束占用 8000 / 5173 的旧进程，并等端口真正释放（避免 `address already in use`）；
2. 在新窗口里分别拉起 `uvicorn --reload` 与 `npm run dev`；
3. 轮询 `/api/health` 与前端首页，都就绪后自动打开浏览器。

默认只结束命令行里含 `uvicorn` / `vite` / `npm` 的进程；端口被其他软件占用时会跳过并打印它的命令行，确认要结束再加 `-Force`。也可以直接用脚本挑选范围：

```powershell
.\scripts\dev_restart.ps1              # 前后端都重启
.\scripts\dev_restart.ps1 -Backend     # 只重启后端
.\scripts\dev_restart.ps1 -Frontend    # 只重启前端
.\scripts\dev_restart.ps1 -NoBrowser   # 不自动打开浏览器
```

打包版（发给别人那份）同样有 **「重启.bat」**：它调用 `start.ps1 -Restart`，先结束已在运行的 `AI_Paper_Reader.exe` 再重新启动。原来的「启动.bat」在程序已运行时仍然只打开浏览器，不会重启，并在提示里指向重启入口。

脚本文件必须带 UTF-8 BOM：Windows PowerShell 5.1 读取无 BOM 的 `.ps1` 时按 ANSI（GBK）解码，中文注释和字符串会被解成乱码，进而报出「表达式中缺少右)`」这类假语法错误。打包脚本的 `copy_text()` 现在用 `utf-8-sig` 读、`utf-8-sig` 写，源文件带不带 BOM 都不会产生双 BOM。

`.bat` 是另一套要求：必须 **CRLF 换行 + 纯 ASCII 内容**，中文提示一律放在 `.ps1` 里。LF 换行的 `.bat` 会被 cmd 解析错位，见 Round 16。

## 版本控制状态

已有初始提交 `3c54869`。当前新增功能与昨天的修复仍是未提交的工作区改动；生成下一版安装包之前应先复查差异与密钥排除规则。
