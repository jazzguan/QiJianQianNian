import * as T from "three";
import { GLTFLoader } from "./loaders/GLTFLoader.js";
const renderer = new T.WebGLRenderer({
  alpha: true,
  antialias: true,
  preserveDrawingBuffer: true,
});
renderer.setSize(1920, 1080);
const scene = new T.Scene(),
  camera = new T.OrthographicCamera(-4.8, 4.8, 2.7, -2.7, 0.1, 45);
const font = new FontFace("Book", "url(/serif.ttf)", { weight: "100 900" });
document.fonts.add(await font.load());
const gold = "#af8f56",
  green = "#173d39",
  red = "#a23d2d";
const smooth = (x) => (1 - Math.cos(Math.PI * Math.min(1, Math.max(0, x)))) / 2;
let seed = 3271;
const random = () =>
  (seed = (Math.imul(1664525, seed) + 1013904223) >>> 0) / 4294967296;
function canvas(w, h) {
  const c = document.createElement("canvas");
  c.width = w;
  c.height = h;
  return c.getContext("2d");
}
function grain(g, amount) {
  const im = g.getImageData(0, 0, g.canvas.width, g.canvas.height);
  for (let n = 0; n < im.data.length; n += 4) {
    const d = (random() - 0.5) * amount;
    for (let j = 0; j < 3; j++) im.data[n + j] += d;
  }
  g.putImageData(im, 0, 0);
}
function texture(g) {
  const map = new T.CanvasTexture(g.canvas);
  map.colorSpace = T.SRGBColorSpace;
  map.anisotropy = 4;
  return map;
}
function plane(w, h, z, color, map = null) {
  const mesh = new T.Mesh(
    new T.PlaneGeometry(w, h),
    new T.MeshBasicMaterial({ color, map, transparent: !!map }),
  );
  scene.add(mesh);
  mesh.position.z = z;
  return mesh;
}
function branch(g, x, y, scale) {
  g.save();
  g.translate(x, y);
  g.scale(scale, scale);
  g.lineWidth = 2;
  g.strokeStyle = "#476e65";
  g.fillStyle = "#47766c";
  const curve = (d) => g.stroke(new Path2D(d));
  curve(
    "M-160 157Q78 142 201 -62 Q242 -131 333 -120 M38 104Q167 3 117 -112 M197 -59Q213 -16 337 -45",
  );
  for (const [x, y, a] of [
    [-45, 140, -1.6],
    [26, 106, 0.19],
    [114, 15, -2.8],
    [99, 55, 0.1],
    [211, -83, -1.68],
    [285, -36, 0.68],
    [178, -31, -0.99],
    [139, -19, 2.94],
  ]) {
    g.save();
    g.translate(x, y);
    g.rotate(a);
    curve("M0 0Q43 -53 112 -25Q84 -25 71 -8Q31 24 0 0M0 0Q61 -23 98 -23");
    g.restore();
  }
  for (const [x, y, r] of [
    [116, -111, 1],
    [344, -127, 0.6],
    [342, -44, 0.36],
  ]) {
    g.save();
    g.translate(x, y);
    g.scale(r, r);
    for (let j = 0; j < 12; j++) {
      g.rotate(Math.PI / 6);
      curve(
        "M-4 2 Q-54 -86 -14 -91 Q-5 -100 0 -92 Q45 -100 7 3 M0 -6 Q-13 -47 -8 -69",
      );
    }
    g.beginPath();
    g.arc(0, 0, 15, 0, Math.PI * 2);
    g.fill();
    g.restore();
  }
  g.restore();
}
function paper(right, closing = false) {
  const g = canvas(1600, 1820);
  const grad = g.createLinearGradient(right ? 0 : 1600, 0, right ? 1600 : 0, 0);
  for (const [u, c] of [
    [0, "#ab9167"],
    [0.018, "#d8c6a7"],
    [0.085, "#f2ead6"],
    [0.36, "#fff9eb"],
    [0.88, "#fbf3de"],
    [1, "#e7dabe"],
  ])
    grad.addColorStop(u, c);
  g.fillStyle = grad;
  g.fillRect(0, 0, 1600, 1820);
  g.save();
  g.globalAlpha = 0.28;
  if (!right) branch(g, 960, 1463, 1.37);
  else branch(g, 1341, 1642, 0.92);
  g.restore();
  grain(g, 12);
  const text = (v, x, y, sz, col = green, weight = 650) => {
    g.font = weight + " " + sz + "px Book";
    g.fillStyle = col;
    g.fillText(v, x, y);
  };
  g.strokeStyle = gold;
  g.lineWidth = 2;
  g.strokeRect(96, 92, 1408, 1636);
  g.strokeRect(106, 102, 1388, 1616);
  g.fillStyle = gold;
  g.fillRect(168, 266, 1260, 2);
  text(right ? "瓷 器 图 录" : "中 国 古 瓷", 169, 213, 44);
  text(
    right ? "器 形 观 察" : "第 一 课",
    right ? 1165 : 1236,
    213,
    39,
    "#8b6a39",
  );
  if (!right) {
    text(closing ? "再翻开课本，" : "课本里的梅瓶，", 179, 664, 145);
    text(
      closing ? "你能指出丰肩吗？" : "能转过来看吗？",
      179,
      902,
      closing ? 135 : 145,
      red,
      850,
    );
    g.fillStyle = gold;
    g.fillRect(188, 1046, 216, 6);
    text(closing ? "顺着短颈往下看。" : "小口、短颈、丰肩。", 185, 1193, 60);
    text(
      closing ? "向两侧舒展开的，就是瓶肩。" : "一张正面照，只能看见一面。",
      185,
      1297,
      51,
      "#5e6559",
    );
    g.save();
    g.translate(212, 1465);
    g.rotate(-0.062);
    g.fillStyle = red;
    g.fillRect(0, 0, 130, 136);
    g.strokeStyle = "#fff0d6";
    g.strokeRect(6, 6, 118, 124);
    text("器见", 11, 61, 54, "#fff0d6");
    text("千年", 11, 117, 54, "#fff0d6");
    g.restore();
  } else {
    g.textAlign = "center";
    text("图 一　　青 花 梅 瓶", 800, 1650, 48);
    g.strokeStyle = "#cdb988";
    g.lineWidth = 2;
    g.beginPath();
    g.arc(800, 906, 585, 0, Math.PI * 2);
    g.stroke();
  }
  return texture(g);
}
const surface = canvas(2048, 2048);
const grad = surface.createRadialGradient(1010, 1050, 0, 980, 1050, 890);
grad.addColorStop(0, "#416862");
grad.addColorStop(0.54, "#1b403e");
grad.addColorStop(1, "#0a2527");
surface.fillStyle = grad;
surface.fillRect(0, 0, 2048, 2048);
surface.globalAlpha = 0.06;
surface.fillStyle = "#c3bda4";
for (let i = 0; i < 2048; i += 3) {
  surface.fillRect(i, 0, 1, 2048);
  surface.fillRect(0, i, 2048, 1);
}
surface.globalAlpha = 1;
grain(surface, 8);
plane(24, 24, -0.18, "white", texture(surface));
const ao = canvas(1536, 1024);
ao.shadowColor = "#000c";
ao.shadowBlur = 60;
ao.fillRect(124, 146, 1288, 732);
plane(9.6, 6.4, -0.167, "white", texture(ao)).position.set(
  0.045,
  -0.097,
  -0.167,
);
const cover = new T.Mesh(
  new T.BoxGeometry(8.18, 4.73, 0.065),
  new T.MeshBasicMaterial({ color: 0x8c5738 }),
);
cover.position.z = -0.126;
scene.add(cover);
plane(8.135, 4.7, -0.092, "#743622");
let left;
for (const side of [-1, 1]) {
  const layers = canvas(64, 96);
  for (let i = 0; i < 96; i++) {
    layers.fillStyle = "hsl(38,39%," + (57 + 31 * random()) + "%)";
    layers.fillRect(0, i, 64, 1);
  }
  const block = new T.Mesh(
    new T.BoxGeometry(4, 4.55, 0.117),
    new T.MeshBasicMaterial({ map: texture(layers) }),
  );
  scene.add(block);
  block.position.set(side * 2, 0, -0.026);
  const page = plane(4, 4.55, 0.033, "white", paper(side === 1));
  page.position.x = side * 2;
  if (side < 0) left = page;
  page.geometry = new T.PlaneGeometry(4, 4.55, 120, 1);
  const v = page.geometry.attributes.position;
  for (let i = 0; i < v.count; i++) {
    const u = 2 + side * v.getX(i);
    v.setZ(i, 0.13 * Math.sin(Math.PI * (u / 4) ** 0.44) * Math.exp(-u * 0.5));
  }
}
const ribbon = canvas(120, 520);
ribbon.fillStyle = "#933328";
ribbon.fill(new Path2D("M0 0H120V520L60 465L0 520Z"));
ribbon.fillStyle = "#b98d52";
ribbon.fillRect(8, 0, 2, 496);
ribbon.fillRect(110, 0, 2, 496);
plane(0.22, 0.84, 0.086, "white", texture(ribbon)).position.set(
  -1.28,
  -2.076,
  0.086,
);
const shade = canvas(512, 512),
  rad = shade.createRadialGradient(256, 256, 0, 256, 256, 256);
rad.addColorStop(0, "#1e1008e6");
rad.addColorStop(0.45, "#2818117d");
rad.addColorStop(1, "#33180400");
shade.fillStyle = rad;
shade.fillRect(0, 0, 512, 512);
const shadow = plane(1, 1, 0.135, "white", texture(shade));
shadow.material.depthWrite = false;
shadow.renderOrder = 3;
const vase = (await new GLTFLoader().loadAsync("/vase.glb")).scene;
const volume = new T.Box3().setFromObject(vase),
  scale = 2.93 / volume.getSize(new T.Vector3()).y;
vase.position.sub(volume.getCenter(new T.Vector3())).multiplyScalar(scale);
vase.scale.multiplyScalar(scale);
const object = new T.Group(),
  rotor = new T.Group();
scene.add(object);
object.add(rotor);
rotor.add(vase);
vase.traverse((mesh) => {
  if (!mesh.isMesh) return;
  const map = mesh.material.map;
  if (map) {
    map.anisotropy = 4;
    mesh.material = new T.MeshStandardMaterial({
      map,
      roughness: 0.39,
      metalness: 0.02,
      side: T.DoubleSide,
    });
  }
});
const ambient = new T.HemisphereLight(0xfffdf6, 0xd1cabc, 1.95);
ambient.position.set(0, 0, 2);
scene.add(ambient);
const key = new T.DirectionalLight(0xfff4e8, 1.85);
key.position.set(-4, -3, 6);
scene.add(key);
const rim = new T.DirectionalLight(0xffe4bd, 2.4);
rim.position.set(5, 4, 4);
scene.add(rim);
window.paintBook = (f, galleryFrame = 0) => {
  const pass = f;
  if (pass === 534) {
    left.material.map = paper(false, true);
    f = 0;
  }
  if (pass === 535 || pass === 536) f = 533;
  const read = smooth(f / 204),
    lift = smooth((f - 152) / 178),
    turn = smooth((f - 202) / 331);
  const tilt = (lift * Math.PI) / 2;
  const view = tilt * 0.81 - 0.1 * smooth((f - 330) / 163);
  const s = new T.Vector3(
    0.04 + 0.15 * lift,
    0,
    1.427 * lift + 0.2 * Math.sin(lift * Math.PI),
  );
  camera.up.set(0, Math.cos(view), Math.sin(view));
  camera.position.set(0, -12 * Math.sin(view), 12 * Math.cos(view)).add(s);
  camera.lookAt(s);
  camera.zoom = 0.996 + 0.066 * read + 0.235 * lift + 0.024 * turn;
  camera.updateProjectionMatrix();
  // Leave the printed outline clear of the curved page near the binding.
  const pageHeight = 0.089 + 0.092 * (1 - smooth((f - 170) / 72));
  object.position.set(
    2 - 0.34 * lift,
    -0.015 + 0.065 * lift,
    pageHeight + 1.466 * Math.sin(tilt) + 0.19 * Math.sin(lift * Math.PI),
  );
  object.rotation.x = tilt;
  // Ease the book's final pose into a steady turn while the arch settles.
  const progress = galleryFrame < 48 ? galleryFrame ** 2 / 96 : galleryFrame - 24;
  rotor.rotation.y = -0.57 + 1.92 * turn + progress * 0.009;
  key.intensity = 1.04 + 0.74 * lift;
  rim.intensity = 0.63 + 1.72 * lift;
  object.scale.z = 0.002 + 0.998 * lift;
  shadow.position.x = object.position.x + 0.18 * lift;
  shadow.position.y = -0.05 + 0.23 * lift;
  shadow.position.z = 0.135 - 0.027 * smooth((f - 257) / 68);
  shadow.scale.set(2.7 - 0.66 * lift, 4.53 - 3.34 * lift, 1);
  shadow.material.opacity = lift * 0.79;
  if (pass === 535) {
    object.visible = false;
    shadow.visible = false;
  }
  if (pass === 536)
    scene.children.forEach((o) => (o.visible = o.isLight || o === object));
  renderer.render(scene, camera);
  const data = renderer.domElement.toDataURL(
    pass === 536 ? "image/png" : "image/jpeg",
    0.97,
  );
  scene.children.forEach((o) => (o.visible = true));
  return data;
};
