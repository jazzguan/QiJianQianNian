"""三维重建统一入口：单图引擎（本地/云端）与多图 Meshroom 分开装配。"""
import os
import threading
from importlib import import_module
from importlib.util import find_spec
from pathlib import Path

from . import config

SINGLE_IMAGE_ENGINES = ("lathe", "hunyuan", "instantmesh")
CLOUD_ENGINES = ("hunyuan_cloud", "tripo_cloud")
AGENT_ENGINES = (*CLOUD_ENGINES, "hunyuan")
DEFAULT_AUTO_ORDER = SINGLE_IMAGE_ENGINES


def _available(name: str) -> bool:
    if name == "lathe":
        return True
    if name in CLOUD_ENGINES:
        return import_module(f".{name}_engine", package=__package__).is_available()
    if name == "instantmesh":
        try:
            import gradio_client  # noqa: F401
        except ImportError:
            return False
        # 匿名调用 ZeroGPU 的 GPU 阶段稳定失败；只有配了 HF token 才算可用。
        return bool(
            os.environ.get("HF_TOKEN") or os.environ.get("HUGGING_FACE_HUB_TOKEN")
        )
    if name == "meshroom":
        from .meshroom_engine import is_available

        return is_available()
    if name == "hunyuan":
        if find_spec("torch") is None or not (Path(config.HUNYUAN_DIR) / "hy3dgen").is_dir():
            return False
        try:
            from .hunyuan_engine import is_available
        except (ImportError, OSError):
            return False

        return is_available()
    return False


def _auto_order():
    override = os.environ.get("QJQN_SINGLE_IMAGE_ORDER")
    if override:
        order = [x.strip() for x in override.split(",") if x.strip()]
    else:
        order = list(DEFAULT_AUTO_ORDER)
    return [x for x in order if x in SINGLE_IMAGE_ENGINES]


_inference_lock = threading.Lock()


def reconstruct(image_bytes, progress, engine=None, *, prepare_hunyuan_image=None):
    """单图重建：返回 (trimesh, 引擎名)。

    engine 为请求级指定（"hunyuan"/"instantmesh"/"auto"），由前端按用户选择传入；
    为空时回退到环境变量 QJQN_RECONSTRUCTION_ENGINE，保证既有调用行为不变。
    """
    requested = (engine or os.environ.get("QJQN_RECONSTRUCTION_ENGINE", "auto")).lower()
    valid = {"auto", *SINGLE_IMAGE_ENGINES}
    if requested not in valid:
        raise RuntimeError(
            "QJQN_RECONSTRUCTION_ENGINE 只能是 auto、" + "、".join(SINGLE_IMAGE_ENGINES)
        )
    order = _auto_order() if requested == "auto" else [requested]
    errors = []
    for name in order:
        if not _available(name):
            errors.append(f"{name} 未就绪")
            continue
        try:
            if name == "lathe":
                from .lathe_engine import reconstruct_lathe
                return reconstruct_lathe(image_bytes, progress).mesh, "lathe"
            module = __import__(f"app.{name}_engine", fromlist=["reconstruct"])
            engine_image = image_bytes
            if name == "hunyuan" and prepare_hunyuan_image is not None:
                engine_image = prepare_hunyuan_image()
            with _inference_lock:
                return module.reconstruct(engine_image, progress), name
        except Exception as exc:
            errors.append(f"{name}: {exc}")
            if requested != "auto":
                raise
    raise RuntimeError("没有可用的单图重建引擎：" + "；".join(errors))


def reconstruct_multi(image_paths, progress, workdir=None, export_glb=None):
    """多图重建：仅支持 Meshroom，返回 (trimesh, 'meshroom')。"""
    if not _available("meshroom"):
        raise RuntimeError("Meshroom 未就绪：请先下载便携版并确认 meshroom_batch.exe")
    from .meshroom_engine import reconstruct as meshroom_reconstruct

    return (
        meshroom_reconstruct(
            image_paths, progress, workdir=workdir, export_glb=export_glb
        ),
        "meshroom",
    )


def agent_engine(engine, *, allow_cloud=True):
    """Resolve an explicit engine or choose the best configured candidate."""
    order = AGENT_ENGINES if engine == 'auto' else (engine,)
    for name in order:
        if name in CLOUD_ENGINES and not allow_cloud:
            continue
        if name in AGENT_ENGINES and _available(name):
            return name
    raise RuntimeError(f'重建引擎 {engine} 未就绪，请选择已配置的引擎')


def reconstruct_cloud(image_bytes, progress, engine, views=None):
    if engine not in CLOUD_ENGINES or not _available(engine):
        raise RuntimeError('云端 3D 引擎未配置')
    module = import_module(f'.{engine}_engine', package=__package__)
    return module.reconstruct(image_bytes, progress, views=views)


def multiview_transport(engine):
    if engine == 'tripo_cloud':
        return 'inline'
    if engine == 'hunyuan_cloud':
        from . import hunyuan_cloud_engine, tokenhub_image_engine

        if hunyuan_cloud_engine.uses_hosted_views():
            return 'hosted' if tokenhub_image_engine.is_available() else None
        return 'inline'
    return None


def status():
    result = {
        "reconstructionEngine": os.environ.get("QJQN_RECONSTRUCTION_ENGINE", "auto"),
        "instantmeshInstalled": _available("instantmesh"),
        "meshroomInstalled": _available("meshroom"),
        "hunyuanInstalled": _available("hunyuan"),
    }
    result["singleImageEngines"] = [
        {"name": name, "available": _available(name)} for name in (*SINGLE_IMAGE_ENGINES, *CLOUD_ENGINES)
    ]
    result["agentMultiviewEngines"] = [
        item["name"] for item in result["singleImageEngines"]
        if item["available"] and multiview_transport(item["name"])
    ]
    if result["instantmeshInstalled"]:
        from .instantmesh_engine import model_status as instant_status

        result["instantmeshModel"] = instant_status()
    if result["meshroomInstalled"]:
        from .meshroom_engine import model_status as meshroom_status

        result["meshroomModel"] = meshroom_status()
    if result["hunyuanInstalled"]:
        from .hunyuan_engine import model_status as hunyuan_status

        result["hunyuanModel"] = hunyuan_status()
    return result


def start_preload():
    """启动 auto 模式会优先选择的本地引擎预热，云端引擎无需预热。"""
    requested = os.environ.get("QJQN_RECONSTRUCTION_ENGINE", "auto").lower()
    use_hunyuan = requested == "hunyuan" or (requested == "auto" and "hunyuan" in _auto_order())
    if use_hunyuan and _available("hunyuan"):
        from .hunyuan_engine import start_preload as start_hunyuan_preload

        return start_hunyuan_preload()
    return None
