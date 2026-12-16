# 后端运行与 API

后端采用 FastAPI、SQLite、Gemini、Atria 与 GPU 加速的 Hunyuan3D-2mini。安装和启动步骤见项目根目录 README。

## 接口

| 方法 | 路径 | 内容 |
| --- | --- | --- |
| GET | /health | 服务、模型配置与加载状态 |
| POST | /api/auth/register、/api/auth/login | 注册或登录 |
| GET、POST | /api/auth/me、/api/auth/logout | 当前账号、退出 |
| GET | /api/artifacts、/api/porcelain/{id} | 搜索馆藏、详情 |
| GET | /api/timeline | 时间轴 |
| POST | /api/recognize | multipart file 图片识别 |
| POST | /api/evolution/match | 器型与特征匹配 |
| POST | /api/reconstruct | 登录后上传并创建任务；视觉识别不可用时仍继续本地重建 |
| GET、DELETE | /api/task/{id} | 实际进度、取消 |
| GET | /api/model/{id}、/api/models | 单个模型、本人历史任务 |
| POST、DELETE | /api/models/{id}/save | 保存或取消保存 |
| GET | /files/{id}/{filename} | 本人的图片、完整网格、浏览网格、热力图 |
| POST | /api/measure、/api/compare | 几何测量与对比 |
| POST | /api/compare/explain | 根据测量与馆藏资料解释差异 |
| POST | /api/ask、/api/ask/part | 自由问答、部位讲解 |
| GET | /api/learning、/api/learning/tasks | 本人学习汇总、公开题目 |
| POST | /api/learning/events、/api/learning/attempts | 记录行为、提交答案 |
| POST、DELETE | /api/favorites/{id} | 收藏或取消 |
| GET | /api/recommendations | 器物与任务推荐 |

完整字段定义可在服务启动后访问 /docs 。

`/api/recognize` 是独立的云端视觉识别接口，需要 Gemini 配置；`/api/reconstruct` 仅把视觉识别作为可选增强，不以云端密钥作为本地 Hunyuan3D-2mini 重建的前置条件。

服务默认在启动后通过后台线程预热三维模型，不阻塞文物库等普通请求。`/health` 的 `hunyuanModel` 字段提供 `idle/loading/ready/error` 状态、当前阶段和设备信息；重建任务也会显示等待预热、图像分割、结构推理和网格提取阶段。设置 `QJQN_PRELOAD_MODELS=false` 可关闭启动预热。

## Porcelain-Agent3D

从「三维重建」上传正面照，可另传左右侧、背面和俯视实拍。自动模式先检查本机权重和已配置的服务。视觉模型根据器型、保存状态和可用照片建议引擎，系统在前景提取和视角核验后再做选择。标准档有合格侧照或背照时可选本地混元 2mv Turbo。没有适用的模型建议时，依次尝试腾讯云混元、Tripo、可用的 Turbo 和本地混元 2mini。指定引擎时保留用户的选择。工作台的能力状态来自 `GET /health`。

- `POST /api/reconstruct/agentic` 接收 multipart `file`，可选 `side_image`、`engine`、`aiMultiview`、`reviewViewsBefore3d`、`shapePrior` 和 `height`。旧字段 `enableMultiview` 仍可传入。
- **单张实拍自动筛选**。默认关闭 AI 补图。上传一张正面照，选自动引擎和标准档，勾选「允许按需补图」，保持预览关闭，启用视觉导演。对应参数为 `engine=auto`、`outputQuality=standard`、`aiMultiview=true`、`reviewViewsBefore3d=false`、`maxRefineRounds>0`。需要配置视觉和生图接口，且本地混元 2mini 和 2mv Turbo 均可用。服务使用项目的生图接口，独立于聊天会话。
- 仅对判断为完整、且视觉规划明确需要额外视角的器物尝试。按规划顺序最多选一个侧面或背面。生图不合格时可按纠偏意见重试一次。视觉结果必须同时为一致且达到 70 分，才会额外生成 Turbo 白模。无法复核、未选角度、检测到残损、缺少双引擎或优先云端时走原照路径。手动预览、指定引擎和上传多张实拍仍使用各自的参考图流程。
- 比较时统一投影到实拍坐标系，检查闭合性、分件、器口、耳孔、正面整体和左右分段轮廓。补图候选的轮廓 IoU 至少要提升 0.5 个百分点。自动筛选的推断图只用于试建形，不能用于开孔、贴图或充当验收照片。可在 `recipe.singlePhotoCheck` 查看所选角度、采用与否、原因及可用的轮廓指标。IoU 仅描述眼前这张照片的轮廓吻合程度，不能推断背面或内部是否真实。
- 选择 `engine=hunyuan_mv_turbo` 可直接生成多视角白模。正面使用 `file`，右侧、左侧和背面分别使用 `side_image`、`left_image`、`back_image`，至少提交一个可用的辅助视角。实际参与形状推理的视角见 `shapeInputAngles`。将腾讯发布的 Turbo 子目录中的 `config.yaml` 与 `model.fp16.safetensors` 放入 `cache/hy3dgen/tencent/Hunyuan3D-2mv/hunyuan3d-dit-v2-mv-turbo/`。 [腾讯 2mv Turbo 权重](https://huggingface.co/tencent/Hunyuan3D-2mv/tree/main/hunyuan3d-dit-v2-mv-turbo)
- 开启预览后，`GET /api/task/{id}` 返回 `awaiting_review`。通过 `POST /api/models/{id}/regenerate-view` 提交 `angle` 与可选 `guidance`，轮询 `viewOperation.status`。使用 `POST /api/models/{id}/confirm-views` 确认并恢复 3D 生成。
- 完成后通过 `GET /api/model/{id}` 查看模型。任务和模型返回 `recipe`、`viewMeta`、`toolTrace`、`versions` 与 `currentVersion`。AI 补全图带有独立来源标记，实拍侧图不会被重画。
- `recipe.condition` 标记保存状态。残损件关闭自动补图、规整和附件重造。辅助图的 `role` 分为形状和贴图、仅形状、仅观察、排除。俯视图不进入多视角形状推理。未经一致性核验的自动生成图不进入形状或贴图融合。
- `status=success` 表示已保存可打开的版本。查看最后一条带 `stagePassed` 的记录判断视觉复核结果。白模阶段未通过时暂停自动贴图，保留已获采纳的局部修改。无视觉服务或关闭导演循环时不产生这份阶段结论。
- [跨器型验证记录和复测命令](../docs/三维重建跨器型自动化验证.md)列出三组真实样本、独立复核和本地 GPU 复测的区别。使用 `eval_transfer.py --live` 会把指定样本提交给配置的视觉服务，`--local-probe` 只读既有判断并在本地重新出模。
- `POST /api/models/{id}/refine` 接收 `instruction` 和可选 `baseVersion`。需要 VLM 视觉导演已配置，提交后轮询 `refinement.status`。前景、参考图、局部特写和 GLB 通过私有文件接口访问。

按 [.env.example](.env.example) 在后端配置 VLM、生图与商业 3D 服务。BiRefNet General 的 ONNX 权重可通过 `QJQN_BIREFNET_ONNX` 指定，权重不可用时回退到已缓存的 U2NetP 或 GrabCut。TokenHub 3D 接收已托管的辅助图 URL，配置 TC3 时可提交本地净化图像。俯视辅助图留在后端，用于器口核验和本地融合。 [TokenHub 混元 3D](https://cloud.tencent.com/document/product/1823/137181) · [腾讯云混元 3D Pro](https://cloud.tencent.com/document/api/1804/123447) · [Tripo 多视角接口](https://developers.tripo3d.com/en/docs/generation-multiview-to-model/standard)

使用 `python -m unittest test_agentic_api test_image_gen test_vision_agent test_multiview_texture` 验证模拟闭环和贴图。配置付费服务后，可用 [agent3d_eval.py](agent3d_eval.py) 跑三维重建对照，按任务书复核清粉彩双耳瓶、P04 青花短耳罐及单色釉样品的纹饰、耳根和器口。

首次在答辩机或新检出的工作目录运行时，先下载 [演示数据 ZIP](https://github.com/jazzguan/QiJianQianNian/releases/tag/reconstruction-demo-2026-12-10)。压缩包包含同一个演示账号的重建记录、原图、各版本 GLB、质检图、收藏和学习事件。使用已安装项目后端依赖的 Python，在项目根目录执行以下命令。

```powershell
python backend/demo_fixture.py restore .\reconstruction-demo.zip
.\start.ps1 -Demo
```

恢复时根据提示设置本机密码，然后用 `reconstruction-demo` 登录。在「三维重建」展开「智能体重建记录」即可查看成品。首选本机已有的演示库时可直接启动 `start.ps1 -Demo`。恢复脚本会保留已有目录并拒绝覆盖。分享包中的记录会归入新建的本机账号，密码和已有会话由本机独立管理。

更新测试快照时，可用 `python backend/demo_fixture.py export reconstruction-demo.zip --username <本机演示用户名>` 导出该账号的数据。演示模式在启动时关闭云端凭证和预热。

## 数据

- backend/data/artifacts.json：20 件馆藏及原始元数据、许可、来源和分割轮廓。
- backend/data/images：压缩后的 CC0 馆藏照片。
- backend/data/app.sqlite3：账号、会话、收藏、学习事件、答题记录、任务与模型保存状态。
- backend/outputs：重建图片与模型；文件接口校验账号归属。
- backend/cache：模型权重与真实接口验证数据库。

密码使用带随机盐的 PBKDF2-SHA256 保存；会话令牌以哈希保存，浏览器使用 HttpOnly cookie。上传图片最多12MB；任务按账号保存，服务重启后进行中的任务标为中断，可重新上传。

## 模型与形态

Hunyuan3D-2mini 使用 CUDA 推理。U2NetP 由轻量 ONNX Runtime 会话直接执行并在进程内复用，避免 rembg 默认导入 PyMatting/Numba 带来的长时间初始化。完整网格用于几何测量，浏览版本简化至最多18,000面；两个版本均嵌入原照片的正面纹饰贴图。三维展示统一高度30；实际馆藏尺寸保留在measurementsText。

photo_surface.py将正面照片投影到模型，并关于前后分界平面镜像到背面，按器物高度和水平曲面位置计算UV，保持侧面衔接。GLB采用KHR_materials_unlit，避免照片中已有的明暗被二次照明改变。update_surfaces.py可在本机为已下载的馆藏及已完成的上传模型重新生成纹理，无需再次调用云端服务。

热力图以表面法线和假设相机方向计算可观测性指标。
