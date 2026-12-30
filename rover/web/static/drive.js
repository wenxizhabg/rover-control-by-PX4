'use strict';

const $ = id => document.getElementById(id);
const held = new Set();
let ws, state, pending = false, keyMode = false, rtt;

function send(message) {
  if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(message));
}

function active() {
  return state?.role === 'driver' && state.can_drive && !pending && !document.hidden;
}

function lever(id, vertical) {
  const pad = $(id), track = pad.querySelector('.track'), knob = track.firstElementChild;
  let pointer = null, value = 0;
  function set(v) {
    value = v;
    knob.style[vertical ? 'top' : 'left'] = (vertical ? 80 - 80*v : 50 + 50*v) + '%';
  }
  function move(e) {
    if (pointer !== e.pointerId) return;
    const box = track.getBoundingClientRect();
    const pos = vertical ? (e.clientY - box.top)/box.height : (e.clientX - box.left)/box.width;
    const x = Math.max(0, Math.min(pos, 1));
    // Vạch trung tính nằm cách đáy 20% hành trình của tâm núm.
    set(vertical ? (Math.abs(x - .8) < .01 ? 0 : 1 - x/.8) : 2*x - 1);
  }
  pad.onpointerdown = e => {
    if (pointer !== null || !active() || held.size || e.button !== 0) return;
    if (keyMode) reset();
    pointer = e.pointerId;
    pad.setPointerCapture(pointer);
    move(e);
    transmit();
  };
  pad.onpointermove = move;
  pad.onpointerup = e => {
    if (pointer !== e.pointerId) return;
    pointer = null;
    if (!vertical) set(0);
    transmit();
  };
  pad.onpointercancel = pad.onlostpointercapture = e => {
    if (pointer === e.pointerId) stop('zero');
  };
  return {read: () => value, set, reset() { pointer = null; set(0); }};
}

const gas = lever('gas', true), steer = lever('steer', false);

function reset() {
  held.clear();
  keyMode = false;
  gas.reset();
  steer.reset();
}

function stop(type, by) {
  reset();
  if (state?.role !== 'driver') return;
  pending = true;
  send({type, by});
}

function transmit() {
  if (!state || document.hidden || ws.bufferedAmount) return;
  const t = performance.now();
  if (state.role !== 'driver') return send({type:'ping', t});
  const timing = {epoch:state.epoch, t, rtt};
  if (keyMode) {
    send({type:'keys', throttle:held.has('KeyW') - held.has('KeyS'),
          steer:held.has('KeyD') - held.has('KeyA'), brake:held.has('Space'), ...timing});
  } else {
    send({type:'drive', throttle:gas.read(), steer:steer.read(), ...timing});
  }
}

function keyboard(e) {
  if (state?.role !== 'driver' || !['KeyW','KeyS','KeyA','KeyD','Space','KeyX'].includes(e.code)) return;
  e.preventDefault();
  if (e.repeat) return;
  if (e.code === 'KeyX') {
    if (e.type === 'keydown') stop('estop');
    return;
  }
  if (!active()) return;
  if (e.type === 'keydown') {
    if (!keyMode) reset();
    keyMode = true;
    held.add(e.code);
  } else if (!held.delete(e.code)) return;
  transmit();
}
window.addEventListener('keydown', keyboard);
window.addEventListener('keyup', keyboard);
window.addEventListener('blur', () => stop('zero', 'blur'));
document.addEventListener('visibilitychange', () => {
  if (document.hidden) stop('away');
});
window.addEventListener('pagehide', () => {
  stop('away');
  ws.close();
});
window.addEventListener('pageshow', e => { if (e.persisted) connect(); });

let vehicles = [], waiting = false, rosterKey;
function renderRoster() {
  const key = JSON.stringify(vehicles);
  if (key !== rosterKey) {
    rosterKey = key;
    $('vehicles').replaceChildren(...vehicles.map(vehicle => {
      const row = document.createElement('li');
      const button = document.createElement('button');
      button.type = 'button';
      button.textContent = 'Xem ' + vehicle.name + ' · ' + vehicle.driver;
      button.onclick = () => enter('join', vehicle.id);
      row.append(button);
      return row;
    }));
  }
  $('empty').hidden = vehicles.length > 0;
  const disabled = waiting || ws.readyState !== WebSocket.OPEN;
  $('create').disabled = disabled;
  for (const button of $('vehicles').querySelectorAll('button')) button.disabled = disabled;
}

function enter(type, vehicle) {
  if (waiting || ws.readyState !== WebSocket.OPEN) return;
  const name = $('name').value.trim();
  if (!name) {
    $('error').textContent = 'Nhập tên của bạn.';
    return;
  }
  waiting = true;
  $('error').textContent = type === 'create' ? 'Đang tạo xe…' : 'Đang vào xem…';
  renderRoster();
  send({type, name, vehicle});
}

$('entry').onsubmit = e => {
  e.preventDefault();
  enter('create');
};
$('arm').onclick = () => state.armed ? stop('disarm') : send({type:'arm'});
$('exit').onclick = () => { reset(); pending = true; send({type:'exit'}); };
const fullscreen = $('fullscreen');
fullscreen.hidden = !document.fullscreenEnabled;
document.addEventListener('fullscreenchange', () => {
  fullscreen.textContent = document.fullscreenElement ? 'Thoát toàn màn hình' : 'Toàn màn hình';
  fullscreen.title = '';
});
fullscreen.onclick = async () => {
  try {
    if (document.fullscreenElement) await document.exitFullscreen();
    else await document.documentElement.requestFullscreen();
  } catch {
    fullscreen.title = 'Trình duyệt không thể đổi chế độ toàn màn hình';
  }
};
// Phanh ngay khi chạm, vẫn cho phép kích hoạt nút bằng bàn phím.
for (const [id, type] of [['brake','zero'], ['estop','estop']]) {
  $(id).onpointerdown = e => { if (e.button === 0) stop(type); };
  $(id).onclick = e => { if (e.detail === 0) stop(type); };
}

let cameraSocket, cameraVehicle, cameraTimer, cameraRetry;
let cameraDrag = null;
const cameraCanvas = $('camera');

function canRotateCamera() {
  return state?.role === 'driver' && state.id === cameraVehicle && !state.stopping &&
    !pending && !document.hidden && !$('drive').classList.contains('map-open') && Number.isFinite(state.camera_pan) &&
    Number.isFinite(state.camera_tilt) && !cameraCanvas.hidden;
}

function updateCameraControls() {
  const enabled = canRotateCamera();
  $('camera-forward').hidden = !enabled;
  cameraCanvas.classList.toggle('rotatable', enabled);
  if (!enabled) cameraDrag = null;
}

cameraCanvas.onpointerdown = e => {
  if (!canRotateCamera() || cameraDrag || e.button !== 0) return;
  cameraCanvas.setPointerCapture(e.pointerId);
  cameraDrag = { id: e.pointerId, x: e.clientX, y: e.clientY, pan: state.camera_pan, tilt: state.camera_tilt };
};
cameraCanvas.onpointermove = e => {
  const drag = cameraDrag;
  if (!drag || drag.id !== e.pointerId || !canRotateCamera()) return;
  drag.pan += (drag.x - e.clientX) * 180 / cameraCanvas.clientWidth;
  drag.tilt = Math.max(-30, Math.min(30, drag.tilt + (drag.y - e.clientY) / 5));
  drag.x = e.clientX;
  drag.y = e.clientY;
  send({type:'camera_look', pan:drag.pan, tilt:drag.tilt});
};
for (const event of ['pointerup', 'pointercancel', 'lostpointercapture']) {
  cameraCanvas.addEventListener(event, e => {
    if (cameraDrag?.id === e.pointerId) cameraDrag = null;
  });
}
$('camera-forward').onclick = () => {
  cameraDrag = null;
  if (canRotateCamera()) send({type:'camera_look', pan:0, tilt:0});
};
document.addEventListener('visibilitychange', updateCameraControls);

function missingCamera(text) {
  $('camera').hidden = true;
  $('camera-status').hidden = false;
  $('camera-status').textContent = text;
  updateCameraControls();
}

function showCamera(id) {
  clearTimeout(cameraTimer);
  clearTimeout(cameraRetry);
  const old = cameraSocket;
  cameraSocket = null;
  cameraVehicle = id;
  old?.close();
  missingCamera('Đang chờ hình ảnh');
  if (id == null) return;
  const protocol = location.protocol === 'https:' ? 'wss://' : 'ws://';
  const socket = cameraSocket = new WebSocket(protocol + location.host + '/camera?vehicle=' + id);
  socket.binaryType = 'blob';
  cameraTimer = setTimeout(() => missingCamera('Không có hình'), 1500);
  socket.onmessage = async event => {
    try {
      const image = await createImageBitmap(event.data);
      try {
        if (socket !== cameraSocket || socket.readyState !== WebSocket.OPEN) return;
        const canvas = $('camera');
        if (canvas.width !== image.width) canvas.width = image.width;
        if (canvas.height !== image.height) canvas.height = image.height;
        canvas.getContext('2d').drawImage(image, 0, 0);
        canvas.hidden = false;
        $('camera-status').hidden = true;
        updateCameraControls();
        clearTimeout(cameraTimer);
        cameraTimer = setTimeout(() => missingCamera('Không có hình'), 1500);
        socket.send('ok');
      } finally {
        image.close();
      }
    } catch {
      if (socket === cameraSocket) socket.close();
    }
  };
  socket.onclose = () => {
    if (socket !== cameraSocket) return;
    clearTimeout(cameraTimer);
    missingCamera('Không có hình');
    cameraRetry = setTimeout(() => showCamera(id), 2000);
  };
}

const shownAngles = {};

function drawAngle(id, sign, angle) {
  // Bỏ dao động quanh ranh giới làm số nhảy qua lại.
  if (angle === null) shownAngles[id] = null;
  else if (shownAngles[id] == null || Math.abs(angle - shownAngles[id]) >= 0.8) shownAngles[id] = Math.round(angle);
  $(id).textContent = shownAngles[id] === null ? '—' : `${sign} ${shownAngles[id]}°`;
}

function renderGauges(s) {
  $('speed').firstElementChild.textContent = Number.isFinite(s.speed)
    ? s.speed.toLocaleString('vi-VN', {minimumFractionDigits: 1, maximumFractionDigits: 1}) : '—';
  const heading = Number.isFinite(s.heading) ? s.heading : null;
  const roll = Number.isFinite(s.roll) ? s.roll : null;
  const pitch = Number.isFinite(s.pitch) ? s.pitch : null;
  const points = ['Bắc','ĐB','Đông','ĐN','Nam','TN','Tây','TB'];
  $('compass').classList.toggle('unknown', heading === null);
  $('compass-card').setAttribute('transform', `rotate(${-(heading ?? 0)})`);
  $('heading').textContent = heading === null ? '—' : `${Math.round(heading) % 360}° ${points[Math.round(heading / 45) % 8]}`;
  $('horizon').classList.toggle('unknown', roll === null || pitch === null);
  $('horizon').classList.toggle('steep', Math.max(Math.abs(roll ?? 0), Math.abs(pitch ?? 0)) > 20);
  const shift = Math.max(-30, Math.min(30, pitch ?? 0)) * 12 / 10;
  $('horizon-card').setAttribute('transform', `rotate(${-(roll ?? 0)}) translate(0 ${shift})`);
  drawAngle('rolltext', '↔', roll);
  drawAngle('pitchtext', '↕', pitch);
}

function lobby() {
  closeRouteMap();
  showCamera(null);
  reset();
  state = null;
  pending = false;
  $('drive').hidden = $('journal').hidden = true;
  $('lobby').hidden = false;
}

function render(s) {
  if (s.id !== state?.id || s.epoch !== state?.epoch || s.role !== state?.role) {
    reset();
    pending = false;
  }
  state = s;
  if (s.id !== cameraVehicle) showCamera(s.id);
  updateCameraControls();
  renderGauges(s);
  drawRouteMap();
  $('lobby').hidden = true;
  $('drive').hidden = $('journal').hidden = false;
  const driver = s.role === 'driver';
  if (!active()) reset();
  if (keyMode) {
    gas.set(s.throttle);
    steer.set(s.steer);
  }
  for (const id of ['gas','steer','brake','estop','arm']) $(id).hidden = !driver;
  for (const id of ['gas','steer']) $(id).classList.toggle('off', !active());
  $('vehicle').textContent = s.vehicle;
  $('link').textContent = {WAITING:'Chờ PX4', CONNECTED:'Đã kết nối', LOST:'Mất kết nối'}[s.link];
  $('link').classList.toggle('connected', s.link === 'CONNECTED');
  $('role').textContent = driver ? 'Người lái' : 'Chỉ xem · ' + s.driver;
  $('status').textContent = s.emergency ? 'Dừng khẩn' : s.stopping ? 'Đang khóa' :
    s.armed == null ? 'Chờ xác nhận' : s.armed ? 'Đã mở khóa' : 'Đã khóa';
  $('arm').textContent = s.armed ? 'Khóa' : s.arming ? 'Đang mở khóa…' : 'Mở khóa';
  $('arm').disabled = !driver || s.link !== 'CONNECTED' || s.stopping || s.arming || pending;
  $('brake').disabled = !active();
  $('estop').disabled = !driver;
  const log = s.log.join('\n');
  if ($('log').textContent !== log) {
    $('log').textContent = log;
    $('journal').scrollTop = $('journal').scrollHeight;
  }
}

function connect() {
  const socket = ws = new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/ws');
  socket.onopen = () => { $('error').textContent = ''; };
  socket.onmessage = e => {
    if (socket !== ws) return;
    const msg = JSON.parse(e.data);
    if (msg.type === 'state') {
      if (waiting) $('error').textContent = '';
      waiting = false;
      render(msg);
    }
    if (msg.type === 'lobby') {
      if (state) lobby();
      vehicles = msg.vehicles;
      if (waiting || msg.pending) $('error').textContent = msg.pending ? 'Đang tạo xe…' : '';
      waiting = msg.pending;
      renderRoster();
    }
    if (msg.type === 'error') {
      if (!$('map-panel').hidden) $('map-status').textContent = msg.text;
      $('error').textContent = msg.text;
      waiting = false;
      renderRoster();
    }
    if (msg.type === 'echo') {
      rtt = Math.round(performance.now() - msg.t);
      $('rtt').textContent = 'RTT ' + rtt + ' ms';
    }
  };
  socket.onclose = () => {
    if (socket !== ws) return;
    lobby();
    waiting = false;
    vehicles = [];
    renderRoster();
    $('error').textContent = 'Mất kết nối. Đang nối lại…';
    rtt = undefined;
    $('rtt').textContent = 'RTT —';
    setTimeout(() => { if (socket === ws) connect(); }, 1000);
  };
}

connect();
setInterval(transmit, 50);
