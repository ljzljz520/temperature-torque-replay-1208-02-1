# 回放台：量测摘录交付与签收

回放台子系统，支持客户挑选通道与量程、预览十点短段读数、签收摘录，并在以后
随时重开当时收到的冻结版本。纯 Python 标准库实现，无第三方依赖。

## 领域规则与落点

- **预览 → 签收 → 重开**：`ExcerptService.preview/sign` 构建摘录，签收时冻结
  快照并写入 SHA-256 摘要；`ExcerptService.reopen` 只凭冻结快照渲染，并重算
  摘要防篡改（`replay_console/excerpts.py`）。
- **刻度更新切在数值与单位之间**：`Scale` 把数值侧（`gain`/`offset`/原始采样）
  与单位侧（`unit`）分开版本化。`update_unit` 只改单位标签、`update_numeric`
  只改增益偏移，互不影响，且永不回改已发布的刻度版本
  （`replay_console/scales.py`）。
- **同名通道更名后已签件保留原单位**：摘录冻结原始十点 + 刻度版本号 + 签收时
  的单位/系数/上下限；重开走冻结刻度，不查实时注册表。
- **量程未到齐不得进入交付件**：`RangeRegistry` 按通道登记预期声明数，
  `require_complete` 在构建摘录与封装交付包两处闸门强制校验；交付封装
  （`DeliveryService.seal`）失败时不落任何文件（`replay_console/delivery.py`）。
- **上下限、单位、首末点保持签收版本**：均为摘录冻结字段，20 份原始签收单
  逐项核对覆盖（`tests/test_fidelity.py`、`scripts/verify_sheets.py`）。
- **四核两秒翻开 3 × 1000 件**：`reopening.reopen_all` 使用上限 4 线程的工作
  池并行重开，每件校验摘要并渲染十点；基准见 `scripts/benchmark_reopen.py`。

## 目录

```
replay_console/          核心库
  scales.py              数值/单位分离的版本化刻度
  ranges.py              量程声明与完整性闸门
  excerpts.py            十点摘录、预览、签收、冻结重开
  repository.py          原子写入的磁盘仓储（签件不可变）
  delivery.py            交付包封装与离线重开
  reopening.py           四核并行重开
scripts/
  build_fixtures.py      生成 20 份签收单与 3000 件性能数据
  verify_sheets.py       20 份原始签收单逐项核对
  benchmark_reopen.py    四核两秒性能基准
  demo.py                端到端流程演示
tests/                   unittest 测试（15 个）
```

## 运行

```bash
python3 -m unittest discover -s tests -v   # 全量测试
python3 scripts/build_fixtures.py          # 生成固定数据
python3 scripts/verify_sheets.py           # 20 份签收单核对
python3 scripts/benchmark_reopen.py        # 性能基准（预算 2s）
python3 scripts/demo.py                    # 端到端演示
```
