"""旋转体车削主引擎（lathe_engine）单元测试与代表样本核验。"""
import time
import unittest
from pathlib import Path

import trimesh

from app.lathe_engine import reconstruct_lathe
from app.morphology import measure_profile
from app.photo_surface import export_photo_model

DATA_DIR = Path(__file__).resolve().parent / "data" / "images"
BENCH_DIR = Path(__file__).resolve().parent.parent / "benchmark" / "benchmark" / "simple-v1" / "inputs"


class LatheEngineTests(unittest.TestCase):
    def test_representative_vessels_build_a_watertight_lathe_without_slow_meshing(self):
        samples = [
            DATA_DIR / "cma-76524.jpg",
            BENCH_DIR / "P02-relief-meiping.jpg",
            BENCH_DIR / "P04-blue-white-double-ear-jar.jpg",
        ]
        for path in samples:
            if not path.is_file():
                continue
            t0 = time.time()
            geometry_started = t0

            def progress(_stage, percent):
                nonlocal geometry_started
                if percent == 45:
                    geometry_started = time.time()

            art = reconstruct_lathe(path.read_bytes(), progress)
            geometry_seconds = time.time() - geometry_started
            dt = time.time() - t0
            mesh = art.mesh.to_geometry() if isinstance(art.mesh, trimesh.Scene) else art.mesh
            welded = trimesh.Trimesh(vertices=mesh.vertices, faces=mesh.faces, process=True)
            params = measure_profile(art.profile)
            self.assertGreater(len(mesh.faces), 10000)
            self.assertTrue(welded.is_watertight, f"{path.name} 焊接 UV 接缝后应保持几何水密")
            self.assertLess(geometry_seconds, 15.0)
            self.assertGreater(params["heightBellyRatio"], 0.4)
            print(
                f"{path.name}: {dt:.2f}s total, {geometry_seconds:.2f}s after segmentation "
                f"| faces={len(mesh.faces)} | geom_watertight={welded.is_watertight} "
                f"| tilt={art.perspective['axisTiltDeg']} | pitch={art.perspective['estimatedPitchDeg']} "
                f"| mouth={art.projection['mouth']} | ears={art.projection['hasAttachments']} "
                f"| h/b={params['heightBellyRatio']:.3f}"
            )

    def test_export_glb_roundtrip(self):
        sample = DATA_DIR / "cma-76524.jpg"
        if not sample.is_file():
            self.skipTest("缺少样本图片")
        art = reconstruct_lathe(sample.read_bytes())
        out = Path(__file__).resolve().parent / "outputs" / "lathe-cma-76524.glb"
        out.parent.mkdir(parents=True, exist_ok=True)
        export_photo_model(art.mesh, out)
        self.assertTrue(out.is_file() and out.stat().st_size > 100_000)


if __name__ == "__main__":
    unittest.main()
