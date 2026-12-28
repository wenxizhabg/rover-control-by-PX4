#!/bin/bash
# Bật N xe trong cùng một Gazebo:  spikes/web/sim.sh [số xe = 2] [mẫu xe = gz_rover_ackermann]
# Xe thứ i (đếm từ 0) là PX4 instance i, gửi MAVLink tới cổng UDP 14540 + i. Ctrl+C tắt tất cả.
# Bản đồ thành phố:  MAP=city spikes/web/sim.sh     (lần đầu phải tải mẫu nhà, cây, xe: 2-4 phút, cần Internet)
# Camera: xe nào cũng có, chủ đề hình là /camera/<instance>. CAMERAS=1 thì chỉ xe đầu có, CAMERAS=0 thì không xe nào có.
#         CAMERA_SIZE là cỡ hình (mặc định 640x480, gửi nguyên cỡ này lên web). Số hình/giây chỉnh trên trang web.
# Biến tùy chọn: PX4_DIR (mặc định ~/PX4-Autopilot), FIRST (instance đầu tiên), HEADLESS=1 (không mở cửa sổ).
COUNT=${1:-2}
export PX4_SIM_MODEL=${2:-gz_rover_ackermann}
FIRST=${FIRST:-0}
PX4_DIR=${PX4_DIR:-$HOME/PX4-Autopilot}
BUILD=$PX4_DIR/build/px4_sitl_default
CAMERAS=${CAMERAS:-$COUNT}
CAMERA_SIZE=${CAMERA_SIZE:-640x480}
export GZ_IP=127.0.0.1
[ "$PX4_SIM_MODEL" = gz_r1_rover ] && export PX4_SYS_AUTOSTART=4009 || export PX4_SYS_AUTOSTART=51000
[ -x "$BUILD/bin/px4" ] || { echo "Chưa có $BUILD/bin/px4. Chạy một lần: cd $PX4_DIR && make px4_sitl"; exit 1; }
if gz topic -l 2>/dev/null | grep -q '^/world/'; then
    echo "Đang có một Gazebo khác chạy. Tắt nó trước (Ctrl+C ở terminal đó, hoặc: pkill -f 'gz sim')."; exit 1
fi

set -m   # mỗi xe một nhóm tiến trình, để lúc tắt chỉ tắt đúng các tiến trình do script này bật
GROUPS_STARTED=()
trap 'trap - EXIT INT TERM; for g in "${GROUPS_STARTED[@]}"; do kill -TERM -- "-$g" 2>/dev/null; done; sleep 1; for g in "${GROUPS_STARTED[@]}"; do kill -KILL -- "-$g" 2>/dev/null; done; exit 0' EXIT INT TERM

# Bật Gazebo trước, PX4 thấy Gazebo đang chạy thì tự vào. MAP là bản đồ của nhóm (worlds/) hoặc của PX4 (mặc định: rover).
MAP=${MAP:-rover}
source "$(find "$BUILD" -name gz_env.sh | head -1)"
WORLD=$(cd "$(dirname "$0")/worlds" && pwd)/$MAP.sdf
[ -f "$WORLD" ] || WORLD=$PX4_GZ_WORLDS/$MAP.sdf
[ -f "$WORLD" ] || { echo "Không có bản đồ $MAP"; exit 1; }
[ "$MAP" = city ] && echo "Đang mở bản đồ city, lần đầu phải đợi tải mẫu 2-4 phút..."
gz sim -r -s "$WORLD" >/tmp/gz-$MAP.log 2>&1 &
SERVER=$!
GROUPS_STARTED+=($SERVER)
until gz topic -l 2>/dev/null | grep -q "^/world/$MAP/clock"; do
    kill -0 $SERVER 2>/dev/null || { echo "Bản đồ KHÔNG mở được, xem /tmp/gz-$MAP.log"; exit 1; }
    sleep 1
done
if [ -z "$HEADLESS" ]; then
    gz sim -g >/dev/null 2>&1 &
    GROUPS_STARTED+=($!)
fi

# Đặt xe thứ $1 vào Gazebo: xe gốc của PX4 gắn thêm một camera ở đầu xe.
# update_rate là mức cao nhất trang web chọn được: Gazebo chỉ cho giảm từ mức này khi đang chạy.
# PX4 không có sẵn mẫu xe rover kèm camera, nên script tự đặt xe rồi bảo PX4 nối vào (PX4_GZ_MODEL_NAME).
spawn_with_camera() {
    local model=${PX4_SIM_MODEL#gz_} file
    file=$(mktemp --suffix=.sdf)
    cat >"$file" <<SDF
<sdf version="1.9"><model name="${model}_$1">
  <include merge="true"><uri>model://$model</uri></include>
  <link name="camera_link">
    <pose relative_to="base_link">0.4 0 0.25 0 0.05 0</pose>
    <inertial><mass>0.01</mass><inertia><ixx>1e-5</ixx><iyy>1e-5</iyy><izz>1e-5</izz></inertia></inertial>
    <sensor name="camera" type="camera">
      <topic>/camera/$1</topic><update_rate>30</update_rate><always_on>1</always_on>
      <camera><horizontal_fov>1.4</horizontal_fov>
        <image><width>${CAMERA_SIZE%x*}</width><height>${CAMERA_SIZE#*x}</height></image>
        <clip><near>0.05</near><far>300</far></clip></camera>
    </sensor>
  </link>
  <joint name="camera_joint" type="fixed"><parent>base_link</parent><child>camera_link</child></joint>
</model></sdf>
SDF
    gz service -s "/world/$MAP/create" --reqtype gz.msgs.EntityFactory --reptype gz.msgs.Boolean --timeout 5000 \
        --req "sdf_filename: \"$file\", pose: {position: {x: 0, y: $2, z: 0.2}}" >/dev/null 2>&1
    sleep 1
    rm -f "$file"
}

for ((k = 0; k < COUNT; k++)); do
    i=$((FIRST + k))
    LOG=/tmp/px4-xe-$i.log
    if ((k < CAMERAS)); then
        spawn_with_camera "$i" $((k * 3))
        export PX4_GZ_MODEL_NAME=${PX4_SIM_MODEL#gz_}_$i
    else
        unset PX4_GZ_MODEL_NAME
    fi
    (cd "$BUILD" && PX4_GZ_MODEL_POSE="0,$((k * 3)),0.2" exec ./bin/px4 -i "$i" -d) >"$LOG" 2>&1 &
    GROUPS_STARTED+=($!)
    for _ in $(seq 60); do grep -q "Startup script returned" "$LOG" && break; sleep 0.5; done
    grep -q "returned successfully" "$LOG" && echo "Xe $((k + 1)) sẵn sàng: instance $i, UDP $((14540 + i))" || echo "Xe $((k + 1)) KHÔNG lên được, xem $LOG"
done
# Cửa sổ Gazebo nhìn theo xe đầu tiên.
[ -z "$HEADLESS" ] && gz topic -t /gui/track -m gz.msgs.CameraTrack -p "track_mode: FOLLOW, follow_target: {name: '${PX4_SIM_MODEL#gz_}_$FIRST'}, follow_offset: {x: -2, y: -2, z: 2}, follow_pgain: 1.0, track_pgain: 1.0"
echo "Ctrl+C để tắt tất cả."
wait
