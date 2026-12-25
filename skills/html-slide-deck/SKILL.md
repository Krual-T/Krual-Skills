---
name: html-slide-deck
description: 生成统一的 1280×720 自包含 HTML 演示稿，适用于一三五同步会、周五技术分享会和需要演讲备注的网页幻灯片。
---

# HTML Slide Deck

在会前准备会话、同步会或技术分享需要网页演示稿时使用本 Skill。先把材料压缩成能讲清一个变化或论点的页结构，再调用 `scripts/build_deck.py` 生成单文件 HTML；复杂 SVG 图表可以直接放在页定义的 `html` 字段中。

视觉底座固定为 `1280×720` 画布、浅灰蓝背景、白色卡片和蓝/绿/琥珀/红色状态色。运行期通过缩放适配窗口，底部胶囊栏提供上一页、页码、目录和演讲备注抽屉；`ArrowLeft`、`ArrowRight`、`Space`、`Home`、`End`、`n` 和 `?` 分别控制翻页、备注与目录。

## 两种模式

| mode | 适合内容 | 常用页型 |
| --- | --- | --- |
| `sync` | 变更同步、决策核对、待拍板事项 | 变更总览、双栏/三栏模块卡、前后对比、风险横幅 |
| `sharing` | 技术分享、方法讲解、实验复盘 | Thesis 封面、`.stat` 统计块、`.chart-box` 图表、`.tl` 时间轴 |

每页只承载一个主判断。封面交代主题与听众需要记住的结论；正文用 2–4 个卡片或一个图表推进论证；备注写讲解时要补充的证据、限定条件和转场。页数由材料决定，避免把会议记录逐条搬成幻灯片。

## 构建

```bash
python3 skills/html-slide-deck/scripts/build_deck.py \
  --input tmp/deck-spec.json --output tmp/deck.html
```

输入结构：

```json
{
  "title": "AI4SS 变更同步",
  "mode": "sync",
  "meta": {"date": "2026-12-25"},
  "slides": [
    {"cover": true, "title": "这次同步要记住什么", "subtitle": "一句话主线", "notes": "开场先说结论。"},
    {"title": "变化与证据", "subtitle": "一段限定条件", "blocks": [{"title": "变化", "content": "...", "tags": ["已验证"]}]}
  ]
}
```

`blocks` 支持普通卡片、`stat`、`chart`、`timeline`；需要完全自定义布局时使用页级 `html`。构建产物内联 `deck-base.css` 和 `deck-runtime.js`，不依赖外部脚本、样式或 CDN。
