// Lưới mét theo GPS của xe. Chuyển đổi cùng một hệ tọa độ khi vẽ và khi chạm.
let mapTransform = null;

function routeAction(action, point) {
  if (isDriver()) send({ type: 'route', action, point, epoch });
}

function addWaypoint(event) {
  if (!mapTransform || !isDriver() || state.target !== null) return;
  const { x, y, scale } = mapTransform;
  const north = (y - event.offsetY) / scale;
  const east = (event.offsetX - x) / scale;
  routeAction('add', [north, east].map(v => Math.round(v * 10) / 10));
}

function drawRoute(s) {
  const panel = $('routePanel');
  if (!s) { panel.hidden = true; mapTransform = null; }
  if (panel.hidden) return;
  const active = s.target !== null;
  const count = s.route.length;
  $('routeTools').hidden = !isDriver();
  $('undoPoint').disabled = $('clearRoute').disabled = active || !count;
  $('runRoute').disabled = !active && (!s.can_drive || !s.position || !count);
  $('runRoute').textContent = active ? 'Lái tay' : 'Tự chạy';
  const canvas = $('routeMap');
  const w = canvas.clientWidth, h = canvas.clientHeight;
  const ratio = window.devicePixelRatio || 1;
  if (canvas.width !== Math.round(w * ratio) || canvas.height !== Math.round(h * ratio)) {
    canvas.width = Math.round(w * ratio);
    canvas.height = Math.round(h * ratio);
  }
  const ctx = canvas.getContext('2d');
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  ctx.clearRect(0, 0, w, h);
  if (!s.position || !w || !h) {
    mapTransform = null;
    $('mapStatus').textContent = 'Đang chờ GPS và hướng xe';
    return;
  }
  const points = [s.position, ...s.route];
  const norths = points.map(p => p[0]), easts = points.map(p => p[1]);
  const top = Math.max(...norths), bottom = Math.min(...norths);
  const left = Math.min(...easts), right = Math.max(...easts);
  let scale = Math.min(w / (right - left + 8), h / (top - bottom + 8), Math.min(w, h) / 32);
  // Giữ lưới cố định khi người lái chấm thêm điểm trong vùng đang thấy.
  const fits = mapTransform && mapTransform.w === w && mapTransform.h === h &&
    points.every(([n, e]) => {
      const u = mapTransform.x + e * mapTransform.scale;
      const v = mapTransform.y - n * mapTransform.scale;
      return u >= 12 && u <= w - 12 && v >= 12 && v <= h - 12;
    });
  const x = fits ? mapTransform.x : w / 2 - (left + right) * scale / 2;
  const y = fits ? mapTransform.y : h / 2 + (top + bottom) * scale / 2;
  if (fits) scale = mapTransform.scale;
  mapTransform = { x, y, scale, w, h };
  const grid = scale < 3 ? Math.ceil(16 / scale) : 4;
  const pitch = grid * scale;
  const last = s.route[count - 1];
  const distance = last ? Math.hypot(last[0] - s.position[0], last[1] - s.position[1]) : null;
  const status = active ? 'Điểm ' + (s.target + 1) + '/' + count :
    count ? count + '/24 điểm' : isDriver() ? 'Chạm để thêm điểm' : 'Đang xem';
  const remaining = last ? ' · Đích ' + distance.toFixed(2) + ' m' : '';
  $('mapStatus').textContent = status + ' · ' + grid + ' m/ô' + remaining;
  ctx.strokeStyle = '#324652';
  ctx.lineWidth = 1;
  ctx.beginPath();
  for (let u = x % pitch; u < w; u += pitch) {
    ctx.moveTo(u, 0);
    ctx.lineTo(u, h);
  }
  for (let v = y % pitch; v < h; v += pitch) {
    ctx.moveTo(0, v);
    ctx.lineTo(w, v);
  }
  ctx.stroke();
  ctx.font = 'bold 13px system-ui';
  ctx.fillStyle = '#c5ddea';
  ctx.textAlign = 'left';
  ctx.fillText('↑ Bắc', 10, 20);
  const project = ([north, east]) => [x + east * scale, y - north * scale];
  const [cx, cy] = project(s.position);
  ctx.strokeStyle = '#64e5cd';
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.moveTo(cx, cy);
  for (const point of s.route.slice(s.target ?? 0)) ctx.lineTo(...project(point));
  ctx.stroke();
  ctx.textAlign = 'center';
  s.route.forEach((point, i) => {
    const [u, v] = project(point);
    ctx.fillStyle = i === s.target ? '#ffbc62' : i < s.target ? '#84949b' : '#64e5cd';
    ctx.beginPath();
    ctx.arc(u, v, 10, 0, 2 * Math.PI);
    ctx.fill();
    ctx.fillStyle = '#101b22';
    ctx.fillText(i + 1, u, v + 4);
  });
  ctx.translate(cx, cy);
  ctx.rotate(s.heading * Math.PI / 180);
  ctx.beginPath();
  ctx.moveTo(0, -12);
  ctx.lineTo(8, 9);
  ctx.lineTo(0, 5);
  ctx.lineTo(-8, 9);
  ctx.closePath();
  ctx.fillStyle = '#fff';
  ctx.strokeStyle = '#0c6fdf';
  ctx.fill();
  ctx.stroke();
}
