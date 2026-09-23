# AI Paper Reader

AI Paper Reader 是一个面向学生与科研人员的 AI 原生论文阅读器。项目计划提供 PDF 阅读、论文问答、选中文本翻译/解释/总结、可验证页码引用，以及本地模型与 OpenAI Compatible API 的切换能力。

当前状态：**核心阅读与问答链路已完成，并在补 OCR 和跨论文评测**。项目已具备 PDF 上传与逐页解析、React-PDF 页面阅读、文本层、翻页缩放、页码感知 Chunk、本地 Ollama Embedding、Top-K 检索、DeepSeek 受控回答、引用校验、点击引用跳转并高亮真实 PDF 原文、本地 Qwen 翻译与 DeepSeek 解释/总结，以及按论文保存的历史、页码笔记、连续追问、重命名和带确认的删除。

Round 11 起，阅读体验也做了面向真实使用的调整：结果区改为多条卡片并列并支持钉住，PDF 提供完整缩放预设（自身尺寸 / 页面尺寸 / 50%–800%），译文与原文的正文字号拆成两套独立档位（12–26 号），PDF 默认只纵向滚动，并提供按容器宽度重排的「文本」阅读模式；笔记支持五色分类。

Round 12 补上导航与续读：左侧可展开「缩略图 / 目录」侧栏（缩略图带尺寸滑块，目录优先读 PDF 内嵌书签，没有书签时从正文标题推断章节），右侧提供「返回上次阅读页面」按钮，并按论文记住上次读到第几页。同时修复了选择缩放百分比后页面无限变宽、不停闪烁的问题。功能差距分析见 [docs/FEATURE_GAPS.md](docs/FEATURE_GAPS.md)。

Round 13 让笔记与导航更好用：选中 PDF 原文后点工具栏「笔记」即可把该段作为摘录存进笔记，之后点「定位」可跳回该页并高亮摘录原文（双向定位），有笔记的页码在缩略图上带圆点；笔记支持按颜色与「只看当前页」筛选、置顶、导出 Markdown。缩略图下拉时的回弹与闪烁已修复（高度改由 CSS `aspect-ratio` 预留、挂载按帧排队、关闭滚动锚定），导航侧栏右边缘可拖拽拉宽，缩略图随之变大。

Round 14 解决三件事：**摘录高亮覆盖整段**（长摘录不再只亮前半段，跨栏或图文混排时按句定位并合并多段色带，色带高度贴合字形）、**安装包在缺少本地模型时不再变成死按钮**（索引与提问始终可点，侧栏「本地模型自检」直接给出 `ollama pull` 命令；没有向量索引时提问自动退化为关键词检索）、以及**整篇论文的全文翻译**（在独立窗口按页流式翻译，可停止、续译、对照原文并导出 Markdown）。

Round 17 继续打磨阅读器手感：**放大后可以拖着看**（工具栏新增手型按钮，左键拖拽平移；任意模式下中键、或按住页面外的灰色空白也能拖，拖动过程直接写滚动位置、不触发重渲染），**工具栏按钮不再被挤成竖排**（「原文 / 文本」等控件改为不可收缩、文字不换行），**缩略图支持 1–3 列自适应分栏**（导航侧栏可拉宽到 760px，缩略图按可用宽度自动排 1 / 2 / 3 列，翻页时也只重画变化的缩略图），以及**换页不再让工具栏和侧栏一起闪烁**（`react-pdf` 的 `Document` / `Page` 改为 `suspense={false}`，加载占位收进 PDF 画布区，不再顶掉整个界面）。

完整进度、未完成功能和下一轮验收标准见 [开发进度](docs/PROGRESS.md)；已导入并建立索引的 LLM、多模态与机器视觉论文见 [本地论文库](docs/PAPER_LIBRARY.md)。


## 技术栈

- 前端：React、TypeScript、Vite、React-PDF / PDF.js
- 后端：Python 3.11、FastAPI、Uvicorn、HTTPX、PyMuPDF、SQLAlchemy、SQLite
- 模型接入：Ollama / OpenAI Compatible API
- 文本处理：页内自然边界切分、重叠窗口、PDF 页码与字符区间追踪
- 向量检索：`float32` SQLite 索引、余弦相似度、Top-K、Hit@K、Recall@K 与 MRR
- RAG：受控证据上下文、DeepSeek 结构化回答与后端引用校验

## 目录结构

```text
AI论文阅读器/
├─ backend/
│  ├─ app/
│  │  ├─ api/routes/
│  │  │  ├─ documents.py
│  │  │  ├─ health.py
│  │  │  └─ models.py
│  │  ├─ api/router.py
│  │  ├─ config.py
│  │  ├─ db/
│  │  ├─ main.py
│  │  ├─ services/
│  │  │  ├─ chunking.py
│  │  │  └─ pdf_service.py
│  │  └─ providers/
│  │     ├─ llm/
│  │     ├─ embedding/
│  │     └─ factory.py
│  ├─ tests/
│  ├─ requirements.txt
│  └─ requirements-dev.txt
├─ frontend/
│  ├─ src/
│  ├─ .env.example
│  └─ package.json
├─ data/
│  ├─ database/
│  ├─ papers/
│  └─ vector_db/
├─ scripts/
│  ├─ dev_restart.ps1          开发环境一键重启
│  ├─ test_models.py
│  └─ demo_retrieval.py
├─ 重启开发环境.bat            双击即重启前后端
├─ .env.example
└─ README.md
```

`data` 位于当前 D 盘项目目录中。上传的论文保存在 `data/papers`，SQLite 数据库保存在 `data/database`；这些运行数据默认不会提交到 Git。

## 首次配置

在项目根目录打开 PowerShell：

```powershell
Copy-Item -LiteralPath .env.example -Destination .env
```

项目已经使用 Conda 在 `.venv` 创建 Python 3.11 隔离环境。若需要重新创建：

```powershell
conda create --prefix .\.venv python=3.11 pip -y
.\.venv\python.exe -m pip install -r .\backend\requirements-dev.txt
```

如果默认 PyPI 下载较慢，可以只对本次安装使用镜像，不修改全局配置：

```powershell
.\.venv\python.exe -m pip install `
  --index-url https://mirrors.ustc.edu.cn/pypi/simple `
  -r .\backend\requirements-dev.txt
```

安装前端依赖：

```powershell
Set-Location .\frontend
npm.cmd install
```

## 启动后端

从项目根目录运行：

```powershell
.\.venv\python.exe -m uvicorn app.main:app --app-dir .\backend --reload --host 127.0.0.1 --port 8000
```

可访问：

- 健康检查：<http://127.0.0.1:8000/api/health>
- API 文档：<http://127.0.0.1:8000/docs>

## 启动前端

另开一个 PowerShell 窗口：

```powershell
Set-Location .\frontend
npm.cmd run dev
```

前端默认地址：<http://127.0.0.1:5173>

## 一键重启开发环境

改动后端代码、新增路由或修改 `vite.config.ts` 后都要重启这两个进程。双击项目根目录的「重启开发环境.bat」，或在 PowerShell 里运行：

```powershell
.\scripts\dev_restart.ps1              # 前后端都重启
.\scripts\dev_restart.ps1 -Backend     # 只重启后端
.\scripts\dev_restart.ps1 -Frontend    # 只重启前端
.\scripts\dev_restart.ps1 -NoBrowser   # 不自动打开浏览器
```

脚本会结束占用 8000 / 5173 的进程（默认只杀命令行含 `uvicorn` / `vite` / `npm` 的，避免误杀别的软件，端口被无关程序占用时会提示），等端口释放后在新窗口重新拉起两个服务，最后轮询 `/api/health` 与前端首页，就绪后打开浏览器。构建后的安装包内也有对应的「重启.bat」。

> **改这两个 `.bat` 时注意**：必须保存为 **CRLF 换行 + 纯 ASCII 内容**（如 `Start.bat` 那样）。cmd.exe 对 LF-only 的批处理会解析错位——曾把 `title …` 行和下一行吞成一个命令，报出 `'tle' 不是内部或外部命令`，导致 `powershell` 那行根本没执行、服务一个都没起来。中文提示一律放在 `.ps1` 里（`.ps1` 必须带 UTF-8 BOM），`.bat` 只保留 `@echo off` / `chcp 65001` / `cd /d "%~dp0"` / `title`（英文）/ 调用命令。

## 构建前端

```powershell
Set-Location .\frontend
npm.cmd run build
```

构建产物位于 `frontend/dist`。

## 打包分发给朋友

生成一个免安装的 Windows 目录包（冻结的后端 + 内嵌网页），朋友解压后双击「启动.bat」即可：

```powershell
Set-Location .\frontend
npm.cmd run build                                  # 1. 先单独构建前端

Set-Location ..
.\.venv\python.exe .\scripts\build_windows_package.py --no-frontend-build
```

产物：

- `dist/AI_Paper_Reader/` —— 目录包本体
- `dist/AI_Paper_Reader_Windows_x64.zip` —— 发给朋友的就是这个（约 40 MB）

> 前端产物是用 `--add-data frontend/dist:web` **打进 exe** 的，所以**改了前端必须重跑整个打包**，只替换 `dist/` 里的文件夹不会生效。
> 脚本内部按裸名 `npm.cmd` 调 PATH，而本机 npm 不在 PATH，所以分成上面两步执行。

朋友那侧只需要：解压 → 双击「启动.bat」→ 按向导填 DeepSeek API Key 并装好 Ollama。系统要求与常见问题（包括「三个模型都显示未就绪」的两种成因）都写在包内的 `使用说明.txt` 里。

## AI Provider API

后端启动后可使用以下开发接口：

- `GET /api/models/status`：检查主 LLM、翻译模型与 Embedding 的独立状态，不返回密钥
- `POST /api/models/chat/test`：进行一次普通聊天调用
- `POST /api/models/chat/stream`：以 NDJSON 逐块返回聊天内容
- `POST /api/models/embedding/test`：生成向量，只返回维度而不返回完整向量

普通聊天测试：

```powershell
$body = @{ message = 'Explain RAG in one sentence.' } | ConvertTo-Json
Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/models/chat/test' `
  -Method Post -ContentType 'application/json' -Body $body
```

模型状态测试：

```powershell
Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/models/status'
```

## PDF Document API

Round 3 提供以下接口：

- `POST /api/documents/upload`：上传并解析 PDF
- `GET /api/documents`：列出已上传论文
- `GET /api/documents/{document_id}`：查询论文元数据
- `PATCH /api/documents/{document_id}`：修改显示标题，不改原 PDF
- `DELETE /api/documents/{document_id}`：删除 PDF 及其索引、笔记和历史；此操作不可撤销
- `GET/POST /api/documents/{document_id}/notes`：查看或添加页码笔记；每条笔记带 `color`（`amber` / `rose` / `sky` / `mint` / `violet`，默认 `amber`）、`quote`（摘录自 PDF 的原文，可空，用于回跳高亮）和 `pinned`（置顶），传入未知颜色会被拒绝
- `POST /api/documents/{document_id}/full-translation/stream`：整篇论文按页流式翻译，见下文「Full Translation API」
- `PUT/DELETE /api/documents/{document_id}/notes/{note_id}`：更新（含改色）或删除笔记
- `GET /api/documents/{document_id}/history`：读取论文问答与选中文字结果历史
- `GET /api/documents/{document_id}/pages`：查询逐页文本
- `GET /api/documents/{document_id}/pages/{page_number}`：查询指定 PDF 页
- `GET /api/documents/{document_id}/chunks`：查询按原文顺序排列的 Chunk
- `GET /api/documents/{document_id}/chunks/{chunk_index}`：查询指定 Chunk
- `POST /api/documents/{document_id}/chunks/rebuild`：按当前配置重建 Chunk

PowerShell 上传示例：

```powershell
$form = @{ file = Get-Item -LiteralPath 'D:\论文\example.pdf' }
Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/documents/upload' `
  -Method Post -Form $form
```

普通中英文文本 PDF 会保存逐页文本与 PDF 页码。纯图片扫描件会保存文档和页面记录，并返回 `requires_ocr` 及 OCR 尚未支持的提示；本轮不会静默生成空答案。

相关配置位于根目录 `.env`：

```env
PAPER_STORAGE_DIR=./data/papers
DATABASE_URL=sqlite:///./data/database/ai_paper_reader.db
MAX_PDF_SIZE_MB=100
MIN_PAGE_TEXT_CHARS=20
CHUNK_SIZE_CHARS=1200
CHUNK_OVERLAP_CHARS=200
CHUNK_MIN_CHARS=80
EMBEDDING_BATCH_SIZE=16
RETRIEVAL_DEFAULT_TOP_K=5
```

每个 Chunk 都记录 `pdf_page_number`、`char_start`、`char_end` 和全局 `chunk_index`。切分只在单个 PDF 页内部进行，因此后续引用不需要猜测来源页码。重叠窗口用于降低答案落在切分边界时的漏检风险。

## Embedding Retrieval API

向量索引不会在上传时自动调用模型。上传完成后显式构建，确保 Ollama 暂时不可用时仍能正常保存 PDF：

- `POST /api/documents/{document_id}/index`：为全部 Chunk 生成并持久化向量
- `GET /api/documents/{document_id}/index/status`：检查索引完整性和模型匹配状态
- `POST /api/documents/{document_id}/search`：执行 Top-K 余弦相似度检索
- `POST /api/documents/{document_id}/retrieval/evaluate`：用标准答案页码计算 Recall@K
- `POST /api/documents/{document_id}/retrieval/benchmark`：一次计算 Hit@1/3/5、多页 Recall@K 与 MRR

检索请求示例：

```json
{
  "query": "What dataset did the authors use?",
  "top_k": 5,
  "min_score": 0.0
}
```

结果直接返回 Chunk 原文、PDF 页码、字符区间和相似度分数。索引同时记录 Provider、模型、维度和内容哈希；切换 Embedding 模型或重建 Chunk 后需要重新构建索引。

当前实现采用 SQLite 保存紧凑 `float32` 向量并进行文档内穷举检索，适合单篇论文 MVP。后续需要跨大量论文检索时，可以在保持 API 不变的情况下替换为专用向量数据库。

没有可用的 Embedding 模型时（例如安装包环境未装 Ollama），`POST /api/documents/{document_id}/ask` 会自动退化为**关键词检索**：同一批 Chunk 上做词频 / 逆文档频率打分，中文按字与双字切分。回答里带 `retrieval_mode`（`vector` 或 `keyword`），前端据此提示当前使用的是哪条路径。召回质量低于语义检索，但保证「提问」不会因为缺少本地模型而完全不可用。

`GET /api/models/status` 的每个组件还会返回 `hint`：当组件不可用时给出可直接照做的修复指令（例如 `ollama pull qwen3-embedding:0.6b`），安装包环境没有控制台日志，这条信息是用户唯一的线索。

## Full Translation API

整篇论文的翻译通过 SSE 按页推送，而不是等一个长请求返回：

- `POST /api/documents/{document_id}/full-translation/stream`：请求体可选 `start_page` / `end_page`，用于只翻译指定页段

事件类型依次为 `plan`（总页数、模型）、`block_start` / `token` / `block_done`（按段落分块的流式输出）、`page_done`（该页译文完成）、`done`；单段失败发 `block_error` 并继续，连续失败 3 次才整体中止并发 `error`，已完成的页面不会丢失。

前端入口有两个：阅读器标题栏的「全文翻译」在新窗口打开 `/translate.html?doc=<document_id>`，该窗口独立于主界面运行，按页展示译文、可展开对照原文，并支持停止、续译、重新翻译与导出 Markdown。已完成的页面写在 `localStorage`（键 `ai-paper-reader.full-translation.<document_id>`），关掉窗口或刷新后继续，不会从头再来。

## Retrieval Demo

确认 Ollama 已启动并下载 Embedding 模型：

```powershell
ollama pull qwen3-embedding:0.6b
```

启动后端后，另开一个 PowerShell 运行：

```powershell
.\.venv\python.exe .\scripts\demo_retrieval.py
```

不提供参数时，脚本会生成一篇三页的示例论文，并用中文问题跨语言检索英文原文。也可以换成自己的论文：

```powershell
.\.venv\python.exe .\scripts\demo_retrieval.py `
  --pdf "D:\论文\example.pdf" `
  --query "这篇论文使用了什么数据集？" `
  --top-k 5
```

脚本会依次上传 PDF、创建本地向量索引并打印最相关的页码、分数和原文片段。它不会调用 DeepSeek，也不会消耗聊天 API 额度。

## Retrieval Benchmark

项目提供可复现的页码级检索评测。评测集中的每个问题可以标注一个或多个正确 PDF 页码；后端只执行一次最大 Top-K 检索，同时报告：

- `Hit@K`：前 K 个 Chunk 是否至少命中一个正确页。
- `Recall@K`：前 K 个 Chunk 覆盖了多少正确页，多页问题也可评估。
- `MRR`：第一个正确页出现位置的平均倒数排名。

当前真实论文示例评测集位于 `evaluation/2502.15820v2.retrieval.json`。启动后端并确认该论文已经创建向量索引后运行：

```powershell
.\.venv\python.exe .\scripts\evaluate_retrieval.py `
  --document-id "替换为页面或 API 返回的文档 ID" `
  --dataset ".\evaluation\2502.15820v2.retrieval.json" `
  --output ".\evaluation\results\2502.15820v2.json"
```

评测只调用本地 Embedding 和向量检索，不调用 DeepSeek，不产生聊天 API 费用。完整 JSON 会保留每道题的正确页、检索页、首个正确排名及各 K 值结果，方便定位 Chunk 或 Query 需要优化的具体问题。

项目还提供同一批问题的中文跨语言版本：`evaluation/2502.15820v2.retrieval.zh.json`。当前 Qwen3 Embedding 配置会只在 Query 侧加入任务指令，论文 Chunk 保持原样，因此启用或调整指令不需要重建文档索引：

```env
RETRIEVAL_QUERY_INSTRUCTION=给定一个关于学术论文的问题，检索论文中能够回答该问题的相关段落
```

若切换到不使用检索指令的 Embedding 模型，将该值留空即可。16 道英文问题的实测由 `Hit@1 50.0% / Hit@5 93.8% / MRR 0.6844` 提升至 `Hit@1 62.5% / Hit@5 100% / MRR 0.7677`；16 道中文跨语言问题达到 `Hit@3 93.8% / Hit@5 100%`。

## Local Translation Benchmark

`evaluation/2502.15820v2.translation.json` 为选中文本本地翻译提供可复现基准。脚本会逐条调用真实 SSE 翻译接口，检查：

- 实际 Provider / 模型是否为 `ollama / qwen3.5:4b`。
- 选中原文和 PDF 页码是否经后端正确校验。
- 译文是否包含足够的中文，并保留引用编号、模型名和专业术语。
- 首个 token 延迟与完整翻译延迟的中位数和 P95。

```powershell
.\.venv\python.exe .\scripts\evaluate_translation.py `
  --document-id "替换为页面或 API 返回的文档 ID" `
  --dataset ".\evaluation\2502.15820v2.translation.json" `
  --output ".\evaluation\results\2502.15820v2.translation.json"
```

当前 4 题真实结果为 `4/4`，模型路由和来源校验均为 `4/4`。热态实测首 token 中位数 `0.16s`、P95 `0.26s`，总耗时中位数 `0.81s`、P95 `0.85s`。首次运行可能包含模型加载时间，不应与热态数据混为一谈。

## RAG Answer Benchmark

`evaluation/2502.15820v2.rag.json` 包含 6 道有答案问题和 3 道无依据问题。评测会真实调用 `/ask`，检查：

- 应回答的问题是否没有误拒答。
- 引用是否命中人工标注的真实 PDF 页。
- 回答是否覆盖必要概念。
- 无依据问题是否明确拒答。

```powershell
.\.venv\python.exe .\scripts\evaluate_rag.py `
  --document-id "替换为已索引的文档 ID" `
  --dataset ".\evaluation\2502.15820v2.rag.json" `
  --output ".\evaluation\results\2502.15820v2.rag.json"
```

该评测会调用当前 LLM，使用 DeepSeek 时会产生少量 API 用量。若只是调整人工标注或同义词，可以通过 `--reuse-responses` 复用已保存回答并重新评分，避免重复调用模型。当前 9 题集的真实结果为：整体 `9/9`、有据回答率 `100%`、概念覆盖通过率 `100%`、无依据问题正确拒答率 `100%`。该结果只说明当前论文和当前标注集通过，不代表所有论文上的泛化准确率。

## Web RAG Demo

后端启动后，另开一个 PowerShell 启动前端：

```powershell
Set-Location .\frontend
npm.cmd run dev
```

访问 <http://127.0.0.1:5173>，页面支持：

- 拖拽或选择 PDF
- 查看页数、文本页数、Chunk 与索引状态
- 一键调用 Ollama 创建本地向量索引
- 直接显示 PDF 页面，支持翻页与页码输入；缩放提供「自身尺寸 / 页面尺寸 / 50% / 75% / 100% / 125% / 150% / 200% / 300% / 400% / 800%」预设与 `−` / `＋` 微调，适应模式不产生横向滚动，显式放大超出视口时才允许横向滚动
- 「原文 / 文本」双阅读模式：文本模式用逐页解析文本按容器宽度重排，只纵向滚动，正文字号可调
- 放大后可拖着看：工具栏手型按钮切换拖拽模式（左键拖），任意模式下中键、或按住页面外灰色空白也能拖
- 正文字号（PDF 文本模式，12–26 号）与译文字号（结果区，12–26 号）互相独立，选择保存在本机
- 左侧「缩略图 / 目录」侧栏：缩略图可调大小、按面板宽度自适应 1–3 列、点击跳页、当前页高亮；目录优先读 PDF 内嵌书签，没有书签时从正文标题推断章节
- 右侧「返回上次阅读页面」按钮，以及按论文记忆的阅读位置（重新打开自动回到上次那一页）
- 中文或英文论文问答
- DeepSeek 仅根据 Top-K 证据生成回答
- 展示经过后端校验的证据编号、真实页码、相似度和论文原文
- 点击引用页码跳转到 PDF 对应页面；文本模式下用 `<mark>` 高亮定位到的原文
- 选择 PDF 原文后显示“翻译 / 解释 / 总结”工具栏
- 本地 Qwen 翻译或 DeepSeek 解释/总结显示在右侧，并保留已校验原文和真实页码
- 译文与问答各自保留为结果卡片，可钉住；提问不会清掉译文
- 后端拒绝不属于指定 PDF 页的伪造选中文字
- 桌面端 PDF 与 AI 结果面板同高显示、分别滚动
- 证据不足时拒绝生成无依据的结论
- 从最近论文列表恢复工作
- 在右侧“历史记录”中恢复该论文之前的问答、翻译、解释和总结结果
- 阅读笔记可用五种颜色分类，并关联 PDF 页码；选中原文可存为摘录并回跳高亮，支持按颜色/当前页筛选、置顶与导出 Markdown
- 论文自身的引用链接（正文里的 `[12]`、「见第 3 节」）可点击跳转，外部链接（DOI、网址）在新窗口打开；工具栏显示本页可点击的链接数量

页面会同时展示 AI 回答与其实际引用的 PDF 原文。页码由后端根据检索结果映射，模型不能自行提供任意页码。选择 PDF 文本后，普通翻译调用本地 Ollama 模型，解释和总结继续调用 DeepSeek；后端会先确认该文本确实存在于对应 PDF 页。

论文里的引用链接由 pdf.js 渲染成注释层（`.annotationLayer`）中的锚点，点击后交给 react-pdf 的 `Document.onItemClick`：内部引用跳到被引页，并按 PDF 目标坐标把落点滚到视口上方三分之一；`externalLinkTarget="_blank"` 保证 DOI 之类的外部链接在新窗口打开，不会把阅读器本身导航走。跳页后工具栏会闪现「已跳到引用位置 · 第 N 页」。工具栏常驻的「可点击引用 N / 本页无引用链接」来自本页注释统计——如果论文本身没做引用超链接（arXiv 常见，扫描版必然如此），点击文字不会跳转，这时显示的就是原因，而不是工具坏了。

完成的问答与选中文字结果会写入本机 SQLite。历史记录保留生成时的原文、引用与页码快照；失败请求不会写入。接口：`GET /api/documents/{document_id}/history`，默认返回最近 30 条。当前历史是单次问答记录，还没有多轮上下文对话。

## Local Translation Model

选中文本操作使用两个独立 Provider：

```text
translate           → TRANSLATION_*（默认 Ollama qwen3.5:4b）
explain / summarize → LLM_*（默认 DeepSeek）
paper RAG QA        → LLM_*（默认 DeepSeek）
```

安装本地翻译模型：

```powershell
ollama pull qwen3.5:4b
```

配置：

```env
TRANSLATION_PROVIDER=ollama
TRANSLATION_MODEL=qwen3.5:4b
TRANSLATION_BASE_URL=http://127.0.0.1:11434
TRANSLATION_API_KEY=
TRANSLATION_TIMEOUT_SECONDS=120
TRANSLATION_THINK=false
```

翻译任务不需要模型输出推理轨迹，因此默认关闭 Qwen thinking，可避免推理占用生成时间后出现空正文。翻译接口的返回值会记录实际使用的 Provider 和模型，因此可以确认翻译没有静默转发到 DeepSeek。若本地模型不可用，接口会明确返回 Provider 错误，不会偷偷产生云端 API 费用。

## DeepSeek API Setup

当前示例配置使用 DeepSeek 作为 LLM。先创建只在本机使用的 `.env`：

```powershell
Copy-Item -LiteralPath .env.example -Destination .env
notepad .env
```

然后填写：

```env
LLM_PROVIDER=openai_compatible
LLM_MODEL=deepseek-flash
LLM_BASE_URL=https://api.deepseek.com
LLM_API_KEY=粘贴你自己的密钥
```

模型名与 Base URL 由配置控制，代码中没有写死 DeepSeek。当前模型名称请以 [DeepSeek 官方文档](https://api-docs.deepseek.com/) 为准。

DeepSeek 当前官方文档没有提供 Embeddings API，因此示例没有把 Embedding 指向 DeepSeek。Embedding 可保留本地 Ollama，或配置为另一个真正支持 `/embeddings` 的 OpenAI-compatible 服务。

## Local AI Setup

如需本地 Embedding 或本地 LLM，请先从 [Ollama 官网](https://ollama.com/download/windows) 安装 Windows 版本，然后运行：

```powershell
ollama serve
```

另开一个 PowerShell，按需下载小模型。项目不会自动下载模型：

```powershell
ollama pull qwen3-embedding:0.6b
```

如果也要使用本地 LLM，再按显存能力选择并下载较小的量化模型，然后修改 `.env`：

```env
LLM_PROVIDER=ollama
LLM_MODEL=你已安装的模型名
LLM_BASE_URL=http://127.0.0.1:11434
LLM_API_KEY=

EMBEDDING_PROVIDER=ollama
EMBEDDING_MODEL=qwen3-embedding:0.6b
EMBEDDING_BASE_URL=http://127.0.0.1:11434
EMBEDDING_API_KEY=
RETRIEVAL_QUERY_INSTRUCTION=给定一个关于学术论文的问题，检索论文中能够回答该问题的相关段落
```

6GB 显存不建议同时常驻大型 LLM 与 Embedding 模型。优先使用小型量化 LLM，或者采用 DeepSeek LLM + 本地 Embedding 的混合模式。

## Supported Provider Combinations

LLM 和 Embedding 配置完全独立，支持：

1. Local LLM + Local Embedding
2. Cloud LLM + Local Embedding
3. Local LLM + Cloud Embedding
4. Cloud LLM + Cloud Embedding

云端 Embedding 服务需兼容 `POST /embeddings` 与 `GET /models`。

## Provider Tests

运行不连接网络、不消耗 API 额度的自动化测试（包含 PDF 流水线）：

```powershell
.\.venv\python.exe -m pytest .\backend\tests -q
```

在正确填写 `.env` 后，运行真实模型连通性测试：

```powershell
.\.venv\python.exe .\scripts\test_models.py
```

该脚本只输出 provider、model、可用状态、回答字符数和向量维度，不输出 API Key。

## 下一阶段

下一轮将定位 RAG 引用对应的 PDF 文本区间并进行原文高亮，同时完善页码或引用定位失败时的降级提示。
