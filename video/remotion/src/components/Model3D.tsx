import React, {Suspense, useMemo} from 'react';
import {ThreeCanvas} from '@remotion/three';
import {useGLTF} from '@react-three/drei';
import {useCurrentFrame, staticFile} from 'remotion';
import * as THREE from 'three';

const GOLD = '#E3C766';

type ModelProps = {src: string; speed: number; tilt: number; fit: number; reveal: number; wire: number; ring: boolean};

const PorcelainModel: React.FC<ModelProps> = ({src, speed, tilt, fit, reveal, wire, ring}) => {
  const frame = useCurrentFrame();
  const {scene} = useGLTF(staticFile(src));
  const {k, c, h, r} = useMemo(() => {
    const box = new THREE.Box3().setFromObject(scene);
    const size = new THREE.Vector3();
    const center = new THREE.Vector3();
    box.getSize(size);
    box.getCenter(center);
    const maxDim = Math.max(size.x, size.y, size.z) || 1;
    return {k: fit / maxDim, c: center, h: size.y * (fit / maxDim), r: Math.max(size.x, size.z) * (fit / maxDim) / 2};
  }, [scene, fit]);

  // 实体材质：按 reveal 控制不透明度（成型进度）
  useMemo(() => {
    scene.traverse((o) => {
      const m = (o as THREE.Mesh).material as THREE.Material | THREE.Material[] | undefined;
      if (!m) return;
      const mats = Array.isArray(m) ? m : [m];
      mats.forEach((mat) => {
        mat.transparent = true;
        mat.opacity = reveal;
        mat.depthWrite = reveal > 0.5;
        mat.needsUpdate = true;
      });
    });
  }, [scene, reveal]);

  // 线框副本：三角面按 3 取 1 抽稀后再以线框材质绘制（保留原网格变换），随 reveal 淡出
  const wireScene = useMemo(() => {
    const clone = scene.clone(true);
    const keep = 10;
    clone.traverse((o) => {
      const m = o as THREE.Mesh;
      if (!m.isMesh) return;
      const src = m.geometry.index ? m.geometry.toNonIndexed() : m.geometry;
      const pos = src.attributes.position.array as Float32Array;
      const tris = Math.floor(pos.length / 9);
      const out = new Float32Array(Math.ceil(tris / keep) * 9);
      let j = 0;
      for (let i = 0; i < tris; i++) if (i % keep === 0) { out.set(pos.subarray(i * 9, i * 9 + 9), j); j += 9; }
      const g = new THREE.BufferGeometry();
      g.setAttribute('position', new THREE.BufferAttribute(out, 3));
      m.geometry = g;
      m.material = new THREE.MeshBasicMaterial({wireframe: true, color: GOLD, transparent: true, opacity: 1, depthWrite: false});
    });
    return clone;
  }, [scene]);
  useMemo(() => {
    wireScene.traverse((o) => {
      if ((o as THREE.Mesh).isMesh) ((o as THREE.Mesh).material as THREE.MeshBasicMaterial).opacity = wire;
    });
  }, [wireScene, wire]);

  const ringY = -h / 2 + reveal * h;
  const ringOn = ring && reveal > 0.001 && reveal < 0.999;

  return (
    <>
      <group rotation={[tilt, frame * speed, 0]}>
        <group scale={k} position={[-c.x * k, -c.y * k, -c.z * k]}>
          {reveal > 0.001 && <primitive object={scene} />}
          {wire > 0.001 && <primitive object={wireScene} />}
        </group>
      </group>
      {ringOn && (
        <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, ringY, 0]}>
          <ringGeometry args={[r * 1.02, r * 1.1, 96]} />
          <meshBasicMaterial color={GOLD} transparent opacity={0.9} side={THREE.DoubleSide} />
        </mesh>
      )}
      {ringOn && (
        <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, ringY - 0.004, 0]}>
          <ringGeometry args={[r * 0.9, r * 1.35, 96]} />
          <meshBasicMaterial color={GOLD} transparent opacity={0.18} side={THREE.DoubleSide} />
        </mesh>
      )}
    </>
  );
};

export const ModelView: React.FC<{
  src: string;
  width: number;
  height: number;
  speed?: number;
  tilt?: number;
  zoom?: number;
  fit?: number;
  reveal?: number;
  wire?: number;
  ring?: boolean;
}> = ({src, width, height, speed = 0.012, tilt = 0.04, zoom = 5, fit = 2.5, reveal = 1, wire = 0, ring = false}) => {
  return (
    <ThreeCanvas
      width={width}
      height={height}
      camera={{position: [0, 0.12, zoom], fov: 32}}
      gl={{antialias: true, alpha: true}}
      style={{background: 'transparent'}}
    >
      <ambientLight intensity={0.8} />
      <directionalLight position={[4, 5, 6]} intensity={1.5} />
      <directionalLight position={[-4, 2, -3]} intensity={0.55} color="#7FA8A0" />
      <directionalLight position={[0, -3, 2]} intensity={0.25} color="#C9A227" />
      <Suspense fallback={null}>
        <PorcelainModel src={src} speed={speed} tilt={tilt} fit={fit} reveal={reveal} wire={wire} ring={ring} />
      </Suspense>
    </ThreeCanvas>
  );
};
