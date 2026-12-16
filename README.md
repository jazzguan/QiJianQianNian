# 器见千年

基于剖面几何的陶瓷形制重建与学习平台。本轮面向电脑浏览器。用实拍照片提取器身外轮廓，也可补一张 90° 侧面图估计不同高度的截面厚度。形制空间、双器比较和互动练习共用同一份剖面数据。

## 形制工作流

- `形制重建`（`/shape-reconstruction`）支持本地照片、已知通高或外口径、正侧剖面、证据视图、SVG、DXF、Profile JSON 与 GLB 下载。
- `形制空间`（`/shape-space`）展示馆藏样本的 14 维形制指纹、PCA 投影和相似器物。样本保留馆方原始档案、授权、尺寸来源及复核状态。
- `演化分析`（`/shape-evolution`）按器类查看跨朝代的样本分布，并提供统一器高或毫米尺度的双器剖面叠加。
- `学习中心`（`/shape-learning`）提供剪影判断、手绘搜形、按比例排序和差异判分。`对照实验室`（`/shape-lab`）展示已执行的测试和待补资料。

[重构验收说明](docs/器见千年_重构验收与答辩.md)

## DGX 多视角重建

智能体工作台支持在私有 DGX 上调用 Hunyuan3D-2mv 与 Hunyuan3D-2.1 Paint。上传正面与右侧照片，可补背面和左侧。参见[部署与复现](deploy/dgx/README.md)。

## 本机运行

在项目目录运行 PowerShell：

```powershell
npm install
npm run build
./start.ps1
```

打开 http://127.0.0.1:8000 。启动脚本优先使用 `backend/.venv`，其次使用 `qjqn-gpu` Conda 环境。首次启动时会在后台下载并预热模型权重。服务同时提供前端页面与 API。开发时可另行运行 `npm run dev`，Vite 将 API、图片和模型请求转发至 8000 端口。图片识别服务暂时不可用时，三维重建仍可继续。

后端启动后会在后台预热当前使用的三维模型，网页和普通 API 不会被阻塞。`/health` 和三维复原页面会显示“读取权重、加载到 CUDA、已就绪”等状态；保持后端进程运行可避免重复冷加载。若只需运行不使用重建的轻量服务，可在 `.env` 设置 `QJQN_PRELOAD_MODELS=false`。

## Android 真机运行

Android 端使用 Capacitor，包名为 `cn.qijianqiannian.app`。构建需要 JDK 21 和 Android SDK 36。脚本支持读取环境变量、`backend/cache/android` 中的工具链和本机默认安装路径。手机和电脑需连接同一局域网。

```powershell
# 1. 自动把电脑当前局域网 IPv4 写入本机 Android 配置
npm run android:configure

# 识别失败时可手动指定
npm run android:configure -- 192.168.1.11

# 2. 构建网页并同步到 Android 工程
npm run android:sync

# 3. 允许手机访问后端（网页本机运行仍使用普通的 ./start.ps1）
./start.ps1 -Lan

# 4. 打开 Android Studio，连接手机后点击 Run
npm run android:open

# 或直接生成调试 APK
npm run android:apk
```

真机首次调试若无法连接，先在手机浏览器访问 `http://电脑IPv4:8000/health`；无法打开通常是网络不同或 Windows 防火墙未允许 Python。局域网地址变化后重新执行 `android:configure` 和 `android:sync`。Android 端支持后置摄像头拍照、相册选择和分辨率/曝光/清晰度预检；账号采用 Bearer 会话，私人图片和 GLB 使用两小时有效的单文件签名链接，不会公开模型目录。

## 新环境安装

推荐 Python 3.10、Node.js 20 或更高版本。RTX 4060 8GB 等 NVIDIA 显卡使用 CUDA 环境：

```powershell
conda create -n qjqn-gpu python=3.10 pip -y
conda run -n qjqn-gpu python -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cu124
conda run -n qjqn-gpu python -m pip install -r backend/requirements.txt
Copy-Item backend/.env.example backend/.env
./scripts/fetch_weights.ps1
```

最后一条下载 Hunyuan3D-2mini 的形状权重和 Meshroom 便携版。

### 模型权重与 Meshroom

Hunyuan3D-2mini 权重约 3.6GB，Meshroom 便携版约 2.6GB。`./scripts/fetch_weights.ps1` 按需下载。

| 组件 | 来源 | 落到哪 | 大小 |
| --- | --- | --- | --- |
| Hunyuan3D-2mini 形状权重 | Hugging Face `tencent/Hunyuan3D-2mini`，只取 `hunyuan3d-dit-v2-mini` 子目录 | `backend/cache/hf_cache/` | 约 3.6GB |
| Meshroom 2023.3.0 | GitHub alicevision/Meshroom release | `backend/cache/Meshroom-2023.3.0/` | 约 2.6GB |

默认直连 Hugging Face。国内网络走镜像就加 `-Mirror "https://hf-mirror.com"`；镜像和直连哪个通，按自己网络实测选。下载中断直接重跑，curl 会续传。只装一部分用 `-SkipHunyuan` / `-SkipMeshroom`。

同城或同校的话，最省事的是从已装好的机器直接拷 `backend/cache` 整个目录（约 12GB，U 盘十几分钟），比任何网盘都快。

启动后，用 `/health` 的 `hunyuanInstalled` 和 `meshroomInstalled` 分别检查混元 3D 和环绕建档是否可用。

在 `backend/.env` 填写模型配置。密钥只由后端读取，文件已被 Git 忽略。

| 配置 | 用途 |
| --- | --- |
| ATRIA_BASE_URL / ATRIA_MODEL / ATRIA_API_KEY | 知识问答、对比分析与解释题评阅 |
| QJQN_VISION_PROVIDER | `chat-completions` 让识图复用 ATRIA 地址、模型与密钥，默认 `gemini` |
| ATRIA_REASONING_EFFORT / ATRIA_TIMEOUT_SECONDS | 可选推理强度与接口超时秒数 |
| GOOGLE_GEMINI_BASE_URL / GEMINI_MODEL / GEMINI_API_KEY | Gemini 模式下的图片识别与馆藏资料翻译 |
| TRIPOSR_RESOLUTION | 网格提取分辨率，默认 128 |
| QJQN_DEVICE | `auto` 优先 CUDA，亦可强制设为 `cuda` 或 `cpu` |
| QJQN_RECONSTRUCTION_ENGINE | `auto` 默认优先使用 Hunyuan3D-2mini，其次使用已配置的云端 InstantMesh。也可显式指定 `hunyuan` 或 `instantmesh` |
| SF3D_BAKE_RESOLUTION | SF3D 纹理烘焙分辨率，8GB 显存建议 1024 |
| QJQN_DB_PATH | 可选 SQLite 路径，默认 backend/data/app.sqlite3 |

本地单图生成模型为 Hunyuan3D-2mini，使用 NVIDIA CUDA。InstantMesh 是需要 HF token 的云端引擎。Meshroom 用于独立的多图摄影测量。

## 已接入功能

- 文物库：20 件馆藏，唐、宋、元、明、清各 4 件；名称搜索、朝代与器型筛选、图片、尺寸、馆藏编号、来源与收藏。
- 三维重建：本地混元 3D 与智能体重建、器口状态选择、正面轮廓与纹饰校正、可选器型识别、任务进度、取消、完整 GLB 下载以及模型保存与删除。单图结果可以带入环绕建档。
- 环绕建档（页面 `/multiview`）：上传 2–40 张环绕照片，走 Meshroom 摄影测量得到真实几何与实拍贴图；适合能绕器物一周拍摄的教学标本，展柜内文物仍走单图复原。
- 多引擎同图对比（页面 `/engine-compare`）：统一不同引擎产物的朝向和尺度，可并排查看几何与同源照片纹理，并比较顶点、面数、几何水密性、欧拉数和 GLB 大小。
- 历史演化：可拖动时间轴；上传器物按器型和可见特征检索同类馆藏；缺少同类记录时显示空状态。
- 形态对比：统一展示高度，计算口径、腹径、足径、比例和腹径位置；同步视角、部位对齐和带资料来源的 AI 差异分析。
- AI 讲解：整体与部位问答、自由输入、当前器物上下文、TF-IDF 检索和馆藏引用。
- 学习中心：注册登录、探索记录、学习时长、进度、收藏、判断、工艺、观察、排序和自由解释题；服务端判分与 AI 评阅。
- 首页：根据已探索器型推荐未探索馆藏与未完成任务。

馆藏数据与照片逐件记录 CC0 许可和原始链接。历史器物使用照片轮廓建模，上传单图使用本地三维引擎。正面纹饰来自原照片，侧背纹饰由单图估计。馆藏厘米尺寸与归一化为 30 的展示高度分别保存。[克利夫兰艺术博物馆 Open Access](https://www.clevelandart.org/open-access)

## 数据与隐私

- 上传的照片、生成的三维模型和浏览网格只保存在运行后端的本机（`backend/data` 与 `backend/outputs`），不随前端分发；私人文件通过两小时有效的单文件签名链接访问，不公开模型目录。
- 用户可以随时删除自己的上传内容：调用 `DELETE /api/models/{taskId}` 会永久删除该任务的原图、完整 GLB、浏览网格、热力图和数据库记录。进行中的任务需先取消再删除。
- 学习中心的答题记录属于学习成果，删除模型时会保留，不会一并清除。
- 没有配置云端密钥时，整条重建链路可完全离线运行，图片不会发送到第三方。

## 验证

```powershell
Set-Location backend
# 使用 qjqn-gpu 环境的 python（按本机实际路径替换）
& "D:\SoftWare\Anaconda\envs\qjqn-gpu\python.exe" -m unittest test_photo_surface test_platform test_morphology -v
# 真实 API 与重建全流程验证（会调用已配置模型服务）
& "D:\SoftWare\Anaconda\envs\qjqn-gpu\python.exe" live_smoke.py
# 页面引擎选择闭环：非法引擎应 400，指定引擎产物的 modelMethod 应回显该引擎
```

`live_smoke.py` 使用独立的 `backend/cache/smoke.sqlite3` 数据库，验证问答、识别、重建、文件访问、保存和对比。

数据重新导入：

```powershell
& "D:\SoftWare\Anaconda\envs\qjqn-gpu\python.exe" backend/import_collection.py
```

项目实现说明见 [docs/implementation.md](docs/implementation.md)，API 入口与存储说明见 [backend/README.md](backend/README.md)。
