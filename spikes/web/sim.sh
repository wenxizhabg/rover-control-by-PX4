#!/bin/bash
# Bật N xe trong cùng một Gazebo:  spikes/web/sim.sh [số xe = 2] [mẫu xe = gz_rover_ackermann]
# Xe thứ i (đếm từ 0) là PX4 instance i, gửi MAVLink tới cổng UDP 14540 + i. Ctrl+C tắt tất cả.
# Bản đồ thành phố:  MAP=city spikes/web/sim.sh     (lần đầu phải tải mẫu nhà, cây, xe: 2-4 phút, cần Internet)
# Biến tùy chọn: PX4_DIR (mặc định ~/PX4-Autopilot), FIRST (instance đầu tiên), HEADLESS=1 (không mở cửa sổ).
COUNT=${1:-2}
export PX4_SIM_MODEL=${2:-gz_rover_ackermann}
FIRST=${FIRST:-0}
PX4_DIR=${PX4_DIR:-$HOME/PX4-Autopilot}
BUILD=$PX4_DIR/build/px4_sitl_default
export GZ_IP=127.0.0.1
[ "$PX4_SIM_MODEL" = gz_r1_rover ] && export PX4_SYS_AUTOSTART=4009 || export PX4_SYS_AUTOSTART=51000
[ -x "$BUILD/bin/px4" ] || { echo "Chưa có $BUILD/bin/px4. Chạy một lần: cd $PX4_DIR && make px4_sitl"; exit 1; }
if gz topic -l 2>/dev/null | grep -q '^/world/'; then
    echo "Đang có một Gazebo khác chạy. Tắt nó trước (Ctrl+C ở terminal đó, hoặc: pkill -f 'gz sim')."; exit 1
fi

set -m   # mỗi xe một nhóm tiến trình, để lúc tắt chỉ tắt đúng các tiến trình do script này bật
GROUPS_STARTED=()
trap 'trap - EXIT INT TERM; for g in "${GROUPS_STARTED[@]}"; do kill -TERM -- "-$g" 2>/dev/null; done; sleep 1; for g in "${GROUPS_STARTED[@]}"; do kill -KILL -- "-$g" 2>/dev/null; done; exit 0' EXIT INT TERM

# MAP trống thì PX4 tự bật bản đồ rover. Có MAP thì bật bản đồ đó trước, PX4 thấy Gazebo đang chạy sẽ tự vào.
if [ -n "$MAP" ]; then
    WORLD=$(cd "$(dirname "$0")/worlds" && pwd)/$MAP.sdf
    [ -f "$WORLD" ] || { echo "Không có bản đồ $WORLD"; exit 1; }
    source "$(find "$BUILD" -name gz_env.sh | head -1)"
    echo "Đang mở bản đồ $MAP, lần đầu phải đợi tải mẫu 2-4 phút..."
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
fi

for ((k = 0; k < COUNT; k++)); do
    i=$((FIRST + k))
    LOG=/tmp/px4-xe-$i.log
    (cd "$BUILD" && PX4_GZ_MODEL_POSE="0,$((k * 3)),0.2" exec ./bin/px4 -i "$i" -d) >"$LOG" 2>&1 &
    GROUPS_STARTED+=($!)
    for _ in $(seq 60); do grep -q "Startup script returned" "$LOG" && break; sleep 0.5; done
    grep -q "returned successfully" "$LOG" && echo "Xe $((k + 1)) sẵn sàng: instance $i, UDP $((14540 + i))" || echo "Xe $((k + 1)) KHÔNG lên được, xem $LOG"
done
echo "Ctrl+C để tắt tất cả."
wait
