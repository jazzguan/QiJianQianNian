import { useEffect, useMemo, useState, useLayoutEffect } from "react";
import * as THREE from "three";
import { Canvas, useThree } from "@react-three/fiber";
import { OrbitControls } from "@react-three/drei";
import { GLTFLoader } from "three-stdlib";

function Display({
  scene,
  mode,
  angle,
  auto,
}: {
  scene: THREE.Group;
  mode: number;
  angle: number;
  auto: boolean;
}) {
  const { camera, size } = useThree();
  const obj = useMemo(() => {
    const group = scene.clone(true);
    const bounds = new THREE.Box3().setFromObject(group);
    const center = bounds.getCenter(new THREE.Vector3());
    const k = 2 / Math.max(...bounds.getSize(new THREE.Vector3()).toArray());
    group.position.sub(center).multiplyScalar(k);
    group.scale.multiplyScalar(k);
    if (mode !== 0)
      group.traverse((o) => {
        if (o instanceof THREE.Mesh)
          o.material =
            mode === 3
              ? new THREE.MeshBasicMaterial({ vertexColors: true, side: THREE.DoubleSide })
              : new THREE.MeshStandardMaterial({
                  color: mode === 1 ? 0xf8ecdb : 0xe3c88a,
                  wireframe: mode === 2,
                  roughness: 0.66,
                });
      });
    return group;
  }, [scene, mode]);
  useEffect(
    () => () => {
      if (mode !== 0)
        obj.traverse((o) => {
          if (o instanceof THREE.Mesh) o.material.dispose();
        });
    },
    [obj, mode],
  );
  useLayoutEffect(() => {
    const d = 5.63 * Math.max(1, size.height / size.width);
    const a = angle % 3;
    camera.position.set(a === 1 ? d : 0, a === 2 ? d : 0.38, a === 0 ? d : 0.001);
    camera.lookAt(0, 0, 0);
  }, [angle, camera, size]);
  return (
    <>
      <primitive object={obj} />
      <OrbitControls
        key={angle}
        autoRotate={auto}
        autoRotateSpeed={2.1}
        enablePan={false}
        minDistance={1.6}
        maxDistance={12}
      />
    </>
  );
}
export function ObjectView({
  url,
  mode,
  angle,
  auto,
}: {
  url: string;
  mode: number;
  angle: number;
  auto: boolean;
}) {
  const [loaded, set] = useState<{ url: string; scene?: THREE.Group }>();
  useEffect(() => {
    let ignore = false,
      scene: THREE.Group | undefined;
    const dispose = (root: THREE.Group) =>
      root.traverse((o) => {
        if (o instanceof THREE.Mesh) {
          o.geometry.dispose();
          for (const m of [o.material].flat()) {
            m.map?.dispose();
            m.dispose();
          }
        }
      });
    new GLTFLoader().load(
      url,
      (g) => {
        if (ignore) {
          dispose(g.scene);
          return;
        }
        scene = g.scene;
        set({ url, scene });
      },
      undefined,
      () => {
        if (!ignore) set({ url });
      },
    );
    return () => {
      ignore = true;
      if (scene) dispose(scene);
    };
  }, [url]);
  if (loaded?.url !== url || !loaded.scene)
    return (
      <div className="grid place-items-center h-full text-ivory">
        {loaded?.url === url ? "模型暂时无法读取" : "正在布展…"}
      </div>
    );
  return (
    <Canvas
      camera={{ fov: 28 }}
      dpr={[1, 1.65]}
      gl={{ antialias: true, alpha: true }}
      frameloop={auto ? "always" : "demand"}
    >
      <hemisphereLight args={["#fffcf8", "#d1c1b3", 1.95]} />
      <directionalLight position={[-4, 5, 6]} intensity={1.65} />
      <directionalLight position={[4, 4, -6]} intensity={2.5} />
      <Display scene={loaded.scene} mode={mode} angle={angle} auto={auto} />
    </Canvas>
  );
}
