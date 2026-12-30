"""US-07a/T4 – thử View trong Chrome với WebSocket và hai con trỏ mô phỏng."""

import shutil
import subprocess
from pathlib import Path

import pytest


STATIC = Path (__file__) .parents [1] / "rover/web/static"
CHROME = shutil .which ("google-chrome") or shutil .which ("chromium")

MOCK = """
const sent = [];
let socket, pulse;
window.WebSocket = class {
  static OPEN = 1;
  readyState = 1;
  bufferedAmount = 0;
  constructor(url) { socket = this; this.url = url; }
  send(text) { if (text !== "ok") sent.push(JSON.parse(text)); }
  close() { this.readyState = 3; this.onclose?.(); }
};
window.setInterval = (fn, ms) => { if (ms === 50) pulse = fn; };
// Con trỏ tổng hợp không có mã phần cứng để Chrome giữ.
Element.prototype.setPointerCapture = () => {};
let fullscreenElement = null;
Object.defineProperties(document, {
  fullscreenEnabled: {value: true},
  fullscreenElement: {get: () => fullscreenElement}
});
document.documentElement.requestFullscreen = async () => {
  fullscreenElement = document.documentElement;
  document.dispatchEvent(new Event('fullscreenchange'));
};
document.exitFullscreen = async () => {
  fullscreenElement = null;
  document.dispatchEvent(new Event('fullscreenchange'));
};
"""

CHECKS = """
(async () => {
try {
  const el = id => document.getElementById(id);
  const check = (ok, label) => { if (!ok) throw Error(label); };
  const controlSocket = socket;
  const incoming = data => controlSocket.onmessage({data: JSON.stringify(data)});
  const last = () => sent.at(-1);
  const key = (code, type='keydown', repeat=false) =>
    window.dispatchEvent(new KeyboardEvent(type, {code, key:'ư', repeat}));
  const point = (id, type, pointerId, pos) => {
    const r = el(id).querySelector('.track').getBoundingClientRect();
    el(id).dispatchEvent(new PointerEvent(type, {pointerId,
      clientX:r.left + pos*r.width, clientY:r.top + pos*r.height}));
  };
  socket.onopen?.();
  incoming({type:'lobby',vehicles:[],pending:false});
  el('name').value = 'An';
  el('create').click();
  check(last().type === 'create' && last().name === 'An', 'AC1 create');
  const state = {type:'state', id:1, vehicle:'Xe 1', driver:'An', role:'driver',
    link:'CONNECTED', armed:false, can_drive:false, epoch:1, log:['<b>Thử</b>']};
  incoming(state);
  point('gas','pointerdown',1,0);
  pulse();
  check(last().throttle === 0, 'AC5 locked');
  el('arm').click();
  check(last().type === 'arm', 'AC5 arm');
  Object.assign(state,{armed:true,can_drive:true,epoch:2});
  incoming(state);
  const frame = el('drive').getBoundingClientRect();
  check(Math.abs(frame.height/innerHeight - 0.8) < .02 &&
    document.documentElement.scrollWidth <= innerWidth &&
    document.documentElement.scrollHeight <= innerHeight, 'AC2 layout ' +
    [frame.height,innerWidth,innerHeight,document.documentElement.scrollWidth,document.documentElement.scrollHeight]);
  const rect = id => el(id).getBoundingClientRect();
  el('fullscreen').click();
  check(document.fullscreenElement && el('fullscreen').textContent === 'Thoát toàn màn hình',
    'enter fullscreen');
  check(rect('fullscreen').right <= innerWidth && rect('estop').right <= innerWidth,
    'fullscreen keeps safety controls visible');
  el('fullscreen').click();
  check(!document.fullscreenElement && el('fullscreen').textContent === 'Toàn màn hình',
    'exit fullscreen');
  check(rect('gauges').left >= rect('brake').right && rect('gauges').right <= rect('steer').left,
    'gauges stay clear of controls');
  check(getComputedStyle(el('camera')).objectFit === 'cover', 'camera fills stage');
  check(rect('gas').right < rect('brake').left && rect('brake').right < rect('steer').left &&
    rect('steer').bottom <= frame.bottom && rect('gas').top >= rect('arm').bottom, 'AC2 controls');
  point('gas','pointerdown',1,.8);
  pulse();
  check(Math.abs(last().throttle) < .01, 'AC3 neutral');
  point('gas','pointermove',1,0);
  point('steer','pointerdown',2,1);
  pulse();
  check(last().throttle === 1 && last().steer === 1, 'AC3 simultaneous');
  point('gas','pointerup',1,0);
  point('steer','pointerup',2,1);
  pulse();
  check(last().throttle === 1 && last().steer === 0, 'AC3 release');
  point('gas','pointerdown',3,1);
  pulse();
  check(last().throttle === -.25, 'AC3 reverse');
  el('brake').click();
  check(last().type === 'zero','AC6 brake');
  incoming({...state,epoch:3});
  point('gas','pointermove',3,0);
  pulse();
  check(last().epoch === 3 && last().throttle === 0, 'AC7 epoch');
  key('KeyW'); key('KeyA'); pulse();
  check(last().type === 'keys' && last().throttle === 1 && last().steer === -1, 'AC4 code');
  key('KeyW','keyup'); key('KeyA','keyup'); pulse();
  check(last().throttle === 0 && last().steer === 0, 'AC4 release');
  key('Space');
  check(last().brake === true, 'AC4 Space');
  incoming({...state,epoch:4});
  key('KeyW','keydown',true); pulse();
  check(last().throttle === 0, 'AC4 repeat');
  key('KeyS'); key('KeyD'); pulse();
  check(last().throttle === -1 && last().steer === 1, 'AC4 reverse');
  window.dispatchEvent(new Event('blur'));
  check(last().type === 'zero' && last().by === 'blur','AC7 blur');
  incoming({...state,epoch:5});
  key('KeyX');
  check(last().type === 'estop', 'AC6 estop');
  incoming({...state,epoch:6});
  incoming({type:'echo',t:performance.now()});
  check(el('rtt').textContent.includes('ms') && el('log').textContent === '<b>Thử</b>'
    && !el('log').querySelector('b'), 'AC8 log');
  Object.defineProperty(document,'hidden',{value:true, configurable:true});
  document.dispatchEvent(new Event('visibilitychange'));
  check(last().type === 'away', 'AC7 away');
  Object.defineProperty(document,'hidden',{value:false});
  incoming({...state,role:'viewer',epoch:7});
  key('KeyX'); pulse();
  check(last().type === 'ping' && !rect('estop').width, 'AC5 viewer');
  incoming({...state,role:'viewer',epoch:7,id:2,roll:12,pitch:6,heading:90,speed:1.5});
  check(socket.url.endsWith('/camera?vehicle=2'), 'camera follows selected vehicle');
  for (const [width, height] of [[1600, 900], [640, 480]]) {
    window.createImageBitmap = async () => {
      const source = document.createElement('canvas');
      source.width = width;
      source.height = height;
      source.close = () => {};
      return source;
    };
    await socket.onmessage({data: new Blob()});
    check(el('camera').width === width && el('camera').height === height && !el('camera').hidden,
      'camera preserves incoming frame size');
  }
  check(el('speed').textContent.includes('1,5') && el('heading').textContent === '90° Đông', 'telemetry');
  check(rect('horizon').right < rect('speed').left && rect('speed').right < rect('compass').left &&
    el('compass').querySelector('svg').getBoundingClientRect().width > 0, 'sample gauge order and visible compass');
  check(el('horizon-card').getAttribute('transform') === 'rotate(-12) translate(0 7.2)' &&
    el('rolltext').textContent === '↔ 12°' && el('pitchtext').textContent === '↕ 6°', 'attitude direction');
  for (const [heading, label] of [[0,'B'], [90,'Đ'], [180,'N'], [270,'T']]) {
    incoming({...state,role:'viewer',epoch:7,id:2,heading,roll:-12,pitch:-6});
    check(el('heading').textContent === heading + '° ' + ({B:'Bắc',Đ:'Đông',N:'Nam',T:'Tây'})[label] &&
      el('compass-card').getAttribute('transform') === 'rotate(' + (-heading) + ')',
      'compass tracks four headings');
    check(el('horizon-card').getAttribute('transform') === 'rotate(12) translate(0 -7.2)',
      'opposite attitude direction');
  }
  for (const [heading, label] of [[359,'359° Bắc'], [359.75,'0° Bắc'], [0,'0° Bắc'], [1,'1° Bắc']]) {
    incoming({...state,role:'viewer',epoch:7,id:2,heading});
    check(el('heading').textContent === label &&
      el('compass-card').getAttribute('transform') === 'rotate(' + (-heading) + ')',
      'compass crosses north with matching numeric and geographic heading');
  }
  incoming({...state,role:'viewer',epoch:7,id:2,speed:null});
  check(el('speed').textContent.includes('—') && el('horizon').classList.contains('unknown'), 'stale telemetry');
  check(el('compass').classList.contains('unknown') && el('heading').textContent === '—' &&
    el('rolltext').textContent === '—' && el('pitchtext').textContent === '—', 'missing gauges');
  const aimState = {...state,id:2,epoch:7,camera_pan:179,camera_tilt:0,heading:90};
  const cameraPoint = (type, pointerType, pointerId, clientX, clientY) =>
    el('camera').dispatchEvent(new PointerEvent(type, {pointerType,pointerId,clientX,clientY}));
  check(el('camera-forward').hidden, 'viewer has no camera control');
  incoming(aimState);
  const center = rect('camera').width / 2;
  const openCameraY = Math.max(rect('camera').top + 100, el('drive').querySelector('header').getBoundingClientRect().bottom + 8);
  check(document.elementFromPoint(center, openCameraY) === el('camera'),
    'camera receives pointer events');
  cameraPoint('pointerdown','mouse',1,center,200);
  cameraPoint('pointermove','mouse',1,0,0);
  check(last().type === 'camera_look' && last().pan > 180 && last().tilt === 30, 'drag camera with mouse');
  cameraPoint('pointerup','mouse',1,0,0);
  cameraPoint('pointerdown','touch',2,center,0);
  cameraPoint('pointermove','touch',2,center + 50,200);
  check(last().type === 'camera_look' && last().pan < 179 && last().tilt === -30, 'drag camera with touch');
  cameraPoint('pointercancel','touch',2,0,0);
  el('camera-forward').click();
  check(last().type === 'camera_look' && last().pan === 0 && last().tilt === 0 &&
    el('heading').textContent === '90° Đông', 'reset view without changing heading');
  socket.close();
  check(el('camera').hidden && el('camera-forward').hidden, 'missing feed disables camera control');
  key('KeyX');
  check(last().type === 'estop', 'emergency stop works with missing feed');
  incoming({...aimState,role:'viewer'});
  const mapState = {...aimState, map_world:'yard', map_position:[0,0], route:[]};
  window.Image = class {
    constructor() {
      const source = document.createElement('canvas');
      source.decode = async () => {};
      return source;
    }
  };
  window.fetch = async () => ({ok:true,json:async () => ({
    world:'yard', bounds:[-34,-34,34,34],
    image:document.createElement('canvas').toDataURL()
  })});
  incoming(mapState);
  await el('map-toggle').onclick();
  check(!el('map-panel').hidden && !el('route-map').hidden, 'show current world map');
  check(!rect('gauges').width && !rect('journal').height, 'map uses space from gauges and journal');
  check(rect('route-map').height >= innerHeight * .42 &&
    Math.abs(rect('route-map').width - rect('route-map').height) < 1,
    'large map stays square (' + rect('route-map').width + '×' + rect('route-map').height + ')');
  check(rect('route-map').bottom <= rect('brake').top &&
    rect('brake').bottom <= innerHeight && rect('estop').bottom <= innerHeight,
    'map leaves safety controls accessible');
  check(rect('route-start').height >= 44, 'map controls support touch');
  const mapContext = el('route-map').getContext('2d');
  let markerAngle;
  const originalRotate = mapContext.rotate.bind(mapContext);
  mapContext.rotate = angle => { markerAngle = angle; originalRotate(angle); };
  for (const heading of [0, 90, 180, 270, 359, 0]) {
    incoming({...mapState,heading});
    check(Math.abs(markerAngle - heading * Math.PI / 180) < 1e-9, 'map marker follows yaw including north crossing');
  }
  const mapRect = rect('route-map');
  const mapClick = (x,y) => el('route-map').dispatchEvent(new MouseEvent('click',{clientX:x,clientY:y}));
  mapClick(mapRect.left + mapRect.width / 2, mapRect.top + mapRect.height / 2);
  check(last().type === 'route_edit' && last().action === 'add' &&
    last().point.every(v => Math.abs(v) <= 68 / Math.min(mapRect.width, mapRect.height)),
    'map center converts to world origin within one displayed pixel');
  mapClick(mapRect.left - 1, mapRect.top);
  check(sent.filter(m => m.type === 'route_edit').length === 1, 'outside image adds no point');
  incoming({...mapState,route:[[0,0],[2,2]]});
  el('route-undo').click();
  check(last().action === 'undo', 'remove last waypoint');
  el('route-clear').click();
  check(last().action === 'clear', 'clear waypoint list');
  incoming({...mapState,heading:null,route:[[0,0],[2,2]]});
  check(el('route-start').disabled, 'missing heading blocks start');
  incoming({...mapState,heading:90,route:[[0,0],[2,2]],route_target:null});
  check(!el('route-start').disabled, 'ready route can start');
  el('route-start').click();
  check(last().type === 'route_start' && last().epoch === mapState.epoch, 'start sends current epoch');
  incoming({...mapState,heading:90,route:[[0,0],[2,2]],route_target:1,route_status:'Đang tự hành.'});
  check(el('map-status').textContent.includes('2/2') && el('route-start').disabled &&
    el('route-undo').disabled && !el('route-cancel').disabled, 'route progress and controls');
  el('route-cancel').click();
  check(last().type === 'route_cancel', 'cancel active route');
  incoming({...mapState,route_target:null,route_status:'Người lái đã hủy lộ trình.'});
  check(el('map-status').textContent.includes('đã hủy'), 'show stop reason');
  incoming({...mapState,role:'viewer'});
  mapClick(mapRect.left + 10, mapRect.top + 10);
  check(last().type === 'route_cancel' && el('route-start').disabled, 'viewer cannot edit or start route');
  const nextRun = {...mapState,epoch:8,armed:false,can_drive:false,route:[[2,2]],route_target:null};
  incoming({...nextRun,stopping:true,can_arm:false});
  check(el('route-start').disabled && el('arm').disabled, 'wait for fresh GPS before offering rearm');
  incoming({...nextRun,can_arm:true,route_status:'Đã tới đích và xe đã đứng yên.'});
  check(!el('route-start').disabled && el('route-start').textContent === 'Mở khóa xe', 'offer to rearm on map');
  el('route-start').click();
  check(last().type === 'arm', 'rearm is an explicit action');
  incoming({...nextRun,epoch:9,can_arm:false,arming:true});
  check(el('route-start').disabled && last().type === 'arm', 'wait for actual arm heartbeat');
  incoming({...nextRun,epoch:10,armed:true,can_drive:true});
  check(!el('route-start').disabled && el('route-start').textContent === 'Bắt đầu', 'ready for second route');
  el('route-start').click();
  check(last().type === 'route_start' && last().epoch === 10, 'second route uses new epoch and explicit start');
  incoming({...mapState,role:'viewer',map_world:'city'});
  check(el('route-map').hidden && el('map-status').textContent.includes('sân'), 'hide map from wrong world');
  await el('map-toggle').onclick();
  check(el('map-panel').hidden && rect('gauges').width && rect('journal').height, 'closing map restores drive view');
  el('exit').click();
  check(last().type === 'exit', 'leave viewer');
  const vehicles = [{id:8,name:'Xe 1',driver:'<b>An</b>'},{id:9,name:'Xe 2',driver:'Bình'}];
  incoming({type:'lobby',vehicles,pending:true});
  check(el('create').disabled && el('vehicles').querySelector('button').disabled, 'pending');
  incoming({type:'lobby',vehicles,pending:false});
  check(el('vehicles').textContent.includes('<b>An</b>') && !el('vehicles').querySelector('b'), 'literal name');
  check(el('vehicles').querySelectorAll('button').length === 2, 'two vehicles');
  el('vehicles').querySelectorAll('button')[1].click();
  check(last().type === 'join' && last().vehicle === 9 && last().name === 'An', 'join vehicle');
  incoming({type:'error',text:'Xe không sẵn sàng hoặc sân đã đầy.'});
  check(!el('create').disabled && el('error').textContent.includes('sân đã đầy'), 'show error');
  controlSocket.close();
  check(!rect('drive').width && el('create').disabled, 'AC7 disconnect');
  document.body.dataset.result = 'ok';
} catch (error) { document.body.dataset.result = String(error); }
})();
"""


@pytest.mark.skipif (not CHROME, reason = "Cần Chrome hoặc Chromium để thử View")
@pytest.mark.parametrize ("size", ["500,780", "667,320", "844,390", "1366,768"])
def test_drive_view (tmp_path, size):
    page = (STATIC / "index.html") .read_text ()
    page = page .replace ('<link rel="stylesheet" href="/static/drive.css">',
                          '<style>' + (STATIC / "drive.css") .read_text () + '</style>')
    page = page .replace ('<script src="/static/route.js"></script>', "")
    page = page .replace ('<script src="/static/drive.js"></script>',
                          '<script>' + MOCK + '</script><script>' + (STATIC / "drive.js") .read_text ()
                          + '</script><script>' + (STATIC / "route.js") .read_text ()
                          + '</script><script>' + CHECKS + '</script>')
    path = tmp_path / "view.html"
    path .write_text (page)
    result = subprocess .run ([CHROME, "--headless", "--disable-gpu", "--no-first-run",
                              "--user-data-dir=" + str (tmp_path / "profile"), "--window-size=" + size,
                              "--dump-dom", path .as_uri ()], capture_output = True, text = True, timeout = 20)
    assert result .returncode == 0, result .stderr [-500:]
    assert 'data-result="ok"' in result .stdout, result .stdout .partition ("<body") [2] [:180]


@pytest.mark.skipif (not CHROME, reason = "Cần Chrome hoặc Chromium để thử lịch sử")
def test_history_draws_only_selected_recorded_samples (tmp_path):
    mock = """
const moves = [];
const lines = [];
const marks = [];
CanvasRenderingContext2D.prototype.moveTo = (x,y) => moves.push([x,y]);
CanvasRenderingContext2D.prototype.lineTo = (x,y) => lines.push([x,y]);
CanvasRenderingContext2D.prototype.arc = (x,y) => marks.push([x,y]);
window.Image = class {
  constructor() {
    const canvas = document.createElement('canvas');
    canvas.decode = async () => {};
    return canvas;
  }
};
const row = {operator:'An',vehicle:'Xe 1',started_at:'2026-12-30 12:00:00',duration_s:6,events:[],
  samples:[{at:'2026-12-30 12:00:01',x:1,y:2,heading:359,speed:0},
           {at:'2026-12-30 12:00:04',x:3,y:4,heading:1,speed:1.2}],
  route:[[99,99]],map:{world:'yard',west:-34,south:-34,east:34,north:34,
    origin_east:0,origin_north:4,image:'data:image/jpeg;base64,anBlZw=='}};
const payloads = {sessions:{sessions:[]},yard:row,city:{...row,
  map:{...row.map,world:'city',origin_north:-2}},old:{...row,map:null},empty:{...row,samples:[]},
  error:{error:'Không đọc được lịch sử.'}};
window.fetch = async path => ({ok:!path.endsWith('error'),json:async () => payloads[path.split('/').at(-1)]});
"""
    checks = """
(async () => {
  try {
    const check = (value, label) => { if (!value) throw Error(label); };
    await openSession('yard');
    check(moves.length === 1 && lines.length === 1 && marks.length === 2, 'recorded samples and two markers');
    check(Math.hypot(lines[0][0]-moves[0][0],lines[0][1]-moves[0][1]) > 100, 'short path zooms by default');
    detail.querySelector('.history-zoom').click();
    check(Math.abs(moves[1][0] - 36/68*700) < 1 && Math.abs(moves[1][1] - 29/68*700) < 1,
      'north and east origin');
    const seek = detail.querySelector('input[type=range]');
    seek.value = '2.5';
    seek.dispatchEvent(new Event('input'));
    check(detail.querySelector('output').textContent.includes('0,6 m/s'), 'seek interpolates recorded speed');
    let frame;
    window.requestAnimationFrame = callback => { frame = callback; return 1; };
    const play = detail.querySelector('.history-controls button');
    play.click();
    frame(performance.now() + 250);
    check(Number(seek.value) > 2.5 && play.textContent === 'Tạm dừng', 'play advances the seek position');
    play.click();
    check(play.textContent === 'Phát lại', 'pause preserves replay state');
    await openSession('city');
    detail.querySelector('.history-zoom').click();
    check(moves.at(-1)[1] > moves[1][1] && detail.textContent.includes('city'), 'correct origin and selected world');
    await openSession('old');
    check(!detail.querySelector('canvas') && detail.textContent.includes('ảnh'), 'old session has no stale plot');
    await openSession('empty');
    check(!detail.querySelector('canvas') && detail.textContent.includes('mẫu'), 'empty session explains missing samples');
    await openSession('error');
    check(!detail.querySelector('canvas') && detail.textContent.includes('Không đọc được lịch sử'), 'database failure');
    payloads.sessions = {sessions:[
      {id:'yard',operator:'An',vehicle:'Xe 1',started_at:row.started_at},
      {id:'old',operator:'An',vehicle:'Xe cũ',started_at:row.started_at}
    ]};
    await load();
    check(list.value === 'yard' && detail.querySelector('.history-play')?.textContent === 'Phát lại',
      'history opens newest session with a visible replay button');
    list.value = 'old';
    await list.onchange();
    check(detail.textContent.includes('thiếu ảnh'), 'session selector explains unavailable replay');
    document.body.dataset.result = 'ok';
  } catch (error) { document.body.dataset.result = String(error); }
})();
"""
    page = (STATIC / "history.html") .read_text ()
    page = page .replace ('<script src="/static/history.js?v=2" defer></script>', "")
    page = page .replace ("</body>", "<script>" + mock + "</script><script>"
                          + (STATIC / "history.js") .read_text () + "</script><script>" + checks + "</script></body>")
    path = tmp_path / "history.html"
    path .write_text (page)
    result = subprocess .run ([CHROME, "--headless", "--disable-gpu", "--no-first-run",
                              "--user-data-dir=" + str (tmp_path / "profile"), "--dump-dom", path .as_uri ()],
                             capture_output = True, text = True, timeout = 20)
    assert result .returncode == 0, result .stderr [-500:]
    assert 'data-result="ok"' in result .stdout, result .stdout .partition ("<body") [2] [:180]
