'use strict';

const notice = document.getElementById('notice');
const list = document.getElementById('sessions');
const detail = document.getElementById('detail');
let requestNumber = 0;

function node(tag, text) {
  const el = document.createElement(tag);
  el.textContent = text;
  return el;
}

function secondsLabel(seconds) {
  const whole = Math.floor(seconds);
  return Math.floor(whole / 60) + ':' + String(whole % 60).padStart(2, '0');
}

function sampleTime(value) {
  return typeof value === 'string' ? Date.parse(value.replace(' ', 'T') + 'Z') : NaN;
}

async function read(path) {
  const response = await fetch(path, {cache:'no-store'});
  const data = await response.json();
  if (!response.ok) throw new Error(data.error);
  return data;
}

async function openSession(id) {
  const request = ++requestNumber;
  detail.replaceChildren(node('p', 'Đang tải phiên…'));
  try {
    const row = await read('/api/sessions/' + encodeURIComponent(id));
    if (request !== requestNumber) return;
    const events = document.createElement('ul');
    for (const event of row.events) events.append(node('li', event.at + ' · ' + event.text));
    detail.replaceChildren(node('h2', row.operator + ' · ' + row.vehicle),
      node('p', row.started_at + ' → ' + row.ended_at),
      node('p', row.duration_s + ' giây · ' + (row.end_reason || 'Không có lý do')),
      events);
    const itinerary = document.createElement('div');
    detail.insertBefore(itinerary, events);
    await drawHistory(row, itinerary);
  } catch (error) {
    if (request === requestNumber) detail.replaceChildren(node('p', error.message));
  }
}

async function drawHistory(row, target) {
  const map = row.map;
  if (!map?.image?.startsWith('data:image/jpeg;base64,')) {
    target.append(node('p', 'Phiên này thiếu ảnh sân.'));
    return;
  }
  const {west, south, east, north, origin_east, origin_north} = map;
  if (![west, south, east, north, origin_east, origin_north].every(Number.isFinite) ||
      east <= west || north <= south) {
    target.append(node('p', 'Phiên này thiếu thông tin quy đổi hoặc gốc xe.'));
    return;
  }
  const samples = (row.samples || []).filter(s => Number.isFinite(s.x) && Number.isFinite(s.y));
  if (!samples.length) {
    target.append(node('p', 'Phiên này không có mẫu hành trình.'));
    return;
  }
  const image = new Image();
  image.src = map.image;
  try {
    await image.decode();
  } catch {
    target.append(node('p', 'Không mở được ảnh sân đã lưu.'));
    return;
  }
  const canvas = document.createElement('canvas');
  canvas.className = 'history-map';
  canvas.width = canvas.height = 700;
  canvas.setAttribute('role', 'img');
  canvas.setAttribute('aria-label', 'Hành trình thực tế với điểm đầu và điểm cuối');
  const ctx = canvas.getContext('2d');
  const size = canvas.width;
  let lowX = Infinity, lowY = Infinity, highX = -Infinity, highY = -Infinity;
  const points = samples.map(sample => {
    const x = (origin_east + sample.y - west) * size / (east - west);
    const y = (north - origin_north - sample.x) * size / (north - south);
    lowX = Math.min(lowX, x); highX = Math.max(highX, x);
    lowY = Math.min(lowY, y); highY = Math.max(highY, y);
    return [x, y];
  });
  // Giữ khung ít nhất 4 m để nhiễu định vị không bị phóng thành một đoạn dài.
  const side = Math.min(size, Math.max(4 * size / Math.min(east - west, north - south),
    1.4 * Math.max(highX - lowX, highY - lowY)));
  const cropX = Math.max(0, Math.min(size - side, (lowX + highX - side) / 2));
  const cropY = Math.max(0, Math.min(size - side, (lowY + highY - side) / 2));
  let zoomed = side < size * .6;

  const started = sampleTime(row.started_at);
  const times = samples.map(sample => (sampleTime(sample.at) - started) / 1000);
  const playable = times.every((t, i) => Number.isFinite(t) && (i === 0 || t >= times[i - 1]));
  const end = playable ? Math.max(0, row.duration_s || 0, times.at(-1)) : 0;
  const controls = document.createElement('div');
  controls.className = 'history-controls';
  const play = node('button', 'Phát lại');
  play.className = 'history-play';
  const zoom = node('button', '');
  zoom.className = 'history-zoom';
  const seek = document.createElement('input');
  Object.assign(seek, {type:'range', min:0, max:end, step:0.01, value:0, disabled:end <= 0});
  seek.setAttribute('aria-label', 'Thời gian xem lại hành trình');
  play.disabled = seek.disabled;
  const output = document.createElement('output');
  controls.append(play, seek, zoom, output);
  target.append(node('p', map.world + ' · Xanh là điểm đầu, vàng là điểm cuối'), controls, canvas);

  let current = 0, playing = false, frame = 0, lastFrame = 0, showCursor = false;
  function draw() {
    const scale = zoomed ? size / side : 1;
    const left = zoomed ? cropX : 0, top = zoomed ? cropY : 0;
    const place = ([x,y]) => [(x - left) * scale, (y - top) * scale];
    ctx.drawImage(image, -left * scale, -top * scale, size * scale, size * scale);
    ctx.lineJoin = ctx.lineCap = 'round';
    ctx.beginPath();
    points.forEach((point, index) => index ? ctx.lineTo(...place(point)) : ctx.moveTo(...place(point)));
    ctx.lineWidth = 9;
    ctx.strokeStyle = '#101a2b';
    ctx.stroke();
    ctx.lineWidth = 5;
    ctx.strokeStyle = '#42e2ef';
    ctx.stroke();
    for (const [point, radius, color] of [[points[0],9,'#42e2ef'], [points.at(-1),5,'#ffe299']]) {
      ctx.fillStyle = color;
      ctx.strokeStyle = '#101a2b';
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.arc(...place(point),radius,0,2*Math.PI);
      ctx.fill();
      ctx.stroke();
    }
    zoom.textContent = zoomed ? 'Toàn sân' : 'Phóng đường đi';
    zoom.disabled = side >= size;
    seek.value = current;
    if (!playable) return;
    let low = 0, high = times.length;
    while (low < high) {
      const mid = (low + high) >> 1;
      if (times[mid] <= current) low = mid + 1;
      else high = mid;
    }
    const before = Math.max(0, low - 1), after = Math.min(low, points.length - 1);
    const span = times[after] - times[before];
    const k = span > 0 ? Math.max(0, Math.min(1, (current - times[before]) / span)) : 0;
    const a = samples[before], b = samples[after];
    const speed = Number.isFinite(a.speed) && Number.isFinite(b.speed) ? a.speed + (b.speed - a.speed) * k : a.speed;
    const speedLabel = Number.isFinite(speed) ? speed.toFixed(1).replace('.', ',') : '—';
    output.textContent = secondsLabel(current) + ' / ' + secondsLabel(end) + ' · ' + speedLabel + ' m/s';
    if (!showCursor) return;
    const position = points[before].map((v, i) => v + (points[after][i] - v) * k);
    const headingA = Number.isFinite(a.heading) ? a.heading : 0;
    const headingB = Number.isFinite(b.heading) ? b.heading : headingA;
    const delta = ((headingB - headingA + 540) % 360) - 180;
    ctx.save();
    ctx.translate(...place(position));
    ctx.rotate((headingA + delta * k) * Math.PI / 180);
    const arrow = new Path2D('M0 -15 L10 10 L0 6 L-10 10 Z');
    ctx.fillStyle = '#fcfcff';
    ctx.fill(arrow);
    ctx.strokeStyle = '#101a2b';
    ctx.stroke(arrow);
    ctx.restore();
  }

  function setPlaying(enabled) {
    playing = enabled;
    play.textContent = playing ? 'Tạm dừng' : 'Phát lại';
    cancelAnimationFrame(frame);
    if (playing) {
      if (current >= end) current = 0;
      showCursor = true;
      lastFrame = performance.now();
      frame = requestAnimationFrame(step);
    }
  }
  function step(now) {
    if (!target.isConnected) return;
    current = Math.min(end, current + Math.max(0, Math.min(.25, (now - lastFrame) / 1000)));
    lastFrame = now;
    draw();
    if (current < end) frame = requestAnimationFrame(step);
    else setPlaying(false);
  }
  play.onclick = () => setPlaying(!playing);
  seek.oninput = () => { current = Number(seek.value); showCursor = true; draw(); };
  zoom.onclick = () => { zoomed = !zoomed; draw(); };
  draw();
}

async function load() {
  try {
    const data = await read('/api/sessions');
    notice.textContent = data.warning || (data.sessions.length ? '' : 'Chưa có phiên kết thúc. Bấm Rời xe sau khi lái để lưu phiên.');
    list.replaceChildren(...data.sessions.map(row =>
      new Option(row.operator + ' · ' + row.vehicle + ' · ' + row.started_at, row.id)));
    list.disabled = !data.sessions.length;
    if (data.sessions.length) {
      list.onchange = () => openSession(list.value);
      await openSession(list.value);
    }
  } catch (error) {
    notice.textContent = error.message;
  }
}

load();
