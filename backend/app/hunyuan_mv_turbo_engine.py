"""Local Hunyuan 2mv Turbo multiview shape generation."""
import io
from functools import lru_cache
from pathlib import Path

from PIL import Image

from . import config
from .providers import ProviderError

REPO = 'tencent/Hunyuan3D-2mv'
SUBFOLDER = 'hunyuan3d-dit-v2-mv-turbo'
ANGLES = ('left', 'back', 'right')


def is_available():
    folder = Path(config.HUNYUAN_MODEL_ROOT, REPO, SUBFOLDER)
    weights = folder / 'model.fp16.safetensors'
    if not ((folder / 'config.yaml').is_file() and weights.is_file() and weights.stat().st_size > 4_000_000_000
            and (Path(config.HUNYUAN_DIR) / 'hy3dgen').is_dir()):
        return False
    from .hunyuan_engine import torch

    return torch.cuda.is_available()


def prepare_inputs(front, views):
    if not set(views).intersection(ANGLES):
        raise ValueError('混元 2mv Turbo 需要正面和至少一张已净化的侧面或背面参考图')
    result = {}
    for angle, data in [('front', front), *((key, views[key]) for key in ANGLES if key in views)]:
        with Image.open(io.BytesIO(data)) as image:
            result[angle] = image.convert('RGBA')
    return result


def release_pipeline():
    if _pipeline.cache_info().currsize:
        import gc

        _pipeline.cache_clear()
        gc.collect()


@lru_cache(maxsize=1)
def _pipeline():
    # The single-view engine sets up the shared local Hunyuan source checkout.
    from . import hunyuan_engine
    from hy3dgen.shapegen import Hunyuan3DDiTFlowMatchingPipeline

    hunyuan_engine.release_pipeline()
    return Hunyuan3DDiTFlowMatchingPipeline.from_pretrained(
        str(Path(config.HUNYUAN_MODEL_ROOT, REPO)), subfolder=SUBFOLDER, device='cpu',
    )


def reconstruct(image_bytes, progress, *, views, seed=None):
    from .hunyuan_engine import torch

    images = prepare_inputs(image_bytes, views)
    if not is_available():
        raise ProviderError('混元 2mv Turbo 未就绪，请检查本地权重与 CUDA')
    progress('加载混元 2mv Turbo 权重', 16)
    pipe = _pipeline()
    device = torch.device('cuda')
    generator = None if seed is None else torch.Generator(device=device).manual_seed(seed)
    hook = None

    def start_denoising(model, _inputs):
        hook.remove()
        pipe.conditioner.to('cpu')
        torch.cuda.empty_cache()
        model.to(device)

    try:
        with torch.inference_mode():
            # Stage the image encoder, DiT and VAE separately for laptop GPUs.
            pipe.device = device
            pipe.conditioner.to(device)
            hook = pipe.model.register_forward_pre_hook(start_denoising)
            progress(f'混元 2mv Turbo 使用 {len(images)} 个视角推理', 50)
            latents = pipe(image=images, num_inference_steps=5, generator=generator,
                           output_type='latent', enable_pbar=False)
            pipe.model.to('cpu')
            torch.cuda.empty_cache()
            pipe.vae.to(device)
            progress('提取多视角白模网格', 72)
            mesh, = pipe._export(latents, octree_resolution=256, num_chunks=4500, enable_pbar=False)
    except torch.cuda.OutOfMemoryError:
        raise ProviderError('混元 2mv Turbo 显存不足，可关闭其他 GPU 程序后用正面与一张侧面重试') from None
    finally:
        if hook is not None:
            hook.remove()
        pipe.to('cpu')
        torch.cuda.empty_cache()
    if mesh is None or not len(mesh.faces):
        raise ValueError('混元 2mv Turbo 未生成有效网格')
    progress('多视角白模已生成', 100)
    return mesh
