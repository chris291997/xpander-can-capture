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
  scene.add(new THREE.HemisphereLight(0xdde8ff, 0x1a1f26, 0.45));
  const sun = new THREE.DirectionalLight(0xffffff, 0.7); sun.position.set(-4, 8, -3); scene.add(sun);
  // a soft light from the viewer, so the side you look at shows its shape (the paint has no shine to catch it)
  const fill = new THREE.DirectionalLight(0xffffff, 1.1); scene.add(fill);

  const gltf = await new GLTFLoader().loadAsync('/web/xpander.glb');
  const car = gltf.scene; scene.add(car);
  const box = new THREE.Box3().setFromObject(car), size = box.getSize(new THREE.Vector3()), mid = box.getCenter(new THREE.Vector3());
  const W = size.x / 2, floor = box.min.y;

  // paint: the model's own green bronze, darker, fully metallic. A metal tints its reflections with
  // its own colour, so the shine is bronze; a non-metal paint reflects white at low angles (a white haze)
  const PAINT_SHADE = 0.1;
  car.traverse(o => {
    if (!o.isMesh || !(o.material.name || '').startsWith('body')) return;
    o.material = new THREE.MeshStandardMaterial({ name: o.material.name, color: o.material.color.clone().multiplyScalar(PAINT_SHADE),
      metalness: 0.9, roughness: 0.6, envMapIntensity: 0.3 });
  });
  // glass and chrome reflected the studio lights as white patches: keep every reflection dim
  // (the lamps keep their own white, they are lamps)
  car.traverse(o => {
    if (!o.isMesh) return;
    const n = o.material.name || '';
    if (n.startsWith('body') || n.startsWith('lampu')) return;
    if (n.startsWith('ban')) {   // tyres: black rubber, no shine
      o.material = new THREE.MeshLambertMaterial({ name: n, color: 0x0b0b0c });
      return;
    }
    if (n.startsWith('metal')) o.material.color.multiplyScalar(0.12);   // chrome handles and trim: no white glare
    if (n.startsWith('Material.023')) o.material.color.setScalar(0.12); // mirror glass faces: dark, not white
    // the model sets every material's index of refraction to 1000, which turns every surface into a
    // mirror at an angle (the white gloss); 1.5 is glass/plastic/paint
    if (o.material.isMeshPhysicalMaterial) { o.material.ior = 1.5; o.material.specularIntensity = 0.5; }
    o.material.envMapIntensity = 0.1;
    o.material.roughness = Math.max(o.material.roughness, 0.6);
    if (o.material.metalness > 0.3) o.material.metalness = 0.3;
  });

  // soft shadow under the car
  const sh = document.createElement('canvas'); sh.width = sh.height = 128;
  const g = sh.getContext('2d'), grd = g.createRadialGradient(64, 64, 8, 64, 64, 64);
  grd.addColorStop(0, 'rgba(0,0,0,.75)'); grd.addColorStop(1, 'rgba(0,0,0,0)'); g.fillStyle = grd; g.fillRect(0, 0, 128, 128);
  const shadow = new THREE.Mesh(new THREE.PlaneGeometry(size.x * 1.6, size.z * 1.25),
    new THREE.MeshBasicMaterial({ map: new THREE.CanvasTexture(sh), transparent: true, depthWrite: false }));
  shadow.rotation.x = -Math.PI / 2; shadow.position.set(mid.x, floor + 0.005, mid.z); scene.add(shadow);

  // showroom: matte black backdrop and a round turntable under the car. The view circles the car, so car
  // and turntable turn together against the black.
  scene.background = new THREE.Color(0x0a0a0b);
  // the turntable: a low disc of dark satin metal like the car's own finish, a fine brushed-ring top, a
  // narrow bevel that catches the light, and one thin soft-blue line at the edge. Just wide enough for the
  // car's corners, so car and disc read as one object.
  const R = Math.hypot(size.x, size.z) / 2 * 1.06;
  const table = new THREE.Group(); table.position.set(mid.x, floor, mid.z); scene.add(table);
  {
    const tc = document.createElement('canvas'); tc.width = tc.height = 1024;
    const g = tc.getContext('2d'), C = 512;
    g.fillStyle = '#5a5f66'; g.fillRect(0, 0, 1024, 1024);
    for (let r = 4; r < C; r += 3) {              // fine brushed rings
      const v = 80 + Math.round(18 * Math.sin(r * 12.9898) * Math.sin(r * 0.37));
      g.strokeStyle = `rgb(${v},${v + 4},${v + 10})`; g.lineWidth = 2; g.beginPath(); g.arc(C, C, r, 0, Math.PI * 2); g.stroke();
    }
    g.strokeStyle = 'rgba(0,0,0,0.55)'; g.lineWidth = 5;   // one shallow groove, inset from the edge
    g.beginPath(); g.arc(C, C, C * 0.9, 0, Math.PI * 2); g.stroke();
    const topTex = new THREE.CanvasTexture(tc); topTex.colorSpace = THREE.SRGBColorSpace;
    topTex.anisotropy = renderer.capabilities.getMaxAnisotropy();
    const satin = { color: 0x14171b, roughness: 0.62, metalness: 0.55, envMapIntensity: 0.08 };
    const top = new THREE.Mesh(new THREE.CircleGeometry(R, 128), new THREE.MeshLambertMaterial({ color: 0x5a626c, map: topTex }));   // matte: no studio reflections
    top.rotation.x = -Math.PI / 2; top.position.y = 0.001; table.add(top);
    const bevel = new THREE.Mesh(new THREE.CylinderGeometry(R, R * 1.025, 0.05, 128, 1, true),
      new THREE.MeshStandardMaterial({ color: 0x3a3f46, roughness: 0.3, metalness: 0.9, envMapIntensity: 0.6 }));
    bevel.position.y = -0.024; table.add(bevel);
    const side = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.025, R * 1.025, 0.1, 128, 1, true),
      new THREE.MeshStandardMaterial({ color: 0x0d0f12, roughness: 0.7, metalness: 0.5 }));
    side.position.y = -0.1; table.add(side);
    const line = new THREE.Mesh(new THREE.TorusGeometry(R * 1.027, 0.006, 6, 192), new THREE.MeshBasicMaterial({ color: 0x2b9cc0, toneMapped: false }));
    line.rotation.x = Math.PI / 2; line.position.y = -0.05; table.add(line);
  }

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
    // traced on the model's side view: the front door's top follows the curved window frame up the A-pillar
    front: { hinge: 1.0, mirror: true, poly: [[1.06, 0.37], [-0.1, 0.37], [-0.105, 1.0], [-0.13, 1.195], [-0.18, 1.672], [0.07, 1.65],
      [0.225, 1.622], [0.40, 1.538], [0.57, 1.478], [1.0, 1.285], [1.035, 1.245], [1.05, 1.1], [1.07, 0.86]] },
    rear: { hinge: -0.12, poly: [[-0.1, 0.37], [-0.88, 0.37], [-1.21, 1.22], [-1.21, 1.30], [-1.10, 1.665], [-0.18, 1.672],
      [-0.13, 1.195], [-0.105, 1.0]] },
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
  const inner = new THREE.MeshStandardMaterial({ color: 0x3a3e44, roughness: 0.6, side: THREE.BackSide });
  const wheelParts = new Set();
  for (const w of wheels) w.traverse(o => wheelParts.add(o));
  const parts = [];
  car.traverse(o => { if (o.isMesh && !wheelParts.has(o)) parts.push(o); });
  car.updateMatrixWorld(true);

  // the side mirror sits on the front door (its faces point every way, so it is taken by its box)
  const MIRROR = { z0: 0.62, z1: 0.96, y0: 1.0, y1: 1.37, x: 0.84 };
  function cutDoor(side, seam){
    const mirror = seam.mirror ? c => Math.sign(c.x - mid.x) === side && Math.abs(c.x - mid.x) > MIRROR.x
      && c.z > MIRROR.z0 && c.z < MIRROR.z1 && c.y > MIRROR.y0 && c.y < MIRROR.y1 : () => false;
    const zs = seam.poly.map(q => q[0]), ys = seam.poly.map(q => q[1]);
    const onSide = c => Math.sign(c.x - mid.x) === side && Math.abs(c.x - mid.x) > 0.3;
    return cut({
      near: c => onSide(c) && c.z > Math.min(...zs) - 0.3 && c.z < Math.max(...zs) + 0.3 && c.y > Math.min(...ys) - 0.3 && c.y < Math.max(...ys) + 0.3,
      planes: seamPlanes(seam.poly),
      // skin and glass face sideways; the sill floor under the door faces up or down and stays
      test: (c, n) => (onSide(c) && inside(seam.poly, c.z, c.y) && Math.abs(n.x) > 0.3) || mirror(c),
      at: new THREE.Vector3(mid.x + side * (W - 0.12), 0, seam.hinge), side,
    });
  }

  // move the triangles inside a region out of the body onto a pivot; triangles near the region
  // are first split along its edge planes, so the cut follows the seam and not the mesh
  function cut({ near, planes, test, at, side }){
    const pivot = new THREE.Group();
    pivot.position.copy(at); car.add(pivot);
    const mats = [], innerMat = inner.clone();   // the door's inside blinks too, so it has its own copy
    mats.push(innerMat);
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
      const facing = tri => { const a = world(tri[0]), b = world(tri[1]), c = world(tri[2]);
        return b.sub(a).cross(c.sub(a)).normalize(); };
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
        for (const tri of tris) (test(centre(tri), facing(tri)) ? take : keep).push(tri);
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
      mat.side = THREE.FrontSide;   // the model's paint is two-sided: the inside of the door gets its own panel
      const piece = new THREE.Mesh(build(take), mat);
      piece.applyMatrix4(o.matrixWorld); pivot.attach(piece);
      const back = new THREE.Mesh(piece.geometry, innerMat); back.applyMatrix4(piece.matrix); pivot.add(back);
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

  // ---- lights: glows at the real lamp positions (measured on the model's front and rear views) and
  // beams for low / high / fog / reverse. +X is the car's left (driver side, left-hand drive).
  const glowTex = (() => {
    const c = document.createElement('canvas'); c.width = c.height = 64;
    const g2 = c.getContext('2d'), gr = g2.createRadialGradient(32, 32, 0, 32, 32, 32);
    gr.addColorStop(0, 'rgba(255,255,255,1)'); gr.addColorStop(0.25, 'rgba(255,255,255,.7)'); gr.addColorStop(1, 'rgba(255,255,255,0)');
    g2.fillStyle = gr; g2.fillRect(0, 0, 64, 64); return new THREE.CanvasTexture(c);
  })();
  function glow(color, size, x, y, z, parent = car){
    const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTex, color, transparent: true, opacity: 0,
      blending: THREE.AdditiveBlending, depthWrite: false }));
    s.scale.setScalar(size); s.position.set(mid.x + x, y, z);
    if (parent === car) car.add(s); else { car.add(s); parent.attach(s); }
    return s;
  }
  // a beam: the light it throws on the road, a soft patch that widens and fades away from the lamp
  // (like headlights seen from above), not a visible cone. dir +1 ahead of the car, -1 behind it
  function beam(color, length, width, x, z, dir = 1){
    const geo = new THREE.PlaneGeometry(width * 2.4, length, 1, 1);
    geo.rotateX(-Math.PI / 2); geo.translate(0, 0, length / 2);           // starts at the lamp, runs along +Z
    const mat = new THREE.ShaderMaterial({
      uniforms: { color: { value: new THREE.Color(color) }, strength: { value: 0 }, spread: { value: width } },
      vertexShader: 'varying vec2 p; void main(){ p = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
      fragmentShader: `uniform vec3 color; uniform float strength; varying vec2 p;
        void main(){
          float a = 1.0 - p.y;                                   // 0 at the lamp, 1 at the far end
          float w = 0.08 + 0.34 * a;                             // the patch widens away from the lamp
          float across = (p.x - 0.5) / w;
          float k = exp(-across * across * 2.2) * smoothstep(0.0, 0.18, a) * pow(1.0 - a, 1.3);
          gl_FragColor = vec4(color, min(1.0, strength * k));   // see-through page: light as transparency
        }`,
      transparent: true, depthWrite: false,
    });
    const m = new THREE.Mesh(geo, mat);
    m.position.set(mid.x + x, floor + 0.01, z); if (dir < 0) m.rotation.y = Math.PI; car.add(m);
    return m;
  }
  const F = box.max.z, B = box.min.z, WHITE = 0xfff2dc, AMBER = 0xffa21a, RED = 0xff2a1f;
  const L = {
    position: [], low: [], high: [], fog: [], tail: [], brake: [], reverse: [], left: [], right: [],
    lowBeam: [], highBeam: [], fogBeam: [], revBeam: [],
  };
  for (const sd of [+1, -1]) {
    L.position.push(glow(WHITE, 0.22, sd * 0.69, 1.0, F - 0.27));           // slim upper lamp
    L.low.push(glow(WHITE, 0.32, sd * 0.77, 0.69, F - 0.33));                // main headlamp, in the bumper
    L.high.push(glow(0xeaf2ff, 0.5, sd * 0.77, 0.7, F - 0.31));
    L.fog.push(glow(0xfff4c8, 0.24, sd * 0.52, 0.33, F - 0.05));             // round fog lamps
    L.tail.push(glow(RED, 0.3, sd * 0.68, 1.27, B + 0.05), glow(RED, 0.2, sd * 0.76, 1.44, B + 0.21));
    L.brake.push(glow(RED, 0.5, sd * 0.66, 1.27, B + 0.04));
    L.reverse.push(glow(0xffffff, 0.28, sd * 0.48, 1.2, B + 0.03));
    const turn = sd > 0 ? L.left : L.right;
    turn.push(glow(AMBER, 0.32, sd * 0.8, 0.99, F - 0.30),                    // front: outer end of the upper lamp
              glow(AMBER, 0.32, sd * 0.78, 1.42, B + 0.20));                 // rear: top of the tail lamp
    L.lowBeam.push(beam(WHITE, 5.0, 1.4, sd * 0.72, F - 0.33));
    L.highBeam.push(beam(0xeaf2ff, 9.0, 1.8, sd * 0.72, F - 0.31));
    L.fogBeam.push(beam(0xfff1c0, 2.6, 1.8, sd * 0.52, F - 0.05));
    L.revBeam.push(beam(0xffffff, 3.0, 1.2, sd * 0.48, B + 0.03, -1));
  }
  // the mirror repeaters move with the front doors
  L.left.push(glow(AMBER, 0.28, 1.06, 1.2, 0.72, doors.driver[0].pivot));
  L.right.push(glow(AMBER, 0.28, -1.06, 1.2, 0.72, doors.passenger[0].pivot));
  const setGlow = (list, on, level = 1) => { for (const s of list) s.material.opacity = on ? level : 0; };
  const setBeam = (list, on, level) => { for (const m of list) { m.material.uniforms.strength.value = on ? level : 0; m.visible = on; } };

  // camera: high behind the car, so both sides and the tailgate show
  const cam = new THREE.PerspectiveCamera(30, 2, 0.1, 700);
  // yaw = angle around the car; PI = straight behind, PI - x = behind on the driver's (left) side
  const VIEW = { normal: Math.PI - 0.55, driver: 0.95, passenger: -0.95, rear: Math.PI - 0.75 };
  let yaw = VIEW.normal, aim = VIEW.normal, manual = false, touchedAt = 0, parked = false, doorView = false;
  const SPIN_S = 30;          // parked: one slow turn around the car every 30 s
  const HANDS_OFF_S = 6;      // after a drag, the view stays put this long before it moves again
  const turnTo = (a, b) => ((b - a) % (2 * Math.PI) + 3 * Math.PI) % (2 * Math.PI) - Math.PI;   // shortest way round
  function placeCamera(){
    const d = fitD;
    cam.position.set(mid.x + Math.sin(yaw) * d, floor + d * 0.34, mid.z + Math.cos(yaw) * d);
    cam.lookAt(mid.x, floor + size.y * 0.3, mid.z);
    fill.position.copy(cam.position); fill.target.position.set(mid.x, floor + size.y * 0.38, mid.z); fill.target.updateMatrixWorld();
  }
  // frame: the largest car that keeps car and turntable (a cylinder round both, so any angle fits) between
  // the door text at the top and the info row at the bottom of the card
  let fitD = 11;
  const hull = [];
  for (let i = 0; i < 48; i++) { const a = i / 48 * Math.PI * 2;
    for (const y of [floor - 0.15, floor + size.y]) hull.push(new THREE.Vector3(mid.x + Math.cos(a) * R * 1.03, y, mid.z + Math.sin(a) * R * 1.03)); }
  function fit(w, h){
    const info = card.querySelector('.mini'), over = card.querySelector('.over');
    const topY = over ? over.offsetTop + over.offsetHeight + 6 : 60, botY = info ? info.offsetTop - 10 : h - 10;
    const span = (d) => {
      cam.clearViewOffset(); const y0 = yaw; yaw = 0; fitD = d; placeCamera(); yaw = y0;
      cam.updateMatrixWorld(); let x0 = 1e9, x1 = -1e9, ya = 1e9, yb = -1e9;
      for (const p of hull) { const q = p.clone().project(cam); const px = (q.x + 1) / 2 * w, py = (1 - q.y) / 2 * h;
        x0 = Math.min(x0, px); x1 = Math.max(x1, px); ya = Math.min(ya, py); yb = Math.max(yb, py); }
      return { x0, x1, ya, yb };
    };
    let lo = 3, hi = 60;
    for (let k = 0; k < 24; k++) { const m = (lo + hi) / 2, b = span(m);
      if (b.yb - b.ya <= botY - topY && b.x0 >= 10 && b.x1 <= w - 10) hi = m; else lo = m; }
    const b = span(hi);
    cam.setViewOffset(w, h, 0, Math.round((b.ya + b.yb) / 2 - (topY + botY) / 2), w, h);   // centre it in the free space
    placeCamera();
  }
  placeCamera();

  let dragX = null;
  canvas.addEventListener('pointerdown', e => { dragX = e.clientX; manual = true; touchedAt = performance.now(); canvas.setPointerCapture(e.pointerId); });
  canvas.addEventListener('pointermove', e => { if (dragX === null) return; yaw -= (e.clientX - dragX) * 0.012; dragX = e.clientX; touchedAt = performance.now(); placeCamera(); dirty = true; });
  canvas.addEventListener('pointerup', () => { dragX = null; });
  canvas.style.touchAction = 'pan-y';

  function resize(){
    const w = card.clientWidth, h = card.clientHeight;
    if (!w || !h) return;
    renderer.setSize(w, h, false); cam.aspect = w / h; cam.updateProjectionMatrix(); fit(w, h); dirty = true;
  }
  new ResizeObserver(resize).observe(card);

  let S = {}, dirty = true, last = performance.now();
  function frame(now){
    const dt = Math.min(0.1, (now - last) / 1000); last = now;
    const v = (S.speed_kmh || 0) / 3.6 * (S.gear === 'R' ? -1 : 1);
    if (Math.abs(v) > 0.05) {
      for (const w of wheels) w.rotation.x += v * dt / radius;
      dirty = true;
    }
    // indicators: the car's own lamp state when it sends it, else our own 0.4 s on / 0.4 s off
    const blinkOn = Math.floor(now / 400) % 2 === 0;
    const Lon = S.lamp_left ?? ((S.turn_left || S.hazard) && blinkOn), Ron = S.lamp_right ?? ((S.turn_right || S.hazard) && blinkOn);
    setGlow(L.left, !!Lon, 1); setGlow(L.right, !!Ron, 1);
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
        for (const m of d.mats) { m.emissive?.set(isOpen && redOn ? 0xff1a1a : 0x000000); m.emissiveIntensity = isOpen && redOn ? 1.0 : 0; }
      }
    }
    if (moving) dirty = true;
    if (manual && dragX === null && now - touchedAt > HANDS_OFF_S * 1000) manual = false;
    if (!manual) {
      if (!doorView) { yaw = (yaw + dt * 2 * Math.PI / SPIN_S) % (2 * Math.PI); placeCamera(); dirty = true; }   // slow 360
      else { const d = turnTo(yaw, aim); if (Math.abs(d) > 0.002) { yaw += d * Math.min(1, dt * 3); placeCamera(); dirty = true; } }
    }
    if (S.turn_left || S.turn_right || S.hazard || S.door_driver || S.door_passenger || S.door_rear) dirty = true;
    if (dirty) { renderer.render(scene, cam); dirty = false; }
    requestAnimationFrame(frame);
  }

  card.classList.remove('no3d');
  resize();
  requestAnimationFrame(frame);

  return {
    update(values){
      // swing the view to an open door; dragging takes over until the doors change again
      // parked (stopped in P or N, or the engine off): a slow 360; a door opening turns to that door
      const want = values.door_driver ? VIEW.driver : values.door_passenger ? VIEW.passenger : values.door_rear ? VIEW.rear : VIEW.normal;
      if (want !== aim) { aim = want; manual = false; }
      doorView = want !== VIEW.normal;
      parked = (values.speed_kmh || 0) < 1 && (values.gear === 'P' || values.gear === 'N' || !values.rpm);
      S = values;
      const lit = !!values.lights, high = !!(values.high_beam || values.flash), rev = values.gear === 'R';
      setGlow(L.position, lit, 0.9); setGlow(L.low, lit, 0.9); setGlow(L.high, high, 1);
      setGlow(L.fog, !!values.fog, 0.9); setGlow(L.tail, lit, 0.55); setGlow(L.brake, !!values.brake, 1);
      setGlow(L.reverse, rev, 1);
      setBeam(L.lowBeam, lit && !high, 0.45); setBeam(L.highBeam, high, 0.55); setBeam(L.fogBeam, !!values.fog, 0.35);
      setBeam(L.revBeam, rev, 0.4);
      for (const m of lamps) { m.emissive?.set(lit ? 0xfff4d6 : 0x000000); if (m.emissiveIntensity !== undefined) m.emissiveIntensity = lit ? 1.2 : 0; }
      const tail = values.brake ? 2.5 : lit ? 0.7 : 0;
      for (const m of tails) { m.emissive?.set(tail ? 0xff1a1a : 0x000000); if (m.emissiveIntensity !== undefined) m.emissiveIntensity = tail; }
      dirty = true;
    },
  };
}
