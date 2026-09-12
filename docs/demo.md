# ExamPilot 三分钟演示与失败注入

## 演示前准备

使用 Python 3.11 安装 `requirements.txt`，配置 `.env`。若演示 OCR，运行 `/ocr` 确认 Tesseract 与 `chi_sim` 可用。

## 正常链路

1. 执行 `./start.ps1`，在侧边栏填写科目、包含文本页和扫描页的资料目录、复习开始日与考试日。
2. 执行 `/coverage`，展示物理页、有文本页、失败页、稀疏页、OCR 恢复页、chunks、题量和索引状态。
3. 提问课件内问题，展开“引用来源”，确认回答出现 `[文件名.pdf, p.N]`。
4. 提问材料外问题；关闭自动联网时应返回“资料未提及”。再用 `/search 问题` 展示网页来源边界。
5. 执行 `/quiz`，故意答错一题，展示错误归因、掌握度和下次复习日；执行 `/plan` 查看薄弱点和到期错题进入计划。
6. 执行 `/export` 与 `/mindmap`，确认导出包含同一份薄弱知识点状态。

## 失败处理演示

- 错误资料路径：`/setup` 保存设置但明确提示路径不存在，不尝试索引。
- OCR 不可用：关闭或移除 Tesseract 后 `/ocr` 给出配置说明，摄取 manifest 标注稀疏/空页，不伪报覆盖成功。
- FAISS 失败：摄取保留 chunks，manifest 中 `index_ok=false` 并记录异常；修复依赖后 `/reindex`。
- 联网失败：返回可见的“网络搜索失败”结果，不写入缓存与本地知识库。
- 资料外问题：无足够本地证据且无网页时确定性拒答，不调用模型补猜。

## 指标采集

```powershell
$env:PYTHONPATH = (Join-Path (Get-Location) 'src')
python -m pytest -q
python eval/scripts/eval_rag.py
```

评测结果写入 `eval/results/latest.json`，含逐题命中排名、top sources、拒答判断和汇总指标。每次调整分块、embedding、融合或重排策略后保留一份带日期的结果文件用于对比。
