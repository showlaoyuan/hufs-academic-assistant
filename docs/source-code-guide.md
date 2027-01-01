# 核心源码导览

本仓库保留答辩时期的核心实现，不重新训练模型、不重新运行正式实验，也不为公开而增加新功能。

## 前端

- `hufs_thesis_web/public/recording/index.html`：正式首页入口
- `hufs_thesis_web/public/recording/app.js`：三语提问、提交与结果状态
- `hufs_thesis_web/public/recording/style.css`：正式首页样式
- `hufs_thesis_web/public/recording/answer-preview/result.js`：回答、编号证据、原文展开与拒答展示
- `hufs_thesis_web/public/research-api.js`：后端响应到前端证据结构的映射
- `hufs_thesis_web/public/app.js`、`components.js`、`locales.js`：完整工作区界面与三语文本

## 后端与证据控制

- `integration/serve.py`：本地 HTTP 服务、适用范围判断、证据状态与拒答分支
- `integration/frozen_adapter.py`：冻结语料与模型资产校验、生成调用、引用绑定和未绑定引用计数
- `integration/test_web_evidence.py`：证据展示、范围隔离与拒答离线回归测试
- `integration/verify_runtime.py`：本地运行资产与三语 E5 检索自检
- `tests/test_public_evidence_logic.py`：不依赖私有语料的公开合成测试

## E5 检索与生成

- `hufs_single_university/app/engine.py`：multilingual-E5 Top-5 检索、语言识别、Qwen 生成、引用绑定与行为分类
- `hufs_single_university/scripts/run_e5_dev.py`：E5 模型快照与开发检索
- `hufs_single_university/scripts/run_e2_dev.py`：正式 System Prompt、生成模型、温度与 JSON 输出约束
- `hufs_single_university/scripts/run_e3_dev.py`：E3 开发运行
- `hufs_single_university/scripts/run_e1_test.py`：E1 正式检索测试
- `hufs_single_university/scripts/run_e2_e3_test.py`：E2/E3 正式生成测试
- `hufs_single_university/scripts/audit_e2_e3_test.py`：正式结果审计
- `scripts/undergraduate_formal_common.py`：冻结文件、哈希、编码与实验公共逻辑

## Prompt 设计

正式 System Prompt 位于 `hufs_single_university/scripts/run_e2_dev.py` 的 `SYSTEM` 常量。核心约束包括：

1. 用提问语言回答。
2. 只使用提供的学校官方材料。
3. 保留适用人群、条件、例外、日期、数字与否定关系。
4. 缺少关键适用条件时先追问。
5. 材料不能支持结论时说明证据边界。
6. 每个可核验结论都要引用材料。
7. 韩文证据摘录必须逐字复制。
8. 引用必须包含系统提供的文件名与位置，不得编造。
9. 输出固定 JSON：`answer` 与 `citations`。

## 证据引用与绑定

生成模型返回的引用不会直接展示。后端会逐条检查：

- `source_id` 是否属于本轮 Top-5 检索结果
- 文件名与位置是否与冻结语料一致
- `quote_ko` 是否确实出现在对应韩文证据块中
- 是否重复引用同一证据摘录

未通过检查的引用会被剔除并计入 `unbound_citations`。界面中的文件名、页码和位置来自冻结语料，而不是生成模型自由填写。

## 拒答机制

以下情况进入 `insufficient_evidence`：

- 回答没有可绑定的官方证据
- 引用属于错误适用范围，例如研究生与本科生规则混用
- 模型明确说明现有材料不足
- 生成结果被截断且无法形成完整、可核验回答

拒答时界面仍可单独展示检索候选，但明确区分“实际引用证据”和“候选证据”，避免把候选材料误读成回答依据。

## 启动与依赖

完整本地运行需要作者保留的冻结语料、E5 权重、向量索引和 DashScope API Key。这些资产不随公开仓库发布，原因见 `NOTICE` 与 `docs/third_party_data_notice.md`。

在具备完整本地资产的 Apple Silicon Mac 上：

```sh
cp .env.web.example .env
# 在 .env 中填写自己的 DASHSCOPE_API_KEY
./start.sh --check
./start.sh
```

打开 `http://127.0.0.1:18868/`。

依赖锁定在 `integration/requirements-macos.lock`。公开仓库保留源码、配置、测试和研究记录，但不包含模型权重、学校原始资料全集、Gold 私有数据、向量缓存或 API Key，因此不能仅凭公开仓库完整复现正式实验。


## Demo Mode 入口

- `demo/engine.py`：模拟语料、E5/测试编码器、澄清/拒答、无 Key 检索与可选生成
- `demo/server.py`：复用原前端的隔离演示服务与模拟数据横幅
- `demo/data/`：30 条模拟证据与 60 条三语评测
- `build_demo_index.py` / `evaluate_demo.py`：构建索引与无付费 API 评测
- `reproduce_formal_metrics.py`：从脱敏逐题记录复算正式指标
