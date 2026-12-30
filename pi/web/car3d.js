// 3D Xpander for the dashboard's car card (three.js).
// The model (xpander.glb) faces +Z, is 4.595 m long and has wheel pivots wheel_FL/FR/RL/RR.
// Its doors are not separate parts, so an open door is shown as a red glowing panel on that side.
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

  // red panels for open doors (the model's doors don't move)
  const red = () => new THREE.MeshBasicMaterial({ color: 0xff3b3f, transparent: true, opacity: 0, depthWrite: false, side: THREE.DoubleSide });
  const pillar = (front + rear) / 2 + 0.2;
  const yLo = floor + 0.42, yHi = floor + size.y * 0.72;
  function sidePanel(side, z0, z1){
    const m = new THREE.Mesh(new THREE.PlaneGeometry(Math.abs(z1 - z0), yHi - yLo), red());
    m.rotation.y = Math.PI / 2; m.position.set(mid.x + side * (W + 0.03), (yLo + yHi) / 2, (z0 + z1) / 2);
    scene.add(m); return m;
  }
  const doors = {
    driver: [sidePanel(+1, front - radius * 1.3, pillar)],      // left-hand drive (PH): driver on the left = +X when facing +Z
    passenger: [sidePanel(-1, front - radius * 1.3, pillar)],
    rear: [sidePanel(+1, pillar, rear + radius * 1.3), sidePanel(-1, pillar, rear + radius * 1.3)],
  };
  const tg = new THREE.Mesh(new THREE.PlaneGeometry(size.x * 0.72, size.y * 0.55), red());
  tg.position.set(mid.x, floor + size.y * 0.55, box.min.z - 0.03); scene.add(tg); doors.rear.push(tg);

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
  const VIEW = { normal: Math.PI - 0.55, driver: Math.PI - 0.95, passenger: Math.PI + 0.95, rear: Math.PI - 0.25 };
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
    const pulse = 0.45 + 0.25 * Math.sin(now / 180);
    for (const [k, list] of Object.entries(doors)) {
      const open = k === 'driver' ? S.door_driver : k === 'passenger' ? S.door_passenger : S.door_rear;
      for (const m of list) m.material.opacity = open ? pulse : 0;
    }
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
