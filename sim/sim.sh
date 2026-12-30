#!/usr/bin/env bash
# Mỗi lần chạy có một sân riêng, tránh xóa mô hình ở phiên Gazebo khác.
set -eo pipefail
# Có thể truyền lệnh chạy cùng môi trường Gazebo, ví dụ sim/sim.sh python -m rover.web.server.
case "${MAP:-yard}" in
    yard|city) map_file="$(dirname "$0")/worlds/${MAP:-yard}.sdf" ;;
    *) map_file="$MAP" ;;
esac
map_file=$(realpath -- "$map_file")
cd "$(dirname "$0")/.."
world_name=$(python -m rover.drivers.gazebo_fleet "$map_file")
export PX4_DIR="${PX4_DIR:-$HOME/PX4-Autopilot}"
build="$PX4_DIR/build/px4_sitl_default"
[[ -x "$build/bin/px4" ]] || { echo "Cần build px4_sitl gz_rover_ackermann trước."; exit 1; }
if pgrep -x px4 >/dev/null; then
    echo "Hãy tắt PX4 đang chạy trước để tránh trùng instance và cổng MAVLink."
    exit 1
fi
source "$build/gz_env.sh"
export GZ_PARTITION="rover_$$_s06" GZ_IP=127.0.0.1 PX4_GZ_WORLD="$world_name"
export GZ_SIM_RESOURCE_PATH="$(dirname "$map_file"):$GZ_SIM_RESOURCE_PATH"
# Một số mẫu Fuel tham chiếu ảnh bằng tên file thay vì URI đầy đủ.
if [[ "$world_name" == city ]]; then
    for textures in "$HOME"/.gz/fuel/fuel.gazebosim.org/openrobotics/models/*/*/materials/textures; do
        [[ -d "$textures" ]] && GZ_SIM_RESOURCE_PATH+=":$textures"
    done
fi
echo "Đang mở $world_name."
if [[ "$world_name" == city ]]; then
    echo "Lần đầu mở City có thể cần Internet để tải tài nguyên Gazebo Fuel."
fi
flags=()
if [[ "$HEADLESS" == 1 ]]; then flags=(-s); fi
setsid gz sim -r "${flags[@]}" "$map_file" &
world=$!
trap 'kill -TERM -- "-$world" 2>/dev/null || true; wait "$world" || true' EXIT
for i in {1..300}; do
    kill -0 "$world" || exit 1
    if gz service -l | grep -Fx "/world/$world_name/create" >/dev/null; then
        echo "Gazebo đã sẵn sàng, GZ_PARTITION=$GZ_PARTITION."
        if (( $# )); then
            "$@"
        else
            wait "$world"
        fi
        exit
    fi
    sleep 1
done
echo "Gazebo chưa sẵn sàng."
exit 1
