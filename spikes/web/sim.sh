#!/usr/bin/env bash
# Mỗi lần chạy có một sân riêng, tránh xóa mô hình ở phiên Gazebo khác.
set -eo pipefail
cd "$(dirname "$0")/../.."
export PX4_DIR="${PX4_DIR:-$HOME/PX4-Autopilot}"
build="$PX4_DIR/build/px4_sitl_default"
[[ -x "$build/bin/px4" ]] || { echo "Cần build px4_sitl gz_rover_ackermann trước."; exit 1; }
if pgrep -x px4 >/dev/null; then
    echo "Hãy tắt PX4 đang chạy trước để tránh trùng instance và cổng MAVLink."
    exit 1
fi
source "$build/gz_env.sh"
export GZ_PARTITION="rover_$$_spike2" GZ_IP=127.0.0.1 PX4_GZ_WORLD=rover
flags=()
if [[ "$HEADLESS" == 1 ]]; then flags=(-s); fi
setsid gz sim -r "${flags[@]}" "$PX4_GZ_WORLDS/rover.sdf" &
world=$!
trap 'kill -TERM -- "-$world" 2>/dev/null || true; wait "$world" || true' EXIT
for i in {1..30}; do
    kill -0 "$world" || exit 1
    if gz service -l | grep -Fx '/world/rover/create' >/dev/null; then
        python spikes/web/server.py --fleet
        exit
    fi
    sleep 1
done
echo "Gazebo chưa sẵn sàng."
exit 1
