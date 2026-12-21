---
layout: post
title: "从“只会发嗯”到纯代码开口说话：复现 Qwen-SVG Audio 的工程与研究复盘"
date: 2026-12-21 11:30:00
description: 如果只给大语言模型一段文字，不挂任何神经声码器，让它自己写出一段浏览器能直接播出来的代码——我们踩了哪些坑、排除了哪些假设，以及如何把双盲听写正确率从 0% 拉到 84.4%。
tags: LLM Code2Audio Qwen-SVG GRPO Post-Training
categories: Research
toc:
  sidebar: left
mermaid:
  enabled: true
---

<style>
  .c2a-demo {
    margin: 1.2rem 0 1.6rem;
    border: 1px solid var(--global-divider-color, #e5e8ef);
    border-radius: 10px;
    overflow: hidden;
    background: var(--global-card-bg-color, #fafbfc);
  }
  .c2a-demo-bar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.75rem;
    flex-wrap: wrap;
    padding: 0.6rem 0.9rem;
    font-size: 0.88rem;
    background: var(--global-bg-color, #f5f7fa);
    border-bottom: 1px solid var(--global-divider-color, #e5e8ef);
  }
  .c2a-demo-bar strong {
    font-weight: 700;
  }
  .c2a-demo-bar a {
    font-size: 0.84rem;
    white-space: nowrap;
  }
  .c2a-demo iframe {
    display: block;
    width: 100%;
    height: 460px;
    border: 0;
    background: #fff;
  }
  .c2a-demo.short iframe {
    height: 360px;
  }
  .c2a-tldr {
    padding: 1rem 1.2rem;
    margin: 1.2rem 0 1.8rem;
    border-radius: 10px;
    background: var(--global-code-bg-color, #f5f7fa);
    border: 1px solid var(--global-divider-color, #e5e8ef);
    font-size: 0.95rem;
  }
  .c2a-tldr p:last-child, .c2a-tldr ul:last-child {
    margin-bottom: 0;
  }
</style>

如果只给大语言模型一段文字，不挂任何神经声码器，让它自己写出一段“浏览器能直接播出来的代码”——我们踩了哪些坑、排除了哪些错误假设，以及为什么最终把双盲听写正确率从 **0%** 拉到了 **84.4%**。

<div class="c2a-tldr">
  <p><strong>TL;DR</strong></p>
  <ul>
    <li><strong>核心发现</strong>：直接让 <code>Qwen3.5-9B</code> 复现 Qwen-SVG 的 XML 频谱系数（或 16 层 RVQ 离散码），在扩数据、加语法锁后<strong>独立生成正确率仍是 0%</strong>。</li>
    <li><strong>真正管用的两件事</strong>：① <strong>换表示</strong>——与其让 LLM 填底层频谱表格，不如给它一个短小、有物理含义的纯 JS 声码器（85 行 <code>HNMDEC</code> / 144 行 <code>WORLD-JS</code>），并把 token 密度压到 <code>~580 tok/s</code>；② <strong>改训练</strong>——像 Code RL 一样把 JS 解释器放进 RL 闭环（在线 GRPO），而不是做纯离线 DPO。</li>
  </ul>
</div>

## 1. 背景：Qwen-SVG 与 CodeAudio

### 1.1 Qwen-SVG 公开了什么，没公开什么

通常的多模态生成是“像素模型画图、TTS 模型吐波形”。2026 年 12 月，Qwen 团队发布了一份 23 页的技术报告 **Qwen-SVG**，展示了另一种统一思路：**把图像、动画、排版和声音，全部编进同一套文本代码里。**只要浏览器打开一个文件，就能完成渲染、运动和发声。

报告将能力拆成四块积木，覆盖 9 类任务（文字书法、文生图、图重建、文生动画、静图动画、视频重建、文生声音、文生有声动画、配图有声动画）：

- **CodeImage（静态图）**：用语义分组 `<g>`、渐变和精简路径（`H/V/Q`，坐标尽量取整数）绘制矢量图形。
- **CodeVideo（动画）**：不依赖复杂的 2D 骨骼绑点，而是用“刚体平移/旋转 + 离散切帧（`steps(1,end)`）”直接切换姿态图层，避免关节穿模。
- **CodeLanguage（文字与书法）**：常规文字用 `<text>`，书法用字形轮廓路径。
- **CodeAudio（声音）**：把波形转成稀疏余弦系数的 XML，再由固定 JavaScript 解码器在本地逆变换回声音。

> **说明**：截至复现时，Qwen-SVG 未公开模型权重、API、参数规模、训练数据规模、分词细节等，我们的方案仅代表个人的尝试。

### 1.2 对 LLM 来说，CodeAudio 长什么样

报告 §3.3 的音频表示（称为 `C-DCT`）用直白的话概括只有三步：① 把 16 kHz 的声音切成 **64 ms 的小窗**（每次往后挪 32 ms，重叠一半）；② 对每个小窗做余弦变换（MDCT），只保留最响的几十个频率数字和少量背景频带能量；③ 写成 XML 标签，交给固定的 JS 代码逆变换回波形：

```xml
<!-- Qwen-SVG 报告里的音频格式示例：模型需要自回归预测这些频格与带符号系数 -->
<audio sampleRate="16000">
  <cosine at="0" gainOffsetDb="-3" bins="0:1 1:2 5:-4 12:7 ..." />
  <cosine at="1" gainOffsetDb="-1" bins="2:3 6:-5 18:2 ..." />
  <band ... />
</audio>
```

从 LLM 的视角看，这相当于**让它直接自回归手写 JPEG 的量化 DCT 系数**：没有显式的“这是什么音节、读多长、哪里停顿”的概念，一个正负号写反就会毁掉可懂度。

### 1.3 我们的评测口径

所有实验统一在 `Qwen3.5-9B` 上进行，推理时**只输入纯文本（零参考音频、零外部时钟）**。验收不看训练 loss，只看三项硬证据：

1. **双盲双路 ASR**：将合成出的波形交给物理隔离的两个识别器（`Whisper large-v3` 和 `Qwen3-ASR-0.6B`），**两者都一字不差听对**才算整句通过；语法崩坏或未成音固定计为 `CER = 100%`，不剔除分母。
2. **浏览器离线实播**：在无头 Chromium 中用纯 JS 解码播放，确认零外网请求、零采样偏差。
3. **人工盲听**：遮蔽来源听自然度——机器指标过关绝不等于人耳好听。

## 2. 照抄官方 XML 为什么失败

### 2.1 现象：要么写崩，要么只会输出“嗯”

第一阶段我们严格按照报告格式训练 `Qwen3.5-9B` 直出 XML。结果非常一致：无约束生成经常在括号或帧头就出错；而当我们加了严格的语法约束（强制每一帧都必须是合法频格与系数）后，**模型出现了严重的模式坍缩**。

在一组 4 句话 × 2 种标点的诊断中，8 份语法完全合法的 XML 解码出了**一模一样的波形**：21 帧每一帧都从 `0:1 1:2 2:3` 开始重复，两个 ASR 听完一致转写成一个字——**“嗯”**。

<div class="c2a-demo">
  <div class="c2a-demo-bar">
    <strong>试听 1 · 早期 CodeAudio XML 盲听对照（真人原声 vs C-DCT XML 回放）</strong>
    <a href="{{ '/assets/html/code2audio/voice-p2-blind-01.html' | relative_url }}" target="_blank" rel="noopener">新窗口打开 →</a>
  </div>
  <iframe src="{{ '/assets/html/code2audio/voice-p2-blind-01.html' | relative_url }}" loading="lazy" title="早期 CodeAudio XML 盲听对照"></iframe>
</div>

### 2.2 常规假设逐一排除

面对 0% 的成绩，我们先怀疑的是“数据太少”或“格式太长”，逐个排除了四个常规假设：

| 排查假设 | 做法 | 双盲 ASR 结果 | 结论 |
| --- | --- | --- | --- |
| 是不是 token 太长、词表太碎？ | 无损 XML 分词，压缩 2.7× 并新增 841 词元联训 | `0 / 8` | **排除**：仍无法对齐内容 |
| 是不是训练数据太少？ | 扩至 **9,324 句真人录音（7.33 h，107 人）** | `0 / 12` 完整 | **排除**：系数上全陷入死循环 |
| 是不是帧内计数容易数错？ | 引入计数词表 + 两遍 SFT | `0 / 48` 还原 | **排除**：格式锁解决不了发音 |
| 换成语音圈常用的离散码（RVQ）呢？ | 9,478 句真人训练 16 层 RVQ 声学码 | `0 / 64`（63 段可播） | **排除**：仍读不对新句子 |

最关键的机制证据来自一次**“单层替换”实验**：取两段等长真人录音 A 和 B，固定 A 的第 1 层主码，只要把后面的残差码换成 B，22 个方向里有 **21 句听起来变成了 B**；哪怕只换**第 2 层**，原本完全正确的 14 句全部失去双正确。这说明底层离散码本之间存在极强的耦合，9B 很难在不联合对齐的情况下猜准。

### 2.3 归因：先证明模型“不是哑巴”

连续碰壁后，我们需要回答一个最根本的问题：**到底是 9B 学不会文字到语音的映射，还是底层离散/频谱表示太难学？**

我们做了一次妥协对照实验：让 9B 从纯文字直接预测 **512 维连续隐状态向量**，再交给一个冻结的神经解码器合成语音、最后转回 XML。

- 在 7,660 句数据上，32 句全新台词首次破零：弱对齐组 **5/32（15.6%）**、动态损失组 **4/32** 在原生与回放两阶段均双 ASR 全对。
- 把数据扩到 **24,886 句（23.5 h）**后，历史同题动态组从 3/96 升至 **18/96**，新的隔离 96 句达到 **9/13/12/13**。

结论很清楚：**9B 学得会发音，真正卡住上限的是“让它直接吐底层离散/频谱数字”的表示方式。**同时，连续向量方案推理时仍需挂一个外部神经解码器，已经偏离了“纯代码直出”的初衷，因此我们在此停止扩训该路线，转去重新设计代码表示本身。

## 3. 范式切换：给 LLM 一支纯 JS 乐器

### 3.1 85 行纯 JS 声码器（HNMDEC）

做图像生成时，我们不会让 LLM 直接输出 RGB 像素，而是给它 `<circle>`、`<path>` 这样有几何语义的图元，由浏览器负责光栅化。音频也是同理：**只要把“原始频谱表格”换成“有物理含义、简短可控的声学乐谱”，浏览器里的几行 JS 就能当声码器。**

我们实现了 **`HNMDEC`**（谐波 + 噪声合成器）：模型接收文本和拼音，先在 `<think>` 里规划韵律，再输出每 20 ms 一帧的简洁参数；前端仅靠 **85 行纯 JavaScript（`synthesizeHnmDec`）**，在浏览器本地 `<3 ms` 实时合成出波形——零神经声码器、零外部时钟。同时我们用 Triton 算子（`flash-linear-attention`）和 FlashAttention-2 搭了隔离加速栈，采样吞吐提升了 **21.56×**。

<div class="c2a-demo">
  <div class="c2a-demo-bar">
    <strong>试听 2 · HNMDEC 表示上限对比（真人原声 vs 85 行纯 JS 直接重建）</strong>
    <a href="{{ '/assets/html/code2audio/ceiling_compare.html' | relative_url }}" target="_blank" rel="noopener">新窗口打开 →</a>
  </div>
  <iframe src="{{ '/assets/html/code2audio/ceiling_compare.html' | relative_url }}" loading="lazy" title="HNMDEC 表示上限对比"></iframe>
</div>

```mermaid
flowchart LR
    A["文本 + 拼音 (零参考音频)"] --> B["Qwen3.5-9B 生成 think + 纯文本声码"]
    B --> C["纯 JS 实时解码 (85 / 144 行)"]
    C --> D["双盲 ASR + 声学奖励"]
    D -.->|"Execution-in-the-Loop 在线 GRPO"| B
```

### 3.2 离线 DPO vs 在线 GRPO：执行器必须在闭环里

拿到新的可懂表示后，我们对比了三种后训练方式（固定测试集 `N=32` 句，未成音计 `CER=100%`）：

- **离线自博弈 DPO**：没有在线 JS 解释器惩罚兜底，模型在推大偏好 margin 时直接压碎了帧计数和换行结构，**成音率暴跌到 5/32**（有趣的是成音的 5 句里 4 句全对）。
- **谐波梳平滑 + 停顿标记 SFT（24.8k 句）**：双盲全对 **23/32（71.9%）**，中频共振峰饱满度从 `3.06` 升至 `3.70`（真人上限 `3.76`）。
- **在线 GRPO（纯 JS + 双盲 ASR + 韵律奖励）**：解释器一旦报错立即重罚，双盲全对率一举冲到 **27/32（84.4%）**，`Whisper CER` 降至 **4.51%**。

| 方法 | 双盲 ASR 整句全对率 | 备注 |
| --- | --- | --- |
| XML 直出 / 分词 / 计数 / 16 层 RVQ | `0%` | 语法锁后复读坍缩或码本失配 |
| 连续 512d 隐状态（需外部神经解码器） | `13.5% – 15.6%` | 证明模型学得会发音，但非纯代码直出 |
| `HNMDEC` + 离线 DPO | `12.5%`（成音仅 `5/32`） | 缺少解释器兜底，换行计数结构被压碎 |
| `HNMDEC` + 平滑 24.8k SFT | `71.9%`（`23/32`） | 音色更饱满（中频 `3.70` vs 真人 `3.76`） |
| `HNMDEC` + 在线 GRPO | **`84.4%`（`27/32`）** | `Whisper CER = 4.51%` |

<div class="c2a-demo">
  <div class="c2a-demo-bar">
    <strong>试听 3 · Wave-4 三轨盲听（浏览器实时纯 JS 合成：DPO vs GRPO vs 平滑 SFT）</strong>
    <a href="{{ '/assets/html/code2audio/audition_wave4.html' | relative_url }}" target="_blank" rel="noopener">新窗口打开 →</a>
  </div>
  <iframe src="{{ '/assets/html/code2audio/audition_wave4.html' | relative_url }}" loading="lazy" title="Wave-4 三轨盲听"></iframe>
</div>

## 4. 新问题：字对了，但听起来像机器人

如果只看 **84.4%** 这个数字，问题似乎已经解决了。但人工盲听立刻揭示了“高指标”背后的听感差距：

> “平滑 SFT 明显更好听，但还是比较机械，语调感觉是固定的 pattern。”  
> — 人工盲听 Wave-4 三轨后的定性反馈

### 4.1 三个“固定模板”破绽

把模型输出与真人录音做声学统计对照，很容易定位出“机器人感”的三个物理根因：

| 现象 | 物理表现（模型 vs 真人上限） | 原因与修复方向 |
| --- | --- | --- |
| **等长节拍器** | 字长变异系数 `0.17–0.23` vs 真人 **`0.43`** | 旧版 `<think>` 过早定死总帧数，模型把字均分成 `10,10,10,10`；改为先规划意群/重音，把总帧数挪到末尾。 |
| **等音量无轻重** | 句内音量标准差 `3.32 dB` vs 真人 **`5.64 dB`** | 缺少显式重音与能量层级规划。 |
| **单调直线下倾** | 上包络非线性残差 `27.7 Hz` vs 真人 **`49.9 Hz`** | 整句套用一条下滑曲线，缺乏句中音高重置；加入反节拍器与意群重置奖励后，仅 16 步即拉回 **`55.7 Hz`**。 |

### 4.2 代理指标被钻空子的两次教训

这期间我们还遇到过两次代理指标被钻空子的情况：

- 在早期**“同文陈述 vs 追问”**诊断中，我们发现 24 对追问的平均音高**全部更高**；去掉均值只看音高轮廓时，留一判别只分对 **6/24**——模型完全可以靠“整体尖着嗓子喊”作弊。
- 在在线 GRPO 中，单字粗粒度奖励 `max(F0) - min(F0)` 确实拉高了韵律分数，但也把本来平稳的一声强行掰成了 **`+32 Hz` 上窜怪调**。这也是后续我们引入冻结 `Qwen3-TTS` 神经 Critic 给纯 JS 波形打逆向 KL 分的动机：用生成式语音分布代替易被作弊的手写 F0 规则。

<div class="c2a-demo">
  <div class="c2a-demo-bar">
    <strong>试听 4 · 表现力与大笑上限试听（纯 JS 声码器实时合成）</strong>
    <a href="{{ '/assets/html/code2audio/expressive_ceiling_gallery.html' | relative_url }}" target="_blank" rel="noopener">新窗口打开 →</a>
  </div>
  <iframe src="{{ '/assets/html/code2audio/expressive_ceiling_gallery.html' | relative_url }}" loading="lazy" title="表现力与大笑上限试听"></iframe>
</div>

## 5. 升级 WORLD-JS：Token 密度的陷阱

85 行 `HNMDEC` 的音色上限偏单薄。为了支持更自然的人声乃至大笑、多说话人情绪，我们升级到了 **144 行纯 JS 因果最小相位声码器 `WORLD-JS`**（`synthesizeWorldJs`）。

但第一次拿 `WORLD-JS` 训练时，指标再次骤跌：**盲双路 ASR `0/64`，用户评价“确实很烂”；**同时尝试把语音和预制 4 角色动画模板硬混进一次 SFT，语音部分 `0/48` 全部截断。

排查账本后发现原因非常朴素，和音频算法本身无关，而是典型的 **LLM 上下文效率与训练量不匹配**：

| 配置 | Token 密度 | 训练规模与步数 | 实测结果 |
| --- | --- | --- | --- |
| `HNMDEC`（Wave-4/5） | `~450 tok/s` | 24,880 句 × 2 ep = **3,110 步** | loss 收敛至 `0.40`，双盲 **`27/32`** |
| `WORLD-JS` 默认 `hop=320` | **`1,168 tok/s`** | 2,048 句 × 3 ep = **384 步** | loss 卡在 `2.257`，双盲 **`0/64`** |
| `WORLD-JS` 压缩 `hop="640"` | **`582.9 tok/s`** | 零 JS 改动，仅步长翻倍（教师验证） | 72 句全对 **`48/72`**，macro CER **`3.64%`** |

> **零 JS 改动破局**：仅把帧步长放大一倍（`hop=320 → hop="640"`），每秒 token 数砍半到 `582.9 tok/s`，高低频误差仅 `0.27 dB`。盲听评价从“确实很烂”变成“**压缩试听听着还可以**”。

<div class="c2a-demo short">
  <div class="c2a-demo-bar">
    <strong>试听 5A · 反面教材：WORLD-JS <code>hop=320</code> 仅 384 步欠拟合（0/64，157 KB 纯 JS 实时合成）</strong>
    <a href="{{ '/assets/html/code2audio/worldjs-audio-sft-p01.html' | relative_url }}" target="_blank" rel="noopener">新窗口打开 →</a>
  </div>
  <iframe src="{{ '/assets/html/code2audio/worldjs-audio-sft-p01.html' | relative_url }}" loading="lazy" title="WORLD-JS hop=320 欠拟合"></iframe>
</div>

<div class="c2a-demo short">
  <div class="c2a-demo-bar">
    <strong>试听 5B · 压缩版：WORLD-JS <code>hop="640"</code> vs <code>hop=320</code>（82 KB 纯 JS 实时合成，CER 3.64%）</strong>
    <a href="{{ '/assets/html/code2audio/worldjs-h640-ab.html' | relative_url }}" target="_blank" rel="noopener">新窗口打开 →</a>
  </div>
  <iframe src="{{ '/assets/html/code2audio/worldjs-h640-ab.html' | relative_url }}" loading="lazy" title="WORLD-JS hop=640 压缩对比"></iframe>
</div>

## 6. 总结

1. **表示压缩决定上限**：底层频谱数字与强耦合 RVQ 难以收敛；换成简洁的纯 JS 声码器并压半 token 密度（`~580 tok/s`），模型才真正学会发声。
2. **执行器必须在 RL 闭环里**：纯离线 DPO 会压碎格式；Execution-in-the-Loop 在线 GRPO 能稳住结构并把双盲全对率推至 `84.4%`。
3. **ASR 只保底线，听感靠盲听**：下一步将分别打磨 `WORLD-JS hop="640"` 语音教师与自由矢量 `Qwen-SVG` 教师，再通过 `MultiTeacherOPD` 合流到同一个 9B。
