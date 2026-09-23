# AI Paper Reader 本地论文库

更新时间：2026-09-21

以下论文已从 arXiv 公开页面下载，通过 AI Paper Reader 上传接口完成逐页解析，并使用本地 `qwen3-embedding:0.6b` 建立 1024 维向量索引。原始下载文件保存在 `data/paper_inbox`，应用内的文档与索引保存在本地数据目录和 SQLite 数据库。

| 方向 | 论文 | arXiv | 页数 | Chunks | 文档 ID |
|---|---|---|---:|---:|---|
| LLM / Transformer | Attention Is All You Need | [1706.03762](https://arxiv.org/abs/1706.03762) | 15 | 50 | `9d019460-826f-4e41-8898-24800f3bef88` |
| 多模态大模型 | Visual Instruction Tuning (LLaVA) | [2304.08485](https://arxiv.org/abs/2304.08485) | 25 | 106 | `d53e1a0a-e8bd-436c-9b3b-cf011e3db6ba` |
| 机器视觉 / Transformer | An Image is Worth 16x16 Words (ViT) | [2010.11929](https://arxiv.org/abs/2010.11929) | 22 | 100 | `91c9c3a9-3138-4116-8062-69a50eb620db` |
| 深度学习 / 机器视觉 | Deep Residual Learning for Image Recognition (ResNet) | [1512.03385](https://arxiv.org/abs/1512.03385) | 12 | 179 | `ad9991c2-587d-4fa3-b4cd-d1ac02d122d0` |

## 检索冒烟验证

| 论文 | 验证问题 | Top-1 PDF 页 | 相似度 |
|---|---|---:|---:|
| Transformer | What are the two sub-layers in each encoder layer? | 3 | 0.6735 |
| LLaVA | How is the multimodal instruction-following data generated? | 2 | 0.7648 |
| ViT | How is an input image converted into a sequence for the Transformer? | 3 | 0.7457 |
| ResNet | What degradation problem motivates residual learning? | 3 | 0.7099 |

这些结果只是确认 PDF 文本、Chunk、Embedding 和 Top-K 检索链路已经在每篇新论文上实际工作，不代表完整检索准确率。后续可为每篇论文分别增加页码标注问题集和 RAG 拒答问题集。
