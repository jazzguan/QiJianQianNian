# 「器见千年」3 分钟结题视频 · 制作方案（Remotion 版）

> 配套：video/analysis/卡点分析.md（BPM/重拍/曲式）、video/sample/opening_clean_0.9x.mp4（无音效开场样片）
> 本文档回答：Remotion 是什么、值不值得换、三幕怎么排、Demo 怎么录、项目改哪里、仓库怎么整理。

## 〇、结论速览

1. **音效已全部去掉**，开场重出了纯 BGM 版（opening_clean_0.9x.mp4）。后续只用《若如初见》一条音乐，不再加合成音效。
2. **建议改用 Remotion**——你们前端就是 React + react-three-fiber + three，Remotion 能直接复用这套代码渲染视频里的 3D 瓷器，比现在的 PIL 逐帧方案更精美、更好迭代。
3. **混合架构**：痛点幕 + 技术幕用 Remotion 动效 + 真实 GLB；Demo 幕录你们真实前端，再合成进 Remotion。
4. **素材全现成**：7 件高精度 GLB（仓库/）+ 20 件馆藏 GLB + 59 个已保存任务 + DGX PBR 梅瓶，不现场重建。
5. **项目只做 targeted 改动**：装依赖、加一个演示种子脚本、镜头前的 UI 微调。不大改、不追求完美。
6. **仓库其实已经合并得差不多了**：当前分支 feature/porcelain-agent3d 是最全的，主要问题是 55 个文件未提交 + 几个旧分支 + 散落的 仓库/、.shots/。整理以「归档+提交检查点」为主，不删你们的东西。

## 一、Remotion 是什么，为什么适合本项目

**Remotion = 用 React 写视频。** 把视频写成 React 组件，用 `useCurrentFrame()` 按帧驱动动画，最后用无头 Chrome 逐帧截图 + ffmpeg 编码成 mp4。它和「视频生成模型抽卡」完全不同——文字、图形、3D 都是代码精确绘制，可逐帧改、可时间轴拖拽预览。

为什么对你们是「主场」：

| 维度 | 说明 |
| --- | --- |
| 技术栈同源 | 你们前端是 React 18 + @react-three/fiber 8 + three 0.169。Remotion 的 `@remotion/three` 就是包 react-three-fiber，**PorcelainViewer、GLB 加载、照片贴图材质这些组件能几乎原样搬进视频** |
| 3D 瓷器真实 | 视频里旋转的梅瓶，用的是驱动你们产品的同一套渲染代码 + 同一批 GLB，不是另做的假动画 |
| 卡点精确 | `useCurrentFrame()` + `Sequence` 按帧定位，重拍对齐是声明式的，Studio 里能拖时间轴实时预览（PIL 方案改一版要重渲染才知道效果） |
| 合成能力 | `@remotion/transitions` 转场、`OffthreadVideo` 嵌入 Demo 录屏、`<Audio>` 挂音乐做音量包络 |
| 可复现 | 代码即工程，改字幕/改节奏/换模型都是改组件，适合反复打磨到「精美」 |

**代价**：要装 remotion + @remotion/cli + @remotion/three，首次下载无头 Chrome（约 170MB）；5300 帧经 Chrome 渲染比 PIL 慢（约 10–20 分钟一版），但可并行、可只渲改动段。

**与当前 PIL 方案对比**：PIL 版开场已验证风格可行（墨黑×鎏金×青瓷、宋体大字、真实照片主角），但 3D 旋转、转场、Demo 合成在 PIL 里都很笨重。**结论：风格沿用，引擎换 Remotion。** 开场那套视觉规格（配色/字体/粒子/暗角）直接平移成 Remotion 组件。

## 二、三幕结构 × 音乐卡点（0.9×，全长 176s ≈ 2:56）

音乐实测：123 BPM、F# 小调；0.9× 后 110.7 BPM。曲式落位（详见卡点分析）：

| 幕 | 0.9× 时间 | 音乐 | 内容 | 制作方式 |
| --- | --- | --- | --- | --- |
| Ⅰ 背景与痛点 | 0–17.8s | quiet intro | 钩子「你从未真正见过它」→ 玻璃之隔 → 照片不会转身 → 千年被压扁 | Remotion 动效 + 照片 |
| 品牌亮相 | **17.8s** | 第一 drop | 「器见千年」砸出 + slogan（钉子①，正对落拍） | Remotion + 高精度 GLB 线框→实体 |
| Ⅱ 方案与核心技术 | 17.8–53.3s | A 段饱满 | 整体架构 → Agent 七步流水线 → 三级演进（测量/生成/多视角） | Remotion 机制动画 + GLB |
| 设问留白 | 53.3–66.7s | 安静桥段 | 「AI 生成的，谁来验收？」（情绪沉淀） | Remotion 大字留白 |
| 技术高潮 | 66.7–88.9s | 打击乐进入 | 渲染质检 critic + 自动返工 + 拓扑保护减面 + 指纹/质量双指标（钉子②） | Remotion 数据动效 |
| Ⅲ 成果 Demo | 88.9–173.3s | B 段第二高潮 | 真实前端：文物库→三维查看→时间轴演化→形态对比→AI 讲解→学习闭环→全家福 | **前端录屏** + Remotion 包装 |
| 尾声 | 173.3–176s | 淡出 | slogan 复现 + 团队（管锦泽/张展华/赵佳政/张汇智）+ 学术引用尾卡 | Remotion |

> Demo 幕有 84s，足够把每个功能演清楚；时间轴千年演化是记忆点，钉在 B 段 strongest 拍。

## 三、制作架构（混合管线）

```
┌─ Remotion 工程（video/remotion/）─────────────────────────┐
│  ActⅠ/Ⅱ 动效组件  +  @remotion/three 加载现成 GLB         │
│  （复用 src/components/PorcelainViewer 的加载/材质逻辑）    │
│  ActⅢ <OffthreadVideo src=demo录屏.mp4> + 标注/速 ramp     │
│  <Audio src=bgm_0.9x.wav> 全片唯一音轨                     │
│  字幕/转场/卡点 全部 useCurrentFrame 声明式                │
└──────────────────────────────────────────────────────────┘
        ↑ 3D 素材                      ↑ Demo 素材
  仓库/1-7 高精度 GLB             Playwright 脚本驱动真实前端
  backend/data/images 馆藏 GLB    （npm run dev + backend）
  backend/cache/dgx-workbench     录 1080p 视频 → 剪出各功能段
```

**Demo 为什么用录屏而不是 Remotion 内嵌 iframe**：真实前端有异步加载、登录、交互，内嵌驱动脆弱；用 Playwright 脚本化点击/旋转/拖时间轴，录成视频再合成，稳定可复现，且展示的是真产品 UI（老师要的就是这个）。

## 四、素材清单（全部现成，直接取）

| 用途 | 路径 | 说明 |
| --- | --- | --- |
| 3D 主角（高精度） | 仓库/1-7/*.glb + 同名 jpg | 12-10 预生成高精度模型，附原照片，做品牌亮相/特写 |
| 馆藏 20 件 | backend/data/images/cma-*.glb + .texture.jpg | 文物库/时间轴/对比/讲解 |
| 馆藏元数据 | backend/data/artifacts.json | 20 件，含朝代/器型/尺寸/来源/许可 |
| 已保存重建任务 | backend/outputs/*.glb（59 个） | 演示「上传→已有模型」无需重建 |
| PBR 梅瓶 | backend/cache/dgx-workbench/meiping/meiping-pbr.glb | 2048² PBR 釉面特写 |
| 四向检查图 | docs/dgx-experiments/meiping.png、flat-four.png | 质检 critic 画面 |
| 开场照片 | benchmark/simple-v1/inputs/P02-relief-meiping.jpg | 青白釉刻花梅瓶（已用于样片） |
| 音乐 | video/bgm_0.9x.wav | 0.9× 变速不变调，全片唯一音轨 |

## 五、项目改动清单（展示哪里改哪里，targeted）

| # | 改动 | 为什么 | 范围 |
| --- | --- | --- | --- |
| 1 | `npm install` | 前端依赖缺失，跑 Demo/Remotion 的前置 | 已在后台装 |
| 2 | 新增 `backend/seed_demo.py` | 预置演示账号 + 把一个现成 GLB 挂成「已保存任务」+ 几条学习记录，**跳过重建过程**直接展示结果 | 新文件，不动现有逻辑 |
| 3 | 镜头前 UI 微调 | 隐藏开发杂项、导航文案干净、关掉调试水印 | 只改入镜页面 |
| 4 | 验证 AI 讲解 | ATRIA 密钥已在（len 67），预跑一遍演示问题确认带来源回答正常 | 验证，必要时调 prompt |
| 5 | 确认 modelUrl 解析 | 20 件馆藏 GLB 路径在前端能正确加载 | 验证 |

**不做**：不换引擎、不重写架构、不补 benchmark、不动多模态（团队已决策暂缓）。

## 六、仓库整理方案（归档为主，不删用户文件）

**现状判断**：当前分支 `feature/porcelain-agent3d` 已包含最全功能（Agent3D 工作台 + 质量评分 + 形制指纹 + 三轨重建 + 形态对比 + DGX），docs 里「zjz 与 morphology 未合并」是 10-14 的旧记录，**实际工作树已经合好了**。所以不需要冒险跨分支 merge。

**嵌套 git 仓库（已诊断并修复）**：项目里除主仓库外还有两个第三方引擎源码克隆——`backend/TripoSR`（VAST-AI-Research/TripoSR）和 `backend/SF3D`（Stability-AI/stable-fast-3d）。
- 问题：`backend/TripoSR` 被记成孤儿子模块指针（mode 160000）却**没有 .gitmodules**，git 持续报 modified content，异地克隆会失败；.gitignore 虽写了 `backend/TripoSR/` 但对已追踪的 gitlink 不生效。
- 修复（已执行，只动索引、可逆、不删文件）：`git rm --cached backend/TripoSR` 移除孤儿指针，.gitignore 接管，与 SF3D 一致。本地源码完好，仍由 `scripts/fetch_weights.ps1` 负责获取。
- 结论：两个引擎源码统一为「gitignore 的本地 vendored 目录」，不再需要 .gitmodules，子模块乱点消除。

| 步骤 | 操作 | 说明 |
| --- | --- | --- |
| 1 | 提交检查点 | 把 55 个未提交文件（+669/-111）在 feature/porcelain-agent3d 上 commit，保住进度 |
| 2 | 建 demo 分支 | 从当前分支拉 `demo-video`，视频相关改动都在这分支，不污染主开发 |
| 3 | 归档旧分支 | zjz/zzh/codex/morphology-comparison/pr-2 已被超越，打 tag 归档，**不删除**（需你确认） |
| 4 | 整理散落目录 | 仓库/（7 件高精度模型）→ 移到 video/assets/hero/ 集中管理；.shots/（调试截图）→ 归档；均不删 |
| 5 | video/ 纳入管理 | 渲染脚本/分析/样片已在 video/，加 .gitignore 排除 frames 大文件 |

> 第 3、4 步涉及移动/归档你们的文件，**先给方案，确认后再动手**。第 1、2 步是安全的进度保护。

## 七、执行步骤与里程碑

1. **M0 前置**：npm install（进行中）→ 验证 `npm run dev` + backend 能起 → seed_demo 预置数据。
2. **M1 Remotion 脚手架 + 10s 样片**：搭 video/remotion 工程，把开场风格平移成组件，用 @remotion/three 加载一件高精度 GLB，渲 10s 给你确认风格（替代 PIL 版）。
3. **M2 痛点幕 + 技术幕**：逐镜做 ActⅠ/Ⅱ 动效，卡点钉在实测重拍。
4. **M3 Demo 录制**：Playwright 脚本驱动真实前端，录文物库/三维/时间轴/对比/讲解/学习各段。
5. **M4 合成 + 卡点精修**：OffthreadVideo 嵌入 Demo，挂音乐，全片卡点微调，渲 1080p30 成片。
6. **M5 收尾**：团队页 + 学术引用尾卡，彩排控时 2:56。

## 八、风险与兜底

- **Chrome 渲染慢**：分段渲染 + 并行；只重渲改动段。
- **Demo 异步加载**：Playwright 显式 wait + 预置数据，避免转圈入镜。
- **AI 讲解网络**：ATRIA 走 niuniu.ca，预跑确认；不通则字幕如实写「检索式讲解·带馆藏引用」。
- **音乐版权**：课程内部使用一般可行；公开发布注意《若如初见》授权。
- **不现场重建**：全部用现成 GLB，杜绝 GPU 等待/翻车（按你要求）。