"""Hunyuan3D-2mini 单图形状生成引擎（本地，8GB 显存可跑）。

基于 Tencent/Hunyuan3D-2 开源仓库的 mini DiT（0.6B）形状管线。
形状管线条件端只有图像（DINOv2），本模块先实现"图→形状"；
文字条件需经 text2image 中转，由后续多模态接口接入，此处不伪造。
仅做真实推理，权重或代码缺失时抛出明确异常。
"""
import os
import sys
import threading
from io import BytesIO
from pathlib import Path

import numpy as np
import torch
from PIL import Image

from . import config

# 让 Hunyuan 代码与本地权重可被定位，并避开会卡死的 xet 后端。
os.environ.setdefault("HF_HOME", os.path.join(config.BASE_DIR, "cache", "hf_cache"))
os.environ.setdefault("U2NET_HOME", os.path.join(config.BASE_DIR, "cache", "rembg"))
os.environ["HY3DGEN_MODELS"] = config.HUNYUAN_MODEL_ROOT
os.environ["HF_HUB_DISABLE_XET"] = "1"
sys.path.insert(0, config.HUNYUAN_DIR)

_lock = threading.Lock()
_state_lock = threading.Lock()
_pipeline = None
_device = None
_state = {
    "status": "idle",
    "stage": "等待加载",
    "progress": 0,
    "error": None,
}


def _set_state(status, stage, progress, error=None):
    with _state_lock:
        _state.update(status=status, stage=stage, progress=progress, error=error)


def is_available():
    """代码目录与 DiT 权重都在才算就绪。"""
    code_ok = (Path(config.HUNYUAN_DIR) / "hy3dgen").is_dir()
    weight = (
        Path(config.HUNYUAN_MODEL_ROOT)
        / config.HUNYUAN_REPO
        / config.HUNYUAN_SUBFOLDER
        / "model.fp16.safetensors"
    )
    return torch.cuda.is_available() and code_ok and weight.is_file() and weight.stat().st_size > 1_000_000_000


def model_status():
    with _state_lock:
        return {**_state, "device": _device or selected_device()}


def selected_device():
    if not torch.cuda.is_available():
        raise RuntimeError("Hunyuan3D 形状管线需要 CUDA，但未检测到可用 NVIDIA GPU")
    return "cuda"


def release_pipeline():
    """Release CPU weights before switching to the multiview generator."""
    global _pipeline
    with _lock:
        if _pipeline is not None:
            import gc

            _pipeline = None
            _set_state("idle", "单图权重已释放", 0)
            gc.collect()


def get_pipeline():
    """惰性加载 Hunyuan 形状管线（进程内单例）。"""
    global _pipeline, _device
    with _lock:
        if _pipeline is not None:
            return _pipeline
        _set_state("loading", "导入 Hunyuan3D 运行库", 8)
        try:
            from . import hunyuan_mv_turbo_engine
            from hy3dgen.shapegen import Hunyuan3DDiTFlowMatchingPipeline

            hunyuan_mv_turbo_engine.release_pipeline()
            _set_state("loading", "读取本地权重并构建管线", 12)
            device = selected_device()
            _pipeline = Hunyuan3DDiTFlowMatchingPipeline.from_pretrained(
                config.HUNYUAN_REPO,
                subfolder=config.HUNYUAN_SUBFOLDER,
                device="cpu",
            )
            _device = device
            _set_state("ready", "Hunyuan3D 权重已载入内存", 20)
            return _pipeline
        except Exception as exc:  # noqa: BLE001
            message = str(exc)[:500]
            _set_state("error", "Hunyuan3D 管线加载失败", 0, message)
            raise RuntimeError(message) from exc


def start_preload():
    def preload():
        try:
            get_pipeline()
        except RuntimeError:
            pass  # get_pipeline records the error for /health.

    worker = threading.Thread(target=preload, name="hunyuan-preload", daemon=True)
    worker.start()
    return worker


def _remove_background(image):
    """Reuse the agent pipeline's validated foreground for the shape model."""
    from .foreground import remove_background
    from .image_purifier import _foreground

    try:
        foreground, _, _, _ = _foreground(image, {"hasReflection": False})
    except ValueError:
        # Keep borderline photos usable through the same CPU segmenter as the photo tools.
        return remove_background(image)
    return foreground.crop(foreground.getbbox())


def _extract_high_surface(pipeline, latents, progress):
    """Sample the learned field at 640-grid spacing inside the coarse object's bounds."""
    import trimesh
    from skimage.measure import marching_cubes

    vae = pipeline.vae
    decoded = vae(latents / vae.scale_factor)
    coarse, = vae.latents2mesh(decoded, bounds=1.01, mc_level=0., octree_resolution=160, num_chunks=4500)
    if coarse is None:
        raise RuntimeError("未识别到可以进行高精度提取的器物曲面")
    sample_min = np.maximum(-1.01, coarse.mesh_v.min(axis=0) - .065)
    sample_max = np.minimum(1.01, coarse.mesh_v.max(axis=0) + .065)

    def extract(resolution):
        pitch = 2.02 / resolution
        shape = tuple((np.ceil((sample_max - sample_min) / pitch).astype(int) + 1).tolist())
        ny, nz = shape[1:]
        count = int(np.prod(shape))
        device, dtype = decoded.device, decoded.dtype
        origin = torch.as_tensor(sample_min, device=device, dtype=torch.float32)
        field = torch.empty(count, device=device, dtype=dtype)
        for start in range(0, count, 6000):
            stop = min(start + 6000, count)
            index = torch.arange(start, stop, device=device)
            grid = torch.stack((index // (ny * nz), (index // nz) % ny, index % nz), dim=1)
            points = (grid * pitch + origin).to(dtype=dtype)
            values = vae.geo_decoder(queries=points.unsqueeze(0), latents=decoded)
            field[start:stop] = values.reshape(-1)
        volume = field.cpu().float().reshape(shape).numpy()
        vertices, faces, _, _ = marching_cubes(volume, level=0., spacing=(pitch,) * 3, allow_degenerate=False)
        return trimesh.Trimesh(vertices + sample_min, faces[:, ::-1], process=False)

    try:
        return extract(config.HUNYUAN_HIGH_OCTREE)
    except torch.cuda.OutOfMemoryError:
        pass
    torch.cuda.empty_cache()
    progress("显存不足，改用 512 网格提取", 73)
    return extract(512)


def reconstruct(image_bytes: bytes, progress=lambda stage, value: None, *, high_quality=False):
    """输入图片字节，输出 trimesh.Trimesh（白模带默认顶点色）。"""
    if not is_available():
        raise RuntimeError(
            "Hunyuan3D 未就绪：请确认代码目录与 DiT 权重（model.fp16.safetensors）"
        )
    pipeline = get_pipeline()

    progress("图像分割", 35)
    with Image.open(BytesIO(image_bytes)) as image:
        if 'A' in image.getbands() and image.getchannel('A').getextrema()[0] < 255:
            cut = image.convert('RGBA')
        else:
            cut = _remove_background(image.convert('RGB'))

    progress("三维结构推理", 55)
    t0 = __import__("time").time()
    try:
        pipeline.to(_device)
        with torch.inference_mode():
            if high_quality:
                latents = pipeline(image=cut, num_inference_steps=config.HUNYUAN_STEPS, output_type="latent")
                progress("高精度曲面提取", 72)
                mesh = _extract_high_surface(pipeline, latents, progress)
            else:
                mesh = pipeline(
                    image=cut,
                    num_inference_steps=config.HUNYUAN_STEPS,
                    octree_resolution=config.HUNYUAN_OCTREE,
                    num_chunks=6000,
                )[0]
        torch.cuda.synchronize()
    finally:
        pipeline.to("cpu")
        torch.cuda.empty_cache()
    _set_state("ready", "三维模型已就绪", 90)

    # 多数情况下输出已水密；偶发边缘孔洞导致不水密时，仅在此时做一次修复。
    if not mesh.is_watertight:
        repaired = mesh.process()
        if repaired.is_watertight:
            mesh = repaired

    # 形状管线输出无材质白模，补统一顶点色，保证前端可稳定渲染。
    if not hasattr(mesh.visual, "vertex_colors") or mesh.visual.vertex_colors is None:
        mesh.visual.vertex_colors = np.full((len(mesh.vertices), 4), 200, dtype=np.uint8)

    progress("提取三维网格", 95)
    _set_state("ready", "三维模型已就绪", 100)
    _state["elapsed"] = round(__import__("time").time() - t0, 1)
    return mesh
