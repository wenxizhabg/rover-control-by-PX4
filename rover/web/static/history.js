// Trang Lịch sử: chỉ đọc qua HTTP, không mở WebSocket nên không thể gửi lệnh nào cho xe.
const $ = id => document.getElementById(id);
let current = null;   // id của lần lái đang mở

const clock = s => { s = Math.max(0, Math.floor(s)); return `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`; };
// Giờ máy chủ gửi là giờ địa phương không kèm múi giờ, nên tách chữ ra chứ không qua Date để khỏi bị lệch giờ.
const dateText = iso => { const [d, t] = iso.split('T'), [y, m, day] = d.split('-'); return `${day}/${m}/${y} ${t}`; };
const duration = s => s.duration_s === null ? 'không có giờ kết thúc' : clock(s.duration_s);

function element(tag, text, className = '') {
  const e = document.createElement(tag);
  e.textContent = text; e.className = className;
  return e;
}

// Đọc dữ liệu; hỏng thì hiện câu báo lỗi kèm nút Thử lại đúng việc vừa hỏng, rồi trả null.
async function read(url, retry) {
  let text;
  try {
    const answer = await fetch(url, { cache: 'no-store' }), data = await answer.json();
    if (answer.ok) { $('error').hidden = true; return data; }
    text = data.error;
  } catch { text = 'Không kết nối được máy chủ'; }
  $('errtext').textContent = text; $('error').hidden = false; $('retry').onclick = retry;
  return null;
}

async function loadList() {
  const data = await read('/api/sessions', loadList);
  if (!data) return;
  if (!data.sessions.length) { $('list').replaceChildren(element('p', 'Chưa có lần lái nào.')); return; }
  $('list').replaceChildren(...data.sessions.map(s => {
    const b = element('button', '');
    b.dataset.id = s.id;
    b.append(element('b', `${s.operator} · ${s.vehicle}`), element('span', duration(s)),
             element('span', dateText(s.started_at), 'dim wide'), element('span', s.end_reason ?? '', 'dim wide'));
    b.onclick = () => openSession(s.id);
    return b;
  }));
  markCurrent();
}

function markCurrent() {
  for (const b of $('list').querySelectorAll('button')) b.toggleAttribute('aria-current', b.dataset.id === String(current));
}

async function openSession(id) {
  current = id; markCurrent();
  const data = await read(`/api/sessions/${encodeURIComponent(id)}`, () => openSession(id));
  if (!data || current !== id) return;   // đã bấm sang lần lái khác trong lúc chờ
  const s = data.session;
  $('hint').hidden = true; $('session').hidden = false;
  $('title').textContent = `${s.operator} lái ${s.vehicle}, ${dateText(s.started_at)}, ${duration(s)}`;
  $('log').replaceChildren(...data.events.map(([at, text]) => {
    const line = element('button', `${clock(at)}  ${text}`);
    line.onclick = () => seek(at);
    return line;
  }));
  startReplay(data);
  if (matchMedia('(max-width: 940px)').matches) $('detail').scrollIntoView({ behavior: 'smooth' });
}

// ---- Phát lại ----
let points = [], events = [], stops = [], end = 0, now = 0, playing = false, newest = -1, lastFrame = 0, frame = 0;

function startReplay(data) {
  points = data.points; events = data.events;
  end = Math.max(data.session.duration_s ?? 0, points.length ? points[points.length - 1][0] : 0, events.length ? events[events.length - 1][0] : 0);
  stops = points.length ? events.filter(e => e[1].endsWith('bấm DỪNG KHẨN')).map(e => poseAt(e[0])) : [];
  $('nopath').hidden = points.length > 0;
  $('seek').max = end; newest = -1;
  setPlaying(false); seek(0);
}

// Vị trí thứ i sao cho points[i] là điểm cuối cùng không muộn hơn t; -1 là trước điểm đầu tiên.
function indexAt(t) {
  let low = 0, high = points.length;
  while (low < high) { const mid = (low + high) >> 1; if (points[mid][0] <= t) low = mid + 1; else high = mid; }
  return low - 1;
}
function poseAt(t) {
  const i = indexAt(t), a = points[Math.max(i, 0)], b = points[Math.min(i + 1, points.length - 1)];
  const span = b[0] - a[0], k = span > 0 ? Math.max(0, Math.min(1, (t - a[0]) / span)) : 0;
  const turn = Math.atan2(Math.sin(b[3] - a[3]), Math.cos(b[3] - a[3]));   // quay theo đường ngắn, kể cả khi qua ±180 độ
  // Mũi tên luôn chỉ về đầu xe; đi ngược hướng đầu xe là đang lùi, phải ghi ra để khỏi tưởng mũi tên bị ngược.
  const dx = b[1] - a[1], dy = b[2] - a[2], moving = (a[4] ?? 1) > 0.1 && Math.hypot(dx, dy) > 0.03;   // đứng yên thì vị trí vẫn rung vài cm
  const reversing = moving && dx * Math.cos(a[3]) + dy * Math.sin(a[3]) < 0;
  return { i, reversing, x: a[1] + (b[1] - a[1]) * k, y: a[2] + (b[2] - a[2]) * k, heading: a[3] + turn * k,
           speed: a[4] === null || b[4] === null ? a[4] : a[4] + (b[4] - a[4]) * k };
}

function seek(t) { now = Math.max(0, Math.min(end, t)); showNow(); }
function setPlaying(on) {
  if (on && now >= end) now = 0;    // đã hết thì phát lại từ đầu
  playing = on && end > 0; $('play').textContent = playing ? 'Dừng' : 'Phát';
  cancelAnimationFrame(frame);
  if (playing) { lastFrame = performance.now(); frame = requestAnimationFrame(step); }
}
function step(time) {
  if (!playing) return;
  // Trang bị ẩn thì trình duyệt ngừng vẽ; giới hạn bước để lúc quay lại phát tiếp từ chỗ cũ chứ không nhảy vọt.
  const passed = Math.max(0, Math.min(0.25, (time - lastFrame) / 1000));
  lastFrame = time; seek(now + passed * Number($('rate').value));
  if (now >= end) setPlaying(false); else frame = requestAnimationFrame(step);
}

function showNow() {
  const pose = points.length ? poseAt(now) : null;
  $('seek').value = now;
  $('now').textContent = `${clock(now)} / ${clock(end)} · ${pose && pose.speed !== null ? pose.speed.toFixed(1) : '–'} m/s${pose && pose.reversing ? ' · lùi' : ''}`;
  let last = -1;
  while (last + 1 < events.length && events[last + 1][0] <= now) last++;
  if (last !== newest || now === 0) {
    newest = last;
    const lines = [...$('log').children];
    lines.forEach((l, i) => { l.classList.toggle('past', i <= last); l.classList.toggle('newest', i === last); });
    // Tự cuộn riêng khung nhật ký, không dùng scrollIntoView vì nó kéo cả trang trên điện thoại.
    const line = lines[Math.max(last, 0)];
    if (line) $('log').scrollTop = line.offsetTop - ($('log').clientHeight - line.offsetHeight) / 2;
  }
  drawMap(pose);
}

// Nhìn từ trên xuống, Bắc ở trên: ngang màn hình là y (Đông), dọc màn hình là -x.
function drawMap(pose) {
  const canvas = $('map'), w = canvas.clientWidth, h = canvas.clientHeight, ratio = devicePixelRatio || 1;
  if (!w || !h) return;
  if (canvas.width !== Math.round(w * ratio) || canvas.height !== Math.round(h * ratio)) { canvas.width = Math.round(w * ratio); canvas.height = Math.round(h * ratio); }
  const c = canvas.getContext('2d');
  c.setTransform(ratio, 0, 0, ratio, 0, 0); c.clearRect(0, 0, w, h);
  if (!pose) return;
  let north = -Infinity, south = Infinity, east = -Infinity, west = Infinity;
  for (const [, x, y] of points) { north = Math.max(north, x); south = Math.min(south, x); east = Math.max(east, y); west = Math.min(west, y); }
  // Khung nhỏ nhất 4 m: xe đứng yên không bị chia cho 0, rung vài cm cũng không bị phóng to thành đường dài.
  const scale = Math.min((w - 80) / Math.max(4, east - west), (h - 90) / Math.max(4, north - south));
  const sx = y => w / 2 + (y - (east + west) / 2) * scale, sy = x => h / 2 - (x - (north + south) / 2) * scale;
  const line = (list, color, width) => {
    c.beginPath(); list.forEach(([x, y], i) => i ? c.lineTo(sx(y), sy(x)) : c.moveTo(sx(y), sy(x)));
    c.strokeStyle = color; c.lineWidth = width; c.stroke();
  };
  c.lineJoin = c.lineCap = 'round';
  const here = [pose.x, pose.y], place = p => [p[1], p[2]];
  line([here, ...points.slice(pose.i + 1).map(place)], '#46515a', 2);
  line([...points.slice(0, pose.i + 1).map(place), here], '#4a9be0', 4);
  c.font = '13px system-ui, Arial, sans-serif'; c.textAlign = 'left'; c.textBaseline = 'middle';
  for (const s of stops) {
    c.beginPath(); c.arc(sx(s.y), sy(s.x), 7, 0, 2 * Math.PI); c.fillStyle = '#d32626'; c.fill(); c.strokeStyle = '#fff'; c.lineWidth = 2; c.stroke();
    c.fillStyle = '#e8ebed'; c.fillText('dừng khẩn', sx(s.y) + 13, sy(s.x) + 14);
  }
  c.save(); c.translate(sx(pose.y), sy(pose.x)); c.rotate(pose.heading);
  c.beginPath(); c.moveTo(0, -14); c.lineTo(9, 11); c.lineTo(0, 6); c.lineTo(-9, 11); c.closePath();
  c.fillStyle = '#f0b45a'; c.fill(); c.strokeStyle = '#0f1214'; c.lineWidth = 1.5; c.stroke(); c.restore();
  if (pose.reversing) { c.fillStyle = '#f0b45a'; c.textAlign = 'center'; c.fillText('lùi', sx(pose.y), sy(pose.x) - 26); }
  drawScale(c, scale, h);
  c.fillStyle = '#a7b1b8'; c.textAlign = 'center'; c.fillText('Bắc', w - 26, 34);
  c.beginPath(); c.moveTo(w - 26, 8); c.lineTo(w - 20, 23); c.lineTo(w - 32, 23); c.closePath(); c.fill();
}
// Thước dài 1, 2 hoặc 5 nhân lũy thừa của 10 mét, lấy cỡ lớn nhất không quá 120 điểm ảnh.
function drawScale(c, scale, h) {
  const limit = 120 / scale, ten = 10 ** Math.floor(Math.log10(limit)), metres = ten * (limit >= 5 * ten ? 5 : limit >= 2 * ten ? 2 : 1), x = 14, y = h - 14;
  c.beginPath(); c.moveTo(x, y - 6); c.lineTo(x, y); c.lineTo(x + metres * scale, y); c.lineTo(x + metres * scale, y - 6);
  c.strokeStyle = '#a7b1b8'; c.lineWidth = 1.5; c.stroke();
  c.fillStyle = '#a7b1b8'; c.textAlign = 'left'; c.fillText(`${metres} m`, x, y - 16);
}

$('play').onclick = () => setPlaying(!playing);
$('seek').oninput = () => seek(Number($('seek').value));
new ResizeObserver(() => { if (!$('session').hidden) showNow(); }).observe($('track'));

$('refresh').onclick = loadList;
loadList();
