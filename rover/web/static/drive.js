const $ = id => document.getElementById(id);
let ws = null, state = null, epoch = 0, lastRtt = null, rtts = [];
let rejoining = false;
let joined = null;   // xe đã chọn; mất kết nối rồi nối lại thì tự vào lại xe này (chỉ xem, muốn lái phải bấm Lái)

// Một cần gạt. Mỗi cần nhớ pointerId của ngón tay đang giữ nó, nên hai ngón kéo hai cần cùng lúc được.
class Lever {
  // reverse là mức âm lớn nhất; vị trí 0 chia cần theo đúng tỉ lệ đó, nên cần ga có 80% là tiến, 20% là lùi mà vẫn tuyến tính.
  constructor(el, vertical, selfCentering, reverse = 1) {
    this.el = el; this.reverse = reverse; this.vertical = vertical; this.selfCentering = selfCentering; this.value = 0; this.pointer = null;
    el.addEventListener('pointerdown', e => {
      if (this.pointer !== null || !state || state.role !== 'driver' || !state.can_drive || held.size) return;
      if (state.target !== null) { sendDrive(); return; }
      keyMode = false;   // chạm vào cần là quay lại lái bằng cần
      this.pointer = e.pointerId; el.setPointerCapture(e.pointerId); this.move(e);
    });
    el.addEventListener('pointermove', e => { if (e.pointerId === this.pointer) this.move(e); });
    for (const n of ['pointerup', 'pointercancel', 'lostpointercapture'])
      el.addEventListener(n, e => {
        if (e.pointerId !== this.pointer) return;
        this.pointer = null;
        if (this.selfCentering) this.set(0);
      });
  }
  move(e) {
    const r = this.el.getBoundingClientRect(), pad = 32;
    const along = this.vertical ? (r.bottom - pad - e.clientY) / (r.height - 2 * pad) : (e.clientX - r.left - pad) / (r.width - 2 * pad);
    const v = Math.max(0, Math.min(1, along)) * (1 + this.reverse) - this.reverse;
    this.set(Math.abs(v) < 0.06 ? 0 : v);   // vùng chết quanh giữa để dễ đặt về đúng 0
  }
  set(v) {
    this.value = v;
    const k = this.el.querySelector('.knob'), px = 32;
    const along = (v + this.reverse) / (1 + this.reverse);
    k.style[this.vertical ? 'bottom' : 'left'] = `calc(${px}px + ${along} * (100% - ${2 * px}px))`;
  }
  // Về 0 và bỏ luôn ngón tay đang giữ: phải nhấc tay rồi chạm lại mới kéo tiếp được.
  reset() { this.pointer = null; this.set(0); }
}
const thr = new Lever($('thr'), true, false, 0.25), str = new Lever($('str'), false, true);
const send = m => { if (ws && ws.readyState === 1) ws.send(JSON.stringify(m)); };

// Lái bằng phím. held là các phím đang giữ; keyMode còn bật sau khi nhả hết phím, tới khi máy chủ báo ga và lái đã về 0.
const DRIVE_KEYS = ['KeyW', 'KeyS', 'KeyA', 'KeyD', 'Space'];
const held = new Set();
let keyMode = false;
// Bỏ cả phím đang giữ: phải nhả ra bấm lại mới lái tiếp được, giống như cần gạt.
const resetLevers = () => { thr.reset(); str.reset(); held.clear(); keyMode = false; };
const isDriver = () => state && state.role === 'driver';

function goAway(reason) { resetLevers(); if (isDriver()) send({ type: 'away', reason }); }   // server khóa xe
function join(id) { joined = id; localStorage.setItem('name', $('name').value); send({ type: 'join', name: $('name').value, vehicle: id }); }

function connect() {
  ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`);
  ws.onopen = () => { rejoining = joined !== null; if (rejoining) join(joined); };
  ws.onmessage = e => {
    const m = JSON.parse(e.data);
    if (m.type === 'error') {
      $('err').textContent = m.text;
      // Vừa nối lại: máy chủ có thể chưa kịp thấy kết nối cũ của chính mình đã chết nên báo trùng tên. Thử lại mỗi giây.
      if (rejoining) setTimeout(() => { if (rejoining && joined !== null) join(joined); }, 1000);
      else joined = null;
      return;
    }
    if (m.type === 'lobby') { state = null; drawRoute(null); syncCamera(); showMenu(false); drawLobby(m.vehicles); return; }
    if (m.type === 'echo') {
      lastRtt = performance.now() - m.t; rtts.push(lastRtt); if (rtts.length > 200) rtts.shift();
      return;
    }
    if (m.epoch !== epoch) { resetLevers(); epoch = m.epoch; }  // server vừa đưa ga về 0
    state = m; $('lobby').hidden = true; $('err').textContent = ''; draw();
  };
  ws.onclose = () => { state = null; rtts = []; lastRtt = null; resetLevers(); draw(); setTimeout(connect, 700); };
}

$('openMap').onclick = () => { $('routePanel').hidden = false; drawRoute(state); };
$('closeMap').onclick = () => { $('routePanel').hidden = true; };
$('undoPoint').onclick = () => routeAction('undo');
$('clearRoute').onclick = () => routeAction('clear');
$('runRoute').onclick = () => {
  if (state.target !== null) sendDrive();
  else { resetLevers(); routeAction('start'); }
};
$('routeMap').onclick = addWaypoint;

const LINK = { WAITING: 'chưa thấy', CONNECTED: 'đã kết nối', LOST: 'mất tín hiệu' };
let lobbyKey = '';
function drawLobby(vehicles) {
  $('lobby').hidden = false;
  const key = JSON.stringify(vehicles);
  if (key === lobbyKey) return;      // chỉ vẽ lại khi có thay đổi, để nút không biến mất đúng lúc đang chạm
  lobbyKey = key;
  $('list').replaceChildren(...vehicles.map(v => {
    const b = document.createElement('button'), name = document.createElement('b'), link = document.createElement('span'), who = document.createElement('span');
    name.textContent = v.vehicle;
    link.textContent = LINK[v.link]; link.className = v.link === 'LOST' ? 'bad' : '';
    who.textContent = (v.stopping ? 'đang dừng xe' : v.driver ? `${v.driver} đang lái` : 'chưa ai lái') + ` · ${v.viewers} người trong xe`;
    b.append(name, link, who);
    b.onclick = () => { rejoining = false; join(v.id); };
    return b;
  }));
}

function show(id, text, bad = false) { $(id).textContent = text; $(id).classList.toggle('bad', bad); }

// Góc nằm sát giữa hai số nguyên sẽ làm số nhảy qua lại, nên lệch đủ 0,8 độ so với số đang hiện mới đổi số.
const shownAngles = {};
function drawAngle(id, sign, degrees) {
  if (degrees === null) shownAngles[id] = null;
  else if (shownAngles[id] == null || Math.abs(degrees - shownAngles[id]) >= 0.8) shownAngles[id] = Math.round(degrees);
  $(id).textContent = shownAngles[id] === null ? '–' : `${sign} ${shownAngles[id]}°`;
}
// Chân trời giả như trên máy bay: xe đứng yên trong hình, đường chân trời xoay và dịch ngược lại. Góc vẽ đúng thật, 1,2 đơn vị vẽ mỗi độ.
function drawHorizon(roll, pitch) {
  const shift = 1.2 * Math.max(-30, Math.min(30, pitch ?? 0));
  $('horizon').querySelector('.card').setAttribute('transform', `rotate(${-(roll ?? 0)}) translate(0 ${shift})`);
  drawAngle('rolltext', '↔', roll); drawAngle('pitchtext', '↕', pitch);
  $('horizon').classList.toggle('unknown', roll === null);
  $('horizon').classList.toggle('steep', Math.max(Math.abs(roll ?? 0), Math.abs(pitch ?? 0)) > 20);
}
// La bàn: hướng xe luôn ở trên, mặt chữ xoay ngược lại.
const POINTS = ['Bắc', 'ĐB', 'Đông', 'ĐN', 'Nam', 'TN', 'Tây', 'TB'];
function drawCompass(heading) {
  $('compass').querySelector('.card').setAttribute('transform', `rotate(${-(heading ?? 0)})`);
  $('compass').querySelector('figcaption').textContent = heading === null ? '–' : `${heading}° ${POINTS[Math.round(heading / 45) % 8]}`;
  $('compass').classList.toggle('unknown', heading === null);
}
function drawMotion(speed, roll, pitch, heading) {
  drawHorizon(roll, pitch); drawCompass(heading);
  $('speed').firstElementChild.textContent = speed === null ? '–' : speed.toFixed(1);
}

function draw() {
  const s = state;
  drawRoute(s);
  updateCameraControls();
  for (const l of [thr, str]) l.el.classList.toggle('off', !(s && s.role === 'driver' && s.can_drive));
  if (!s) {
    showMenu(false);
    show('link', 'MẤT KẾT NỐI MÁY CHỦ', true); show('lock', ''); show('who', '');
    drawMotion(null, null, null, null); $('info').textContent = ''; return;
  }
  $('vehicle').textContent = s.vehicle;
  show('link', LINK[s.link], s.link === 'LOST');
  show('lock', s.emergency ? 'DỪNG KHẨN' : s.armed ? 'ĐÃ MỞ KHÓA' : 'KHÓA', s.emergency);
  show('who', s.role === 'driver' ? 'bạn đang lái' : s.stopping ? 'đang dừng xe…' : s.role === 'free' ? 'chưa ai lái' : `${s.driver} đang lái, bạn đang xem`);
  for (const id of ['thr', 'str', 'unlock', 'release', 'brake', 'estop', 'fps', 'keys']) $(id).hidden = s.role !== 'driver';
  if (keyMode) { thr.set(s.throttle); str.set(s.steer); }   // cần trên màn hình chạy theo phím
  if (s.camera_fps === null) $('fps').hidden = true;   // xe không có camera
  if (document.activeElement !== $('fps')) $('fps').value = s.camera_fps;
  $('take').hidden = s.role !== 'free';
  $('unlock').textContent = unlocked(s) ? 'Khóa' : 'Mở khóa';
  $('unlock').classList.toggle('next', !s.can_drive);   // tô màu nút cần bấm tiếp theo
  drawMotion(s.speed, s.roll, s.pitch, s.heading);
  $('info').textContent = `xe nhận: ga ${s.throttle.toFixed(2)}  lái ${s.steer.toFixed(2)}`;
  if (s.role === 'driver' && !s.can_drive) $('info').textContent = 'Bấm "Mở khóa" để kéo được cần';
  if (s.target !== null) $('info').textContent = 'Tự chạy · điểm ' + (s.target + 1) + '/' + s.route.length;
  $('log').textContent = s.log.join('\n');
  $('lat').textContent = 'trễ: đang đo…';
  if (rtts.length) {
    const v = [...rtts].sort((a, b) => a - b);
    $('lat').textContent = `trễ ${lastRtt.toFixed(0)} ms (trung vị ${v[v.length >> 1].toFixed(0)}, p95 ${v[Math.floor(v.length * .95)].toFixed(0)})`;
  }
}

// Camera đi bằng WebSocket riêng. Hiện xong một hình mới báo để nhận hình tiếp, nên mạng chậm thì ít hình hơn chứ không trễ dồn.
let cam = null, camFor = null, camTimes = [];
let cameraDrag = null;
const canRotate = () => isDriver() && state.id === camFor && state.camera_pan != null && !$('cam').hidden;

function updateCameraControls() {
  const enabled = canRotate();
  if (!enabled) cameraDrag = null;
  $('cam').classList.toggle('rotatable', enabled);
  $('forwardView').hidden = !enabled || (state.camera_pan === 0 && state.camera_tilt === 0);
}

// Chỉ bắt ngón chạm vào hình. Ngón giữ cần lái và các nút vẫn nhận sự kiện riêng.
$('cam').onpointerdown = e => {
  if (!canRotate() || cameraDrag || e.button !== 0) return;
  e.currentTarget.setPointerCapture(e.pointerId);
  cameraDrag = { pointer: e.pointerId, x: e.clientX, y: e.clientY, pan: state.camera_pan, tilt: state.camera_tilt };
};
$('cam').onpointermove = e => {
  const drag = cameraDrag;
  if (!drag || drag.pointer !== e.pointerId || !canRotate()) return;
  // Kéo sang trái tăng pan, kéo lên tăng tilt. Cộng từng bước để đảo chiều ngay khi chạm giới hạn.
  drag.pan += (drag.x - e.clientX) * 180 / e.currentTarget.clientWidth;
  drag.tilt = Math.max(-30, Math.min(30, drag.tilt + (drag.y - e.clientY) / 5));
  drag.x = e.clientX;
  drag.y = e.clientY;
  send({ type: 'camera_look', pan: drag.pan, tilt: drag.tilt });
};
for (const event of ['pointerup', 'pointercancel', 'lostpointercapture']) {
  $('cam').addEventListener(event, e => {
    if (cameraDrag?.pointer === e.pointerId) cameraDrag = null;
  });
}
$('forwardView').onclick = () => {
  cameraDrag = null;
  if (canRotate()) send({ type: 'camera_look', pan: 0, tilt: 0 });
};

function syncCamera() {
  const want = state && !document.hidden ? state.id : null;
  if (want !== camFor) {
    camFor = want; camTimes = []; $('cam').hidden = true;
    if (cam) { cam.onclose = null; cam.close(); cam = null; }
    if (want !== null) openCamera(want);
  }
  const now = performance.now();
  camTimes = camTimes.filter(t => now - t < 2000);
  $('cam').hidden = !camTimes.length;    // hình đứng quá 2 giây thì ẩn, để không lái theo hình cũ
  updateCameraControls();
  $('camtext').textContent = camTimes.length ? `camera ${(camTimes.length / 2).toFixed(0)} hình/s` : '';
  $('nocam').hidden = want === null || camTimes.length > 0;
}
function openCamera(id) {
  const ws = cam = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/camera?vehicle=${id}`);
  ws.binaryType = 'blob';
  ws.onmessage = e => {
    const url = URL.createObjectURL(e.data), img = $('cam');
    img.onload = img.onerror = () => { URL.revokeObjectURL(url); camTimes.push(performance.now()); if (ws.readyState === 1) ws.send('ok'); };
    img.src = url;
  };
  ws.onclose = () => { if (cam === ws) { cam = null; setTimeout(() => { if (camFor === id && !cam) openCamera(id); }, 1000); } };
}
setInterval(syncCamera, 250);
$('fps').onchange = () => { send({ type: 'camera_fps', fps: Number($('fps').value) }); $('fps').blur(); showMenu(false); };

$('take').onclick = () => { resetLevers(); send({ type: 'take' }); };
$('release').onclick = () => { resetLevers(); send({ type: 'release' }); };
// Theo trạng thái xe báo về chứ không theo lần bấm: lệnh có thể bị xe từ chối hoặc tới trễ cả giây.
const unlocked = s => s.armed === true && !s.emergency;
$('unlock').onclick = () => { if (state) send({ type: unlocked(state) ? 'disarm' : 'arm' }); };

function showMenu(open) { $('menu').hidden = !open; $('more').setAttribute('aria-expanded', open); }
$('more').onclick = () => showMenu($('menu').hidden);
$('menu').addEventListener('click', e => { if (e.target.closest('button')) showMenu(false); });
document.addEventListener('pointerdown', e => { if (!e.target.closest('#menu, #more')) showMenu(false); });
// Phanh: ga về 0 ngay (xe đứng lại sau khoảng nửa giây), vẫn giữ tay lái để phanh được trong lúc rẽ.
$('brake').onpointerdown = () => { thr.reset(); held.clear(); keyMode = false; sendDrive(); };
$('exit').onclick = () => { resetLevers(); joined = null; send({ type: 'exit' }); };
$('name').value = localStorage.getItem('name') || '';
const estop = () => { resetLevers(); send({ type: 'estop' }); };
$('estop').onpointerdown = estop;

// Dùng event.code vì bộ gõ tiếng Việt đổi chữ W thành ư. Nút vừa bấm phải bỏ tiêu điểm, nếu không Space sẽ bấm lại nút đó.
document.addEventListener('click', e => { const b = e.target.closest('button'); if (b) b.blur(); });

// Toàn màn hình để ẩn thanh địa chỉ. Trình duyệt chỉ cho vào ngay sau một lần chạm, nên trên điện thoại thì vào luôn lúc chạm chọn xe.
const root = document.documentElement;
const enterFull = () => root.requestFullscreen({ navigationUI: 'hide' }).catch(() => {});
// iPhone không cho trang web làm việc này: nút chỉ hiện cách làm khác, và ẩn đi khi đã mở từ biểu tượng.
$('full').hidden = !root.requestFullscreen && (navigator.standalone === true || matchMedia('(display-mode: standalone)').matches);
$('full').onclick = () => {
  if (!root.requestFullscreen) $('homehint').hidden = !$('homehint').hidden;
  else if (document.fullscreenElement) document.exitFullscreen();
  else enterFull();
};
$('homehint').onclick = () => { $('homehint').hidden = true; };
$('list').addEventListener('click', e => {
  if (e.target.closest('button') && root.requestFullscreen && !document.fullscreenElement && matchMedia('(pointer: coarse)').matches) enterFull();
});
document.addEventListener('fullscreenchange', () => { $('full').textContent = document.fullscreenElement ? 'Thoát toàn màn hình' : 'Toàn màn hình'; });

addEventListener('keydown', e => {
  if (!$('lobby').hidden || e.ctrlKey || e.altKey || e.metaKey) return;
  const drives = DRIVE_KEYS.includes(e.code);
  if (drives || e.code === 'KeyX') e.preventDefault();
  if (e.repeat || !isDriver()) return;
  if (e.code === 'KeyX') { estop(); return; }
  if (!drives || !state.can_drive) return;
  if (!keyMode) { thr.pointer = str.pointer = null; keyMode = true; }
  held.add(e.code);
  sendDrive();   // gửi ngay, để bấm Space thật nhanh vẫn phanh
});
addEventListener('keyup', e => { if (held.delete(e.code)) e.preventDefault(); });

// Chuyển tab, khóa màn hình, rời trang: báo ngay để server khóa xe. Nếu tin này không kịp tới thì server tự khóa sau 0,4 s.
document.addEventListener('visibilitychange', () => { if (document.hidden) goAway('rời màn hình'); });
addEventListener('pagehide', () => goAway('rời trang'));
addEventListener('blur', () => { if (isDriver()) { resetLevers(); send({ type: 'zero', by: 'blur' }); } });   // còn thấy trang: chỉ đưa ga về 0
addEventListener('contextmenu', e => e.preventDefault());

// Gửi 20 lần / giây kể cả khi cần không đổi: server dựa vào nhịp này để biết người lái còn đó.
function sendDrive() {
  if (!isDriver() || document.hidden) return;
  if (keyMode && !held.size && state.throttle === 0 && state.steer === 0) { keyMode = false; thr.set(0); str.set(0); }
  const timing = { epoch, t: performance.now(), rtt: lastRtt };
  const dir = (plus, minus) => held.has(plus) - held.has(minus);
  if (keyMode) send({ type: 'keys', throttle: dir('KeyW', 'KeyS'), steer: dir('KeyD', 'KeyA'), brake: held.has('Space'), ...timing });
  else send({ type: 'drive', throttle: thr.value, steer: str.value, ...timing });
}
setInterval(() => {
  if (!isDriver() || document.hidden) return;
  if (state.target !== null) send({ type: 'route', action: 'alive', epoch });
  else sendDrive();
}, 50);
// Trang không lái cũng đo độ trễ, 2 lần / giây (trang đang lái đã đo bằng chính lệnh lái).
setInterval(() => { if (!isDriver() && !document.hidden) send({ type: 'ping', t: performance.now() }); }, 500);
connect();
