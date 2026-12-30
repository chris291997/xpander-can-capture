// 3D Xpander for the dashboard's car card (three.js).
// The model (xpander.glb) faces +Z, is 4.595 m long and has wheel pivots wheel_FL/FR/RL/RR.
// Its doors are not separate parts: at load they are cut out of the body along the door seams
// (measured on the model's side view), hinged at their front edge, and swung open with a red blink.
// Drag sideways to turn the view.
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';

export async function start(canvas, card){
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  const scene = new THREE.Scene();
  scene.environment = new THREE.PMREMGenerator(renderer).fromScene(new RoomEnvironment(), 0.04).texture;
  scene.add(new THREE.HemisphereLight(0xdde8ff, 0x1a1f26, 0.6));
  const sun = new THREE.DirectionalLight(0xffffff, 1.6); sun.position.set(-4, 8, -3); scene.add(sun);

  const gltf = await new GLTFLoader().loadAsync('/web/xpander.glb');
  const car = gltf.scene; scene.add(car);
  const box = new THREE.Box3().setFromObject(car), size = box.getSize(new THREE.Vector3()), mid = box.getCenter(new THREE.Vector3());
  const W = size.x / 2, floor = box.min.y;

  // paint: deep black-green metallic with a clear coat (the model's own olive looks dusty)
  const paint = new THREE.MeshPhysicalMaterial({ name: 'paint', color: new THREE.Color().setRGB(0.008, 0.022, 0.014),
    metalness: 0.6, roughness: 0.28, clearcoat: 1, clearcoatRoughness: 0.04 });
  car.traverse(o => { if (o.isMesh && (o.material.name || '').startsWith('body')) o.material = paint; });

  // soft shadow under the car
  const sh = document.createElement('canvas'); sh.width = sh.height = 128;
  const g = sh.getContext('2d'), grd = g.createRadialGradient(64, 64, 8, 64, 64, 64);
  grd.addColorStop(0, 'rgba(0,0,0,.75)'); grd.addColorStop(1, 'rgba(0,0,0,0)'); g.fillStyle = grd; g.fillRect(0, 0, 128, 128);
  const shadow = new THREE.Mesh(new THREE.PlaneGeometry(size.x * 1.6, size.z * 1.25),
    new THREE.MeshBasicMaterial({ map: new THREE.CanvasTexture(sh), transparent: true, depthWrite: false }));
  shadow.rotation.x = -Math.PI / 2; shadow.position.set(mid.x, floor + 0.005, mid.z); scene.add(shadow);

  // wheels
  const wheels = ['wheel_FL', 'wheel_FR', 'wheel_RL', 'wheel_RR'].map(n => car.getObjectByName(n)).filter(Boolean);
  const wz = n => car.getObjectByName(n)?.position.z;
  const front = wz('wheel_FL') ?? mid.z + size.z * 0.3, rear = wz('wheel_RL') ?? mid.z - size.z * 0.3;
  const radius = wheels[0] ? new THREE.Box3().setFromObject(wheels[0]).getSize(new THREE.Vector3()).y / 2 : 0.33;

  // lamps: the model's lamp materials glow with the lights / brake
  const lamps = [], tails = [];
  car.traverse(o => {
    if (!o.isMesh) return;
    const n = (o.material.name || '').toLowerCase();
    if (n.startsWith('lampu_merah')) tails.push(o.material);
    else if (n.startsWith('lampu')) lamps.push(o.material);
  });

  // doors: cut out of the body along the seams, side profile (z, y) in metres, hinge at the front edge
  const SEAMS = {
    front: { hinge: 0.97, poly: [[1.03, 0.37], [-0.13, 0.37], [-0.15, 1.1], [-0.17, 1.6], [0.76, 1.35], [0.82, 1.12], [1.0, 0.95]] },
    rear: { hinge: -0.15, poly: [[-0.13, 0.37], [-0.88, 0.37], [-1.21, 1.22], [-1.21, 1.30], [-1.10, 1.6], [-0.17, 1.6], [-0.15, 1.1]] },
  };
  const inside = (poly, z, y) => {
    let hit = false;
    for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
      const [zi, yi] = poly[i], [zj, yj] = poly[j];
      if ((yi > y) !== (yj > y) && z < (zj - zi) * (y - yi) / (yj - yi) + zi) hit = !hit;
    }
    return hit;
  };
  // the seam lines as planes n·p = c (world space), used to split triangles so the cut edge is clean
  const seamPlanes = poly => poly.map((pa, i) => {
    const pb = poly[(i + 1) % poly.length], dz = pb[0] - pa[0], dy = pb[1] - pa[1];
    return { n: new THREE.Vector3(0, dz, -dy), c: dz * pa[1] - dy * pa[0] };
  });
  const inner = new THREE.MeshStandardMaterial({ color: 0x23262b, roughness: 0.85, side: THREE.BackSide });
  const wheelParts = new Set();
  for (const w of wheels) w.traverse(o => wheelParts.add(o));
  const parts = [];
  car.traverse(o => { if (o.isMesh && !wheelParts.has(o)) parts.push(o); });
  car.updateMatrixWorld(true);

  function cutDoor(side, seam){
    const zs = seam.poly.map(q => q[0]), ys = seam.poly.map(q => q[1]);
    const onSide = c => Math.sign(c.x - mid.x) === side && Math.abs(c.x - mid.x) > 0.45;
    return cut({
      near: c => onSide(c) && c.z > Math.min(...zs) - 0.3 && c.z < Math.max(...zs) + 0.3 && c.y > Math.min(...ys) - 0.3 && c.y < Math.max(...ys) + 0.3,
      planes: seamPlanes(seam.poly),
      test: c => onSide(c) && inside(seam.poly, c.z, c.y),
      at: new THREE.Vector3(mid.x + side * (W - 0.12), 0, seam.hinge), side,
    });
  }

  // move the triangles inside a region out of the body onto a pivot; triangles near the region
  // are first split along its edge planes, so the cut follows the seam and not the mesh
  function cut({ near, planes, test, at, side }){
    const pivot = new THREE.Group();
    pivot.position.copy(at); car.add(pivot);
    const mats = [];
    for (const o of parts) {
      const geo = o.geometry.index ? o.geometry.toNonIndexed() : o.geometry;
      const names = Object.keys(geo.attributes), sizes = names.map(n => geo.attributes[n].itemSize);
      const offs = sizes.map((_, j) => sizes.slice(0, j).reduce((x, y) => x + y, 0));
      const stride = sizes.reduce((x, y) => x + y, 0), pi = names.indexOf('position'), count = geo.attributes.position.count;
      const vert = i => { const v = new Float32Array(stride);
        names.forEach((n, j) => { const arr = geo.attributes[n].array; for (let q = 0; q < sizes[j]; q++) v[offs[j] + q] = arr[i * sizes[j] + q]; }); return v; };
      const world = v => new THREE.Vector3(v[offs[pi]], v[offs[pi] + 1], v[offs[pi] + 2]).applyMatrix4(o.matrixWorld);
      const lerp = (a, b, t) => { const v = new Float32Array(stride); for (let k = 0; k < stride; k++) v[k] = a[k] + (b[k] - a[k]) * t; return v; };
      const centre = tri => world(tri[0]).add(world(tri[1])).add(world(tri[2])).divideScalar(3);
      const keep = [], take = [];
      for (let i = 0; i < count; i += 3) {
        let tris = [[vert(i), vert(i + 1), vert(i + 2)]];
        if (near(centre(tris[0]))) {
          for (const pl of planes) {
            const next = [];
            for (const tri of tris) {
              const d = tri.map(v => pl.n.dot(world(v)) - pl.c), sg = d.map(x => x >= 0);
              if (sg[0] === sg[1] && sg[1] === sg[2]) { next.push(tri); continue; }
              const l = sg[0] !== sg[1] && sg[0] !== sg[2] ? 0 : sg[1] !== sg[0] && sg[1] !== sg[2] ? 1 : 2;
              const L = tri[l], V1 = tri[(l + 1) % 3], V2 = tri[(l + 2) % 3];
              const dL = d[l], d1 = d[(l + 1) % 3], d2 = d[(l + 2) % 3];
              const I1 = lerp(L, V1, dL / (dL - d1)), I2 = lerp(L, V2, dL / (dL - d2));
              next.push([L, I1, I2], [I1, V1, V2], [I1, V2, I2]);
            }
            tris = next;
          }
        }
        for (const tri of tris) (test(centre(tri)) ? take : keep).push(tri);
      }
      if (!take.length) continue;
      const build = list => {
        const g2 = new THREE.BufferGeometry();
        names.forEach((n, j) => {
          const out = new Float32Array(list.length * 3 * sizes[j]); let k = 0;
          for (const tri of list) for (const v of tri) for (let q = 0; q < sizes[j]; q++) out[k++] = v[offs[j] + q];
          g2.setAttribute(n, new THREE.BufferAttribute(out, sizes[j], geo.attributes[n].normalized));
        });
        return g2;
      };
      o.geometry = build(keep);
      const mat = o.material.clone(); mats.push(mat);
      const piece = new THREE.Mesh(build(take), mat);
      piece.applyMatrix4(o.matrixWorld); pivot.attach(piece);
      const back = new THREE.Mesh(piece.geometry, inner); back.applyMatrix4(piece.matrix); pivot.add(back);
    }
    return { pivot, mats, side, open: 0 };
  }

  // the tailgate: the back of the car between the tail lamps, above the bumper (blinks only)
  const TG_X = 0.6, TG_Y = floor + 0.78;
  const tailgate = cut({
    near: c => c.z < box.min.z + 0.6,
    planes: [{ n: new THREE.Vector3(1, 0, 0), c: mid.x + TG_X }, { n: new THREE.Vector3(1, 0, 0), c: mid.x - TG_X },
             { n: new THREE.Vector3(0, 1, 0), c: TG_Y }],
    test: c => c.z < box.min.z + 0.42 && c.y > TG_Y && Math.abs(c.x - mid.x) < TG_X,
    at: new THREE.Vector3(mid.x, floor + 1.7, box.min.z), side: 0,
  });

  const doors = {
    driver: [cutDoor(+1, SEAMS.front)],        // left-hand drive (PH): driver on the left = +X when facing +Z
    passenger: [cutDoor(-1, SEAMS.front)],
    rear: [cutDoor(+1, SEAMS.rear), cutDoor(-1, SEAMS.rear), tailgate],
  };

  // the cabin behind the door openings: dark trim and seats
  const trim = new THREE.MeshStandardMaterial({ color: 0x15171a, roughness: 0.95 });
  const seat = new THREE.MeshStandardMaterial({ color: 0x2b2e33, roughness: 0.8 });
  const block = (m, w, h, d, x, y, z) => { const b = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), m); b.position.set(mid.x + x, y, z); car.add(b); };
  block(trim, 1.3, 0.9, 2.3, 0, 0.95, -0.25);
  for (const x of [0.42, -0.42]) { block(seat, 0.5, 0.14, 0.5, x, 0.72, 0.15); block(seat, 0.5, 0.62, 0.12, x, 1.06, -0.12); }
  block(seat, 1.35, 0.14, 0.5, 0, 0.72, -0.72); block(seat, 1.35, 0.58, 0.12, 0, 1.04, -0.98);

  // amber turn lamps at the four corners
  const amber = new THREE.MeshBasicMaterial({ color: 0xffa21a, transparent: true, opacity: 0 });
  const blink = { left: [], right: [] };
  for (const [side, key] of [[+1, 'left'], [-1, 'right']]) {
    for (const z of [box.max.z - 0.25, box.min.z + 0.15]) {
      const s = new THREE.Mesh(new THREE.SphereGeometry(0.11, 12, 8), amber.clone());
      s.position.set(mid.x + side * (W - 0.12), floor + size.y * (z > mid.z ? 0.45 : 0.6), z); scene.add(s); blink[key].push(s);
    }
  }

  // camera: high behind the car, so both sides and the tailgate show
  const cam = new THREE.PerspectiveCamera(30, 2, 0.1, 100);
  // yaw = angle around the car; PI = straight behind, PI - x = behind on the driver's (left) side
  const VIEW = { normal: Math.PI - 0.55, driver: 0.95, passenger: -0.95, rear: Math.PI - 0.75 };
  let yaw = VIEW.normal, aim = VIEW.normal, manual = false;
  function placeCamera(){
    const d = 6.6;
    cam.position.set(mid.x + Math.sin(yaw) * d, floor + 3.3, mid.z + Math.cos(yaw) * d);
    cam.lookAt(mid.x, floor + size.y * 0.38, mid.z);
  }
  placeCamera();

  let dragX = null;
  canvas.addEventListener('pointerdown', e => { dragX = e.clientX; manual = true; canvas.setPointerCapture(e.pointerId); });
  canvas.addEventListener('pointermove', e => { if (dragX === null) return; yaw -= (e.clientX - dragX) * 0.012; dragX = e.clientX; placeCamera(); dirty = true; });
  canvas.addEventListener('pointerup', () => { dragX = null; });
  canvas.style.touchAction = 'pan-y';

  function resize(){
    const w = card.clientWidth, h = card.clientHeight;
    if (!w || !h) return;
    renderer.setSize(w, h, false); cam.aspect = w / h; cam.updateProjectionMatrix(); dirty = true;
  }
  new ResizeObserver(resize).observe(card);

  let S = {}, dirty = true, last = performance.now();
  function frame(now){
    const dt = Math.min(0.1, (now - last) / 1000); last = now;
    const v = (S.speed_kmh || 0) / 3.6 * (S.gear === 'R' ? -1 : 1);
    if (Math.abs(v) > 0.05) { for (const w of wheels) w.rotation.x += v * dt / radius; dirty = true; }
    const blinkOn = Math.floor(now / 350) % 2 === 0;
    const L = S.turn_left || S.hazard, R = S.turn_right || S.hazard;
    for (const s of blink.left) s.material.opacity = L && blinkOn ? 1 : 0;
    for (const s of blink.right) s.material.opacity = R && blinkOn ? 1 : 0;
    // open doors swing out over ~0.6 s and blink red; the rear signal can't tell which rear door
    // (or the tailgate), so the rear doors only blink, they don't swing
    const redOn = Math.floor(now / 400) % 2 === 0;
    let moving = false;
    for (const [k, list] of Object.entries(doors)) {
      const isOpen = !!(k === 'driver' ? S.door_driver : k === 'passenger' ? S.door_passenger : S.door_rear);
      for (const d of list) {
        const goal = isOpen && k !== 'rear' ? 1 : 0;
        if (d.open !== goal) {
          d.open = goal > d.open ? Math.min(1, d.open + dt / 0.6) : Math.max(0, d.open - dt / 0.6);
          const e = d.open * d.open * (3 - 2 * d.open);
          d.pivot.rotation.y = -d.side * e * 1.0;   // about 57 degrees open
          moving = true;
        }
        for (const m of d.mats) { m.emissive?.set(isOpen && redOn ? 0xff1a1a : 0x000000); m.emissiveIntensity = isOpen && redOn ? 0.6 : 0; }
      }
    }
    if (moving) dirty = true;
    if (!manual && Math.abs(aim - yaw) > 0.002) { yaw += (aim - yaw) * Math.min(1, dt * 4); placeCamera(); dirty = true; }
    if (L || R || S.door_driver || S.door_passenger || S.door_rear) dirty = true;
    if (dirty) { renderer.render(scene, cam); dirty = false; }
    requestAnimationFrame(frame);
  }

  card.classList.remove('no3d');
  resize();
  requestAnimationFrame(frame);

  return {
    update(values){
      // swing the view to an open door; dragging takes over until the doors change again
      const want = values.door_driver ? VIEW.driver : values.door_passenger ? VIEW.passenger : values.door_rear ? VIEW.rear : VIEW.normal;
      if (want !== aim) { aim = want; manual = false; }
      S = values;
      const lit = !!values.lights;
      for (const m of lamps) { m.emissive?.set(lit ? 0xfff4d6 : 0x000000); if (m.emissiveIntensity !== undefined) m.emissiveIntensity = lit ? 1.2 : 0; }
      const tail = values.brake ? 2.5 : lit ? 0.7 : 0;
      for (const m of tails) { m.emissive?.set(tail ? 0xff1a1a : 0x000000); if (m.emissiveIntensity !== undefined) m.emissiveIntensity = tail; }
      dirty = true;
    },
  };
}
