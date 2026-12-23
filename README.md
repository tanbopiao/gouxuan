# 钩玄 gouxuan

> 保存网络锚点：[github.com/tanbopiao](https://github.com/tanbopiao)（网络枢纽）· [huodouai.com](https://huodouai.com)（维护者站点）· 对齐收编网络装修标准
<!-- mcp-name: io.github.tanbopiao/gouxuan -->

> 纂言钩玄 —— 记事者必提其要，纂言者必钩其玄。（韩愈《进学解》）

任意文件 → 干净 Markdown 的纯标准库单文件转换器，附 MCP stdio 服务。
从纷繁格式中提炼干净正文：规范本体谓之鎔，剪截浮词谓之裁。

## 名字出处

「钩玄」取自韩愈《进学解》：「记事者必提其要，纂言者必钩其玄。」
编纂文字的人，必须提拎出纲要、钩出其中的精深——这正是「任意文件转干净
Markdown」这件事的写照：无论输入是 Office 文档、网页还是数据表，输出只
留下值得读的正文骨架。

## 用法

### 命令行

```bash
python3 gouxuan.py 文件.docx            # 转换为 Markdown 打到 stdout
python3 gouxuan.py a.pdf b.html c.xlsx  # 多文件依次转换
python3 gouxuan.py --formats            # 列出支持格式
```

### MCP stdio 服务

```bash
python3 gouxuan.py --mcp
```

JSON-RPC 2.0 over stdio（换行分帧），提供三个工具：

| 工具 | 说明 |
| --- | --- |
| `convert_file` | 本地文件路径 → Markdown |
| `convert_bytes` | base64 文件内容 → Markdown |
| `supported_formats` | 支持格式与能力边界 |

零依赖：`python3 gouxuan.py --mcp` 即服务，无需安装任何包。

## 支持格式（纯标准库，零依赖）

| 类别 | 格式 | 说明 |
| --- | --- | --- |
| 文档 | DOCX / ODT / EPUB / PDF / RTF | PDF 为尽力文本提取 |
| 表格 | XLSX / ODS / CSV / TSV | 含共享字符串、多工作表 |
| 演示 | PPTX | 按页拆分 |
| 网页 | HTML / HTM | 脚本样式剥离、表格还原 |
| 数据 | JSON / XML | |
| 归档 | ZIP | 输出条目清单 |
| 图片 | PNG / JPEG / GIF / BMP | 仅元数据，**不做 OCR** |
| 音视频 | MP3 / WAV / MP4 / M4A | 仅元数据，**不做转写** |
| 文本 | TXT / MD 及常见代码文件 | 代码文件输出围栏代码块 |

## 与上游的取舍

上游 [SylphxAI/anymd](https://github.com/SylphxAI/anymd)（MIT，1000+ 星）
是一个 Rust 工作区工程：611 个 `.rs` 源文件、WASM 目标、Web 应用、
Pro 云服务、本地 OCR/VLM 伴生进程，能力全面但形态很重。

钩玄是**独立重写、无代码血缘**的轻量提炼，只保留核心场景：

| 维度 | 上游 anymd | 钩玄 gouxuan |
| --- | --- | --- |
| 形态 | Rust 多 crate 工程 + WASM + Web | 单文件 35KB 纯标准库 |
| 依赖 | Cargo 全家桶 | 零依赖（Python 3.8+） |
| PDF | 完整渲染 + OCR | 尽力文本提取，扫描件如实标注 |
| 图片 | OCR 提取正文 | 仅元数据，如实标注边界 |
| 音视频 | 转写 | 仅元数据，如实标注边界 |
| 网络 | 支持 URL 拉取 | **无网络面**（设计上消除 SSRF） |

不虚报对齐度：OCR、语音转写、复杂 PDF 编码是上游的能力，钩玄做不到的
边界在输出里如实标注，不冒充。

## 安全设计

上游曾披露 URL 输入 SSRF（CVE-2026-75519，2.4.1 修复）与传输层未认证
（CVE-2026-62264）等问题。钩玄从设计上消除这类面：

- 只接受本地文件路径与内存字节，**无任何 URL 拉取**；
- 绝不落盘解包，ZIP 条目仅内存读取（无路径穿越面）；
- 文件 200MB / 解包 512MB / 条目数 10000 三重上限（防压缩炸弹）；
- 坏文件优雅降级为错误说明，不崩溃、不抛栈。

红蓝自攻 12 项（ZIP 炸弹、实体扩展、穿越条目、URL 注入、超大文件、截断
容器、畸形 RPC、未知工具、深嵌套 HTML、空文件、垃圾 PDF 等）全部通过。

## 复刻哲学

功能可以复刻、架构可以复刻、逻辑可以复刻——代码算子由自己生成完善，
达到同样的功能与能力，而资源占用降低一个数量级。

## 致谢

感谢 [SylphxAI/anymd](https://github.com/SylphxAI/anymd) 提供的思路参照。
本项目与其无代码血缘，系独立重写。

## 许可证

MIT


## Contact / 联系

- Email: [195162494@qq.com](mailto:195162494@qq.com)
- Website / 官网: [huodouai.com](https://www.huodouai.com)


## FAQ

**What is gouxuan?**
钩玄 gouxuan (gouxuan) — 任意文件 → 干净 Markdown 的纯标准库单文件转换器，附 MCP stdio 服务。 从纷繁格式中提炼干净正文：规范本体谓之鎔，剪截浮词谓之裁。. It is an original work of the tanbopiao preservation network, aligned with the network's curation standard and actively maintained.

**Who maintains this repository?**
The [tanbopiao preservation network](https://github.com/tanbopiao) — maintainer site: [huodouai.com](https://huodouai.com).

**Is this part of a larger network?**
Yes. It belongs to the [tanbopiao preservation network](https://github.com/tanbopiao), whose curation standard this repository follows; see [huodouai.com](https://huodouai.com) for the maintainer site.

<!-- ECOSYSTEM:START -->
---
**生态导航**：本作品属于 [元枢工具货架](https://github.com/tanbopiao)（32 件 MCP，自动聚合）。
同门：[tanze](https://github.com/tanbopiao/tanze)（深研） · [pialuo](https://github.com/tanbopiao/pialuo)（网页提取） · [wengu](https://github.com/tanbopiao/wengu)（跨会话记忆） · [jiwei](https://github.com/tanbopiao/jiwei)（像素特效） · [constraint-runtime](https://github.com/tanbopiao/constraint-runtime)（约束治理） · [agent-eval-engine](https://github.com/tanbopiao/agent-eval-engine)（可验证评测） · [全部作品](https://github.com/tanbopiao)
<!-- ECOSYSTEM:END -->

## Agent 一键接入

```bash
python3 gouxuan.py 文件.docx            # 转换为 Markdown 打到 stdout
```

- 自装手册：[docs/agent-setup.md](docs/agent-setup.md)
- 技能卡：[SKILL.md](SKILL.md)
