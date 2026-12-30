# 固定脚本输入与运行契约（`scripts/render.py` · v2.0.0）

第二阶段采用随包唯一固定脚本 `scripts/render.py`（100% 离线，仅依赖端内沙箱预装的 Python 3.10+ 标准库、`Pillow` 与 `NumPy`，零外链、零额外依赖安装），负责将第一阶段 Seedream 5.5 生成的高清原片，确定性转化为具备 **早期 200 万像素低像素 CCD / 一次性塑料镜头光学质感（`~380px` + 机内 4:2:0 轻度 JPEG 色度采样）、5 档可区分 C-41 胶片底色、自然微做旧色彩、粗细有机颗粒与 100% 无乱码复古石英日期戳** 的真老卡片机直出成品。

## 1. 唯一固定命令

工作目录固定为当前工作区（`.`），所有路径必须为相对工作区的真实路径（禁止绝对路径、`..`、素材代号或 URL）：

```text
python3 '<包路径>/scripts/render.py' --out '<本项独立输出目录>' --config-json '{"image":"<本项Seedream成图相对路径>","preset":"<portrait|object|landscape|multi>","film_tone":"<kodak|amber|emerald|lilac|mono_pop>","date_stamp":"auto","index":<序号>}'
```

- Bash 外层用单引号包裹路径与 JSON；JSON 字符串统一使用双引号；若 JSON 内出现英文单引号 `'`，在 Bash 单引号层写作 `'\''`（默认传 `"date_stamp":"auto"` 可彻底避免转义问题）。
- 每张图必须使用独立的输出子目录（如 `out/item-01`、`out/item-02`），且不能位于技能包内部或工作区根目录本身。

## 2. `--config-json` 字段说明

| 字段 | 必填 | 类型 | 默认值 | 说明 |
| :--- | :--- | :--- | :--- | :--- |
| `image` | 是 | `string` | — | 第一阶段 Seedream 5.5 生成并投放到工作区的相对路径（PNG / JPG / WEBP） |
| `preset` | 否 | `string` | `"portrait"` | 题材光学档位：`"portrait"`、`"object"`、`"landscape"`、`"multi"` |
| `film_tone` | 否 | `string` | `"kodak"` | C-41 胶片底色档位（多图强区分）：`"kodak"`（自然平衡）、`"amber"`（暖红橙/明黄暗部）、`"emerald"`（富士青绿暗部）、`"lilac"`（暮紫粉暗部）、`"mono_pop"`（极简中性素白） |
| `polish` | 否 | `string` | `"normal"` | 早期 200 万像素低像素光学与微做旧综合浓度：`"light"` / `"normal"` / `"strong"` |
| `date_stamp` | 否 | `string` | `"auto"` | 千禧复古橙红 7 段 LED 石英日期戳：`"auto"` 输出经典跨年戳 `'27 01 01`；`"off"` 或 `""` 关闭；也可传入自定义短日期（限 1–16 位 ASCII 数字与 `' - . / :` 空格） |
| `index` | 否 | `int` | `1` | 原图顺序号（从 1 开始的正整数），用于批量结果核对与确定性颗粒种子 |
| `seed` | 否 | `int` | 自动确定性哈希 | 可选非负整数随机种子，省略时按预设、序号与文件名自动确定性计算 |

## 3. 早期 200 万像素低像素 CCD + 5 档 C-41 物理光学管线（零裁切、零变形）

1. **早期 200 万像素低像素光学网格 + 机内 4:2:0 轻度 JPEG 采样 + 塑料镜头微柔**：以约 `380–390px` 低像素传感器光学网格重采样，叠加微弱低分辨边缘结构与内存级 4:2:0 JPEG 轻度色度量化（`quality=73–74`），外缘叠加塑料镜头角部柔化与 YCbCr 色度微渗。
2. **单透镜角部径向微色散**：画面中心 0 像素偏移，外缘叠加约 `1.65–1.75px` 廉价卡片机红蓝微色散。
3. **柯达 FunSaver 800 自然微做旧 + 5 档 `film_tone` 胶片底色分化**：自适应黑位锚定 + 双向高光中性守卫（高光洁净不泛黄不冷蓝）+ 自然饱满 `sat_scale=0.92`（仅对极高彩度 `chroma > 0.38` 轻压霓虹）+ 仅作用于暗部与中灰的细腻胶片底色倾向（绝不把白高光染脏）。
4. **极亮光源定向柔辉与 35mm 防光晕红渗**：高光柔辉阈值抬至 `0.78` 以上，仅作用于蜡烛、仙女棒、月亮等真光源。
5. **30mm 塑料镜头与机顶闪光自然暗角**：自然收暗画幅四角（`0.28–0.29`）。
6. **融入底片的橙红石英日期戳 + 700px 粗细有机颗粒与克制微尘**：先绘制带亮底对比度自适应保护的 7 段 LED 橙红日期戳，最后统一覆盖粗细双层有机颗粒。

## 4. `stdout` 单 JSON 状态与错误码

- **`status: "success"`（退出码 `0`）**：
  - `artifact.relative_path`：最终高清 PNG 路径（`<out>/photo.png`），**唯一允许正式发布的文件**；
  - `qa.compare_relative_path`：前后全局对比 + 1:1 早期 200 万像素低像素细节 + 1:1 右下角日期戳与颗粒质检图（`<out>/work/qa_compare.jpg`），**仅供私下质检，严禁发布**；
  - `checks`：包含 `external_network_urls: 0`、`film_tone`、`balanced_kodak_800_applied: true`、`plastic_lens_optics_applied: true`、`silver_grain_applied: true`、`date_stamp_text`。
- **`status: "failed"`（退出码 `1`）**：
  - 返回 `error.code`、`error.message` 与 `error.remedy`；仅按明确原因修正路径或 JSON 参数并更换全新输出目录重跑最多 1 次，不得重跑 Seedream 生图。
