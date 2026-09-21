# AI Paper Reader

AI Paper Reader 是一个面向学生与科研人员的 AI 原生论文阅读器。项目计划提供 PDF 阅读、论文问答、选中文本翻译/解释/总结、可验证页码引用，以及本地模型与 OpenAI Compatible API 的切换能力。

当前状态：**Round 8 文本选择与 AI 操作已完成**。项目已具备 PDF 上传与逐页解析、React-PDF 页面阅读、文本层、翻页缩放、页码感知 Chunk、本地 Ollama Embedding、Top-K 检索、DeepSeek 受控回答、引用校验、点击引用跳转真实 PDF 页码，以及选中文字翻译、解释和总结。

完整进度、未完成功能和下一轮验收标准见 [开发进度](docs/PROGRESS.md)。当前翻译以“选择一段原文后处理”为范围，尚未提供整篇论文一次性翻译。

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
├─ scripts/test_models.py
├─ scripts/demo_retrieval.py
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

## 构建前端

```powershell
Set-Location .\frontend
npm.cmd run build
```

构建产物位于 `frontend/dist`。

## AI Provider API

后端启动后可使用以下开发接口：

- `GET /api/models/status`：检查 LLM 与 Embedding 的独立状态，不返回密钥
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
- 直接显示 PDF 页面，支持翻页、页码输入和缩放
- 中文或英文论文问答
- DeepSeek 仅根据 Top-K 证据生成回答
- 展示经过后端校验的证据编号、真实页码、相似度和论文原文
- 点击引用页码跳转到 PDF 对应页面
- 选择 PDF 原文后显示“翻译 / 解释 / 总结”工具栏
- DeepSeek 处理结果显示在右侧，并保留已校验原文和真实页码
- 后端拒绝不属于指定 PDF 页的伪造选中文字
- 桌面端 PDF 与 AI 结果面板同高显示、分别滚动
- 证据不足时拒绝生成无依据的结论
- 从最近论文列表恢复工作

页面会同时展示 AI 回答与其实际引用的 PDF 原文。页码由后端根据检索结果映射，模型不能自行提供任意页码。选择 PDF 文本后，可直接调用 DeepSeek 翻译、解释或总结；后端会先确认该文本确实存在于对应 PDF 页。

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
