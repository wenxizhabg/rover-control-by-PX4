'use strict';

let routeMap = null;
let mapRequest = 0;

function closeRouteMap() {
  mapRequest += 1;
  routeMap = null;
  $('map-panel').hidden = true;
  $('drive').classList.remove('map-open');
  $('map-toggle').setAttribute('aria-expanded', 'false');
  $('map-toggle').textContent = 'Bản đồ';
  updateCameraControls();
}

$('map-toggle').onclick = async () => {
  if (!$('map-panel').hidden) {
    closeRouteMap();
    return;
  }
  const request = ++mapRequest;
  $('map-panel').hidden = false;
  $('drive').classList.add('map-open');
  $('map-toggle').setAttribute('aria-expanded', 'true');
  $('map-toggle').textContent = 'Đóng bản đồ';
  updateCameraControls();
  $('map-status').textContent = 'Đang chụp ảnh toàn sân…';
  drawRouteMap();
  try {
    const response = await fetch('/api/map', {cache:'no-store'});
    const data = await response.json();
    if (!response.ok) throw Error(data.error);
    if (!Array.isArray(data.bounds) || data.bounds.length !== 4 ||
        !data.bounds.every(Number.isFinite) || data.bounds[2] <= data.bounds[0] ||
        data.bounds[3] <= data.bounds[1]) throw Error('Thiếu phạm vi quy đổi.');
    const image = new Image();
    image.src = data.image;
    await image.decode();
    if (request !== mapRequest) return;
    routeMap = {...data, image};
    drawRouteMap();
  } catch (error) {
    if (request === mapRequest) $('map-status').textContent = error.message || 'Không đọc được ảnh sân.';
  }
};

function mapMatches() {
  return state && routeMap && routeMap.world === state.map_world;
}

function followingRoute() {
  return Number.isInteger(state?.route_target);
}

function canPrepareRoute() {
  return mapMatches() && state.role === 'driver' && !pending &&
    !followingRoute() && state.map_position && Number.isFinite(state.heading) && state.route?.length;
}

function drawRouteMap() {
  if ($('map-panel').hidden) return;
  const canvas = $('route-map');
  const ready = mapMatches();
  canvas.hidden = !ready;
  const following = followingRoute();
  const editable = ready && state.role === 'driver' && !pending && !following && state.route?.length;
  $('route-undo').disabled = $('route-clear').disabled = !editable;
  const prepared = canPrepareRoute();
  const start = $('route-start');
  start.disabled = !prepared || (!state.can_drive && !state.can_arm);
  start.textContent = prepared && state.arming ? 'Đang mở khóa…' :
    prepared && state.can_arm ? 'Mở khóa xe' : 'Bắt đầu';
  $('route-cancel').disabled = state?.role !== 'driver' || !following || pending;
  if (!ready) {
    if (routeMap) $('map-status').textContent = state?.map_world ? 'Ảnh không khớp sân.' : 'Thiếu quy đổi của sân.';
    return;
  }
  const [west, south, east, north] = routeMap.bounds;
  const ctx = canvas.getContext('2d');
  const pixel = ([x,y]) => [(x - west) / (east - west) * canvas.width, (north - y) / (north - south) * canvas.height];
  ctx.drawImage(routeMap.image, 0, 0, canvas.width, canvas.height);
  const points = (state.route || []).map(pixel);
  ctx.lineWidth = 5;
  ctx.strokeStyle = '#ffe299';
  ctx.beginPath();
  points.forEach(([x,y], i) => i ? ctx.lineTo(x,y) : ctx.moveTo(x,y));
  ctx.stroke();
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.font = 'bold 25px system-ui';
  points.forEach(([x,y], i) => {
    const current = i === state.route_target;
    ctx.fillStyle = current ? '#42e2ef' : '#101a2b';
    ctx.beginPath();
    ctx.arc(x,y,19,0,2 * Math.PI);
    ctx.fill();
    ctx.fillStyle = current ? '#101a2b' : '#ffe299';
    ctx.fillText(i + 1,x,y);
  });
  const progress = following ? `Điểm ${state.route_target + 1}/${points.length}` :
    state.route_status || (state.map_position ? routeMap.world : 'Đang chờ vị trí xe.');
  if ($('map-status').textContent !== progress) $('map-status').textContent = progress;
  if (!state.map_position || !Number.isFinite(state.heading)) return;
  ctx.save();
  ctx.translate(...pixel(state.map_position));
  ctx.rotate(state.heading * Math.PI / 180);
  ctx.fillStyle = '#42e2ef';
  ctx.strokeStyle = '#101a2b';
  ctx.beginPath();
  ctx.moveTo(0,-22);
  ctx.lineTo(15,15);
  ctx.lineTo(-15,15);
  ctx.closePath();
  ctx.stroke();
  ctx.fill();
  ctx.restore();
}

function editRoute(action, point) {
  if (!mapMatches() || state.role !== 'driver' || pending || followingRoute()) return;
  send({type:'route_edit', epoch:state.epoch, action, point});
}

$('route-map').onclick = e => {
  if (!mapMatches()) return;
  const rect = e.currentTarget.getBoundingClientRect();
  const x = (e.clientX - rect.left) / rect.width;
  const y = (e.clientY - rect.top) / rect.height;
  if (x < 0 || x > 1 || y < 0 || y > 1) return;
  const [west,south,east,north] = routeMap.bounds;
  editRoute('add', [west + x * (east - west), north - y * (north - south)]);
};
$('route-undo').onclick = () => editRoute('undo');
$('route-clear').onclick = () => editRoute('clear');
$('route-start').onclick = () => {
  if (!canPrepareRoute()) return;
  if (state.can_drive) send({type:'route_start', epoch:state.epoch});
  else if (state.can_arm) send({type:'arm'});
};
$('route-cancel').onclick = () => {
  if (state?.role === 'driver' && !pending && followingRoute()) send({type:'route_cancel', epoch:state.epoch});
};
