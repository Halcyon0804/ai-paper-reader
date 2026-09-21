# AI Paper Reader 开发进度

更新时间：2026-09-21

## 当前阶段

当前完成到：**Round 8 — PDF Text Selection + AI Actions**。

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
→ DeepSeek 翻译 / 解释 / 总结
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
- DeepSeek 只依据选中的论文原文处理
- 右侧实时显示来源校验、模型请求和生成阶段，并逐段显示翻译内容
- 右侧显示 AI 结果、已校验原文、模型和来源页码
- 点击结果页码可返回 PDF 对应页面

## 已验证

- 后端自动化测试：`61 passed`
- 前端 `npm.cmd run lint`：通过
- 前端 `npm.cmd run build`：通过
- Ollama `qwen3-embedding:0.6b`：可用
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
- 真实选中文本 API：PDF 第 1 页 280 字符经 DeepSeek 成功翻译
- 浏览器文本选择：浮动“翻译 / 解释 / 总结”工具栏正常出现
- 浏览器翻译：DeepSeek 结果、已校验原文和第 1 页来源正常显示
- 模型目录：`D:\文件\ChatGPT\本地部署ai\models`

## 尚未完成

### PDF 阅读体验

- 在 PDF 页面中高亮证据
- 连续滚动阅读模式

### 翻译、解释与总结

选中文本的翻译、解释、总结和真实页码绑定已经完成。仍缺少：

- 对选中文本继续追问
- 整页或整篇论文翻译
- 翻译历史保存

### RAG 问答

- 流式回答 UI
- 多轮对话与上下文
- 回答历史保存

### 其他未完成项

- OCR
- 笔记与回答保存
- 文档删除和索引清理 UI
- 多论文联合检索
- 大规模专用向量数据库
- 扩充到更多论文的检索与回答质量评测集
- 登录、云同步与协作

## 下一步开发顺序

### Round 6 开始前 — Git 稳定快照

开始实现下一轮前，先检查 `git status`、确认 `.env` 和 API Key 不会被跟踪，并运行现有测试与构建。建议的首次提交信息为：

```text
feat: complete PDF parsing and semantic retrieval pipeline
```

基线文件已暂存，`.env` 已确认被忽略；提交因本仓库尚未配置 `user.name` 和 `user.email` 而未完成。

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
- [x] 使用 DeepSeek 处理选中文本，右侧展示结果。
- [x] 后端核对选中文字确实来自指定 PDF 页。
- [x] 结果保留原文、动作类型和真实 PDF 页码。

第一版只处理用户选中的文本，不做整篇论文一次性翻译。

### Round 9 — 引用跳转与原文高亮

- [x] 点击引用跳转到对应 PDF 页。
- 在证据区域高亮或定位对应原文。
- 完善引用校验失败和页码不存在时的降级提示。

前端工作暂缓。当前优先完成真实论文的检索、RAG 拒答和引用真实性验收。

### Round 10 — 笔记、历史、OCR 与评测

- 保存问答和笔记。
- 会话历史。
- OCR 队列和扫描版 PDF 提示。
- 文档管理与删除、索引清理。
- 真实论文检索与回答质量评测。

当前已新增 2502.15820v2 的中英文各 16 题页码级检索集、批量评测接口和命令行脚本。Query 侧任务指令已经消除英文评测中唯一的 Top-5 漏检，并将英文 Hit@1 从 `50.0%` 提升到 `62.5%`、MRR 从 `0.6844` 提升到 `0.7677`；中文跨语言评测 Hit@5 也达到 `100%`。RAG 端新增 6 道有答案问题和 3 道无依据问题，当前真实结果为 `9/9`，引用页、必要概念和拒答均通过。下一步应把同一套评测扩展到第二篇不同领域论文，避免只对单篇论文过拟合；随后再实现本地翻译模型路由。

## Round 6 验收结果

- [x] 问题经过 Top-K 检索后调用 DeepSeek 生成回答。
- [x] 回答中的引用只能对应实际检索到的证据。
- [x] 后端返回真实 PDF 页码和原文证据。
- [x] 证据不足时明确拒答，不编造结论或页码。
- [x] DeepSeek 不可用时显示安全错误，API Key 不出现在前端或日志中。
- [x] 原有上传、Chunk、索引和检索测试继续通过，并新增 RAG Mock 与 API 测试。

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

## 版本控制状态

当前仓库尚无初始提交。项目文件已暂存，但 Git 因没有配置本仓库的 `user.name` 和 `user.email` 而拒绝提交；需要用户提供希望使用的提交身份后再完成首次提交。
