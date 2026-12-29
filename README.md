# Hệ thống điều khiển xe rover qua mạng Wi-Fi dùng PX4

## Mục tiêu dự án
Xây dựng ứng dụng điều khiển và giám sát xe rover qua mạng Wi-Fi.
Xe chạy firmware PX4 và giao tiếp với ứng dụng bằng giao thức MAVLink.
Trong giai đoạn phát triển, xe được mô phỏng bằng PX4 SITL + Gazebo (xe mẫu `gz_rover_ackermann` lái như ô tô, hoặc `gz_r1_rover` vi sai).

## Thành viên thực hiện
- Vũ Duy Dương
- Trương Nhật Hoàng
- Đinh Trần Thảo Phương

## Giảng viên hướng dẫn
TS. Đào Duy Tuấn

## Phương pháp
Agile (Scrum kết hợp các thực hành XP):
- Làm theo từng sprint ngắn. Mỗi sprint hoàn thành một hoặc vài user story.
- Phần nào test tự động được thì viết test trước rồi mới viết code.
- Nhóm tự chạy kiểm thử chấp nhận với xe mô phỏng.
- Story mới chỉ được thêm vào product backlog sau sprint review và retrospective.

## Trạng thái hiện tại
Sprint 7 – US-10 và US-11 đã đạt kiểm thử chấp nhận với xe mô phỏng. Trang lái gộp nút khóa/mở khóa và đưa các thao tác ít dùng vào Menu.
- Lái bằng hai cần gạt hoặc bằng phím, nhiều người dùng, mỗi xe một người lái, người khác chỉ xem.
- Xoay camera trên nóc xe, xem vận tốc, độ nghiêng, hướng xe.
- Lưu các lần lái vào MySQL, phát lại đường chạy cùng nhật ký.

Nhóm đã [thử nghiệm bám lộ trình trong Gazebo](docs/agile/spikes/spike-6-lo-trinh.txt). US-12 chờ chốt tiêu chí và ước lượng trong [product backlog](docs/agile/product-backlog.txt).

### Bản thử Sprint 8 · US-12

Mở **Menu → Lộ trình** trên trang lái. Khi có dữ liệu GPS, người lái chấm tối đa 24 điểm trên lưới, mỗi chặng tối đa 50 m. Chọn **Bỏ cuối** hoặc **Xóa hết** để sửa. Phía trên là Bắc, bên phải là Đông. Mỗi xe có gốc riêng tại vị trí nhận GPS đầu tiên. Bản đồ chỉ biểu diễn tọa độ, chưa có tường hay vật cản.

Thử trong sân Gazebo trống với xe Ackermann. Mở khóa rồi bấm **Tự chạy**. Chạm cần, phím lái, **Lái tay** hoặc **PHANH** để hủy. Nhả rồi điều khiển lại. **DỪNG KHẨN** khóa xe. Khi đến điểm cuối xe tự khóa. Người xem có thể mở bản đồ theo dõi.

- [Hướng dẫn 35 AC của bản web](docs/acceptance/kiem-thu-web.md)
- [Phiếu US-12 đang chờ nghiệm thu](docs/acceptance/US-12-acceptance.txt)

## Tổng quan hệ thống
![Tổng quan hệ thống](docs/diagrams/system-overview/system-overview.svg)

Chú thích ký hiệu và luồng chạy: [docs/diagrams/system-overview/system-overview.txt](docs/diagrams/system-overview/system-overview.txt)

## Quy trình làm việc theo Agile

Một vòng lặp gồm các bước sau. Hết một vòng thì quay lại bước 1 cho sprint tiếp theo.

    [1] Product backlog
          |
    [2] Sprint planning
          |
    [3] Daily Scrum  <-- thực hiện các task
          |
    [4] Kiểm thử chấp nhận
          |
    [5] Sprint review
          |
    [6] Sprint retrospective
          |
          +--> quay lại [1]

### 1. Product backlog – chọn việc cần làm
- Khách hàng (Product Owner) đưa yêu cầu. Mỗi yêu cầu được viết thành user story theo mẫu:
  "Là <vai trò>, tôi có thể <hành động> để <mục đích>."
- Các story được sắp xếp theo độ ưu tiên.
- File: `docs/agile/product-backlog.txt`

### 2. Sprint planning – lên kế hoạch cho sprint
- Chọn story ưu tiên cao nhất cho sprint.
- Viết tiêu chí chấp nhận: khách hàng kiểm tra bằng cách nào, kết quả thế nào thì đạt.
- Chia story thành các task nhỏ. Với mỗi task, ghi rõ phần nào test tự động, phần nào kiểm bằng tay.
- Đặt mục tiêu sprint, gói trong một câu.
- File: `docs/agile/user-stories/US-xx.txt`, `docs/agile/sprints/sprint-xx.txt`

### 3. Thực hiện sprint – làm từng task
Với mỗi task, làm theo thứ tự:
1. Chuyển trạng thái task sang `DOING`.
2. Viết test trước (nếu test tự động được). Chạy `pytest`: test mới phải **fail**.
3. Viết code. Chạy lại `pytest`: toàn bộ test phải **pass**.
4. Commit theo dạng `US-xx/Tx: <nội dung>`.
5. Kiểm tra lại Definition of Done, rồi chuyển task sang `DONE`.
6. Nếu gặp lỗi chưa sửa được, ghi vào `docs/agile/bug-log.txt`.

Trong suốt sprint, nhóm họp ngắn hằng ngày (daily stand-up). Mỗi người trả lời ba câu:
đã làm gì, sẽ làm gì, đang vướng gì.

### 4. Kiểm thử chấp nhận
- Khi tất cả task đã `DONE`, nhóm tự chạy các tiêu chí chấp nhận (AC) với xe mô phỏng theo `docs/acceptance/US-xx-acceptance.txt`.
- Ghi kết quả Đạt/Không đạt cho từng AC vào `docs/agile/sprints/sprint-xx.txt`.

### 5. Sprint review – đánh giá sản phẩm
- Trình diễn phần mềm đã làm được trong sprint.
- Kết luận story có đạt hay không, và ghi lại phản hồi của khách hàng.
- Story đạt thì chuyển trạng thái sang `XONG` trong product backlog.

### 6. Sprint retrospective – đánh giá cách làm
- Điều gì làm tốt, điều gì cần cải thiện, hành động cụ thể cho sprint sau.
- Cùng thống nhất story tiếp theo và thêm vào product backlog.
- File: `docs/agile/sprints/sprint-xx.txt` (phần Retrospective)

### Trạng thái dùng trong tài liệu
| Đối tượng | Các trạng thái |
|---|---|
| Story | `MOI` → `SAN_SANG` → `DANG_LAM` → `XONG` |
| Task  | `TODO` → `DOING` → `DONE` |
| Lỗi   | `MO` → `DANG_SUA` → `DA_SUA` |

## Tài liệu dự án
Thư mục `docs/` chia theo người đọc:
- `docs/agile/`: tài liệu nội bộ của nhóm phát triển (quy trình Scrum).
- `docs/acceptance/`: tài liệu cho khách hàng / Product Owner tự chạy kiểm thử chấp nhận.
- `docs/diagrams/`: các lưu đồ, sơ đồ dùng trong dự án; mỗi sơ đồ một thư mục gồm nguồn `.mmd`, ảnh `.svg`, chú thích `.txt`.

| File | Nội dung |
|---|---|
| `docs/agile/product-backlog.txt` | Danh sách user story theo thứ tự ưu tiên và trạng thái |
| `docs/agile/definition-of-done.txt` | Điều kiện để task và story được tính là xong |
| `docs/agile/bug-log.txt` | Nhật ký lỗi |
| `docs/agile/user-stories/US-xx.txt` | Chi tiết từng story: tiêu chí chấp nhận, task, yêu cầu test |
| `docs/agile/sprints/sprint-xx.txt` | Mục tiêu sprint, sprint backlog, kết quả review và retrospective |
| `docs/acceptance/US-xx-acceptance.txt` | Thủ tục kiểm thử chấp nhận từng story: lệnh chạy, kết quả mong đợi cho từng AC |
| `docs/agile/use-cases.txt` | 4 use case của app cửa sổ (tới Sprint 4), chưa cập nhật theo app web |
| `docs/diagrams/system-overview/` | Sơ đồ tổng quan hệ thống |
| `docs/diagrams/use-case/` | Sơ đồ use case |
| `docs/diagrams/class/` | Sơ đồ lớp theo 4 tầng; `class.txt` là hợp đồng API đầy đủ |
| `docs/diagrams/activity-main-loop/` | Sơ đồ hoạt động một vòng lặp của app |
| `docs/diagrams/sequence/` | Sơ đồ tuần tự: mở khóa, lái, dừng khẩn |
| `docs/diagrams/state/` | Sơ đồ trạng thái kết nối và lái xe |

## Môi trường
- Ubuntu, VS Code
- PX4-Autopilot (PX4 SITL + Gazebo), đặt ở `~/PX4-Autopilot`
- Python 3
- MySQL 8, chỉ cần khi muốn lưu và xem lại lịch sử lái

## Cài đặt (lần đầu sau khi clone)

    git clone https://github.com/wenxizhabg/rover-control-by-PX4
    cd rover-control-by-PX4
    python3 -m venv venv
    source venv/bin/activate
    pip install -r requirements.txt

Biên dịch PX4 một lần, mất vài phút:

    cd ~/PX4-Autopilot && make px4_sitl

Tạo database lịch sử (chạy lại không mất dữ liệu):

    sudo apt install mysql-server
    sudo mysql < db/schema.sql

Thông tin kết nối MySQL đổi bằng biến môi trường `ROVER_DB_HOST`, `ROVER_DB_PORT`, `ROVER_DB_USER`, `ROVER_DB_PASSWORD`, `ROVER_DB_NAME`.

## Chạy test

    pytest          # tóm tắt: mỗi dấu . là một test pass, F là fail
    pytest -v       # hiện tên từng test và PASSED/FAILED

Kết quả đạt: dòng cuối báo toàn bộ `passed`, không có `failed`.


## Chạy app
Mở hai terminal ở thư mục gốc của repo.

### Thử nhanh trang web, không cần PX4

    source venv/bin/activate
    python -m rover --demo

Có 2 xe giả, không có camera.

### Terminal 1: mô phỏng

    sim/sim.sh                    # 2 xe ackermann (lái như ô tô)
    MAP=yard sim/sim.sh           # sân 36 × 36 m có biển chỉ hướng, dùng để thử camera
    MAP=city sim/sim.sh           # chạy trong thành phố; lần đầu tải mẫu nhà, cây 2-4 phút, cần Internet
    sim/sim.sh 1 gz_r1_rover      # 1 xe vi sai Aion R1, quay tại chỗ được

Trong sân `yard`, hai xe xuất phát hướng Đông (E xanh dương). Bên trái là Bắc (N đỏ), bên phải là Nam (S cam), phía sau là Tây (W xanh lá). Vạch trắng ngang đánh dấu điểm xuất phát. Tường màu bao quanh sân có va chạm.

Chờ dòng `Ctrl+C để tắt tất cả.` rồi mới bật máy chủ. Các biến khác (tắt camera, không mở cửa sổ Gazebo) ghi ở đầu file `sim/sim.sh`.

Nếu báo có Gazebo khác đang chạy: `pkill -f "gz sim"`.

### Terminal 2: máy chủ

    source venv/bin/activate
    python -m rover ackermann ackermann     # mỗi xe một tên, đúng thứ tự và số xe đang bật
    python -m rover r1                      # khi mô phỏng là xe r1

Tên phải khớp với xe trong Gazebo: cùng một mức lái, xe ackermann hiểu là góc bẻ bánh trước, xe r1 hiểu là tốc độ quay. Thông số từng xe nằm ở `PROFILES` trong `rover/core/vehicle.py`.

Thêm `--no-db` để không lưu lịch sử. MySQL chưa chạy thì vẫn lái được, chỉ không xem được lịch sử.

Tiến trình camera dùng `/usr/bin/python3` và cần nhập được `gz.transport13`, `gz.msgs10` và `PIL.Image`. Nếu các thư viện này nằm trong môi trường Python khác, đặt `ROVER_CAMERA_PYTHON` trỏ tới file thực thi Python của môi trường đó trước khi bật máy chủ.

### Mở trang
- Trên máy đang chạy: `http://localhost:8000`
- Điện thoại chung Wi-Fi: địa chỉ máy chủ in ra, dạng `http://<IP máy>:8000`, cầm ngang để lái. Trên iPhone muốn toàn màn hình thì thêm trang vào màn hình chính rồi mở từ biểu tượng.
- Lịch sử các lần lái: `http://localhost:8000/history`

App chưa có mật khẩu, nên chỉ dùng trong mạng nội bộ, không mở cổng 8000 ra Internet.

## Cách lái
Nhập tên, chọn xe, bấm **Lái** rồi **Mở khóa**.

Khi có hình, người lái vuốt hoặc kéo chuột trên hình để nhìn quanh xe, kéo lên để ngẩng và kéo xuống để cúi (tối đa 30°). Có thể giữ cần bằng một ngón và vuốt bằng ngón khác. Bấm **Nhìn thẳng** để đưa camera về phía trước. Mọi người xem cùng xe thấy cùng góc nhìn.

| Thao tác | Cần gạt, nút | Phím (máy tính) |
|---|---|---|
| Tiến / lùi | cần ga bên trái, buông tay thì đứng yên; lùi tối đa 25% | giữ `W` / `S`, nhả thì ga giảm dần về 0 |
| Rẽ trái / phải | cần lái bên phải, buông tay thì về giữa | giữ `A` / `D` |
| Phanh: ga và lái về 0 ngay | PHANH | giữ `Space` |
| Dừng khẩn: về 0 và khóa xe, mở khóa lại mới chạy | DỪNG KHẨN | `X` |

Xe tự khóa khi người lái chuyển tab, khóa màn hình hoặc mất mạng. Chỉ bấm sang cửa sổ khác thì ga về 0, xe không khóa.

## Cấu trúc code
MVC kết hợp 4 tầng; tầng trên gọi tầng dưới, không gọi ngược lại. Chi tiết API: [docs/diagrams/class/class.txt](docs/diagrams/class/class.txt).

    rover/
    ├── __main__.py            python -m rover -> chạy máy chủ web
    ├── web/                   Tầng 1
    │   ├── static/            View: trang lái và trang lịch sử, chỉ vẽ và gửi thao tác
    │   ├── controller.py      Controller: nhận tin WebSocket, chuyển vào đúng xe
    │   ├── history_api.py     đọc lịch sử qua HTTP
    │   ├── camera.py          gửi hình camera ra trang
    │   └── server.py          nơi duy nhất tạo driver, chạy vòng lặp 30 lần / giây
    ├── core/                  Tầng 2, không dùng pymavlink, aiohttp, MySQL
    │   ├── vehicle_model.py   Model: mỗi xe một VehicleModel, giữ quyền lái và mọi quy tắc an toàn
    │   ├── vehicle.py         LinkMonitor (kết nối), ArmControl (mở / khóa), DriveController (ga, lái), VehicleProfile
    │   ├── activity.py        ghi nhật ký xe đang chạy thế nào
    │   └── model.py           kiểu dữ liệu dùng chung
    ├── hal.py                 Tầng 3  interface: VehicleLink, DriveHistory, CameraSource
    └── drivers/               Tầng 4  MAVLink, xe giả, MySQL, camera Gazebo
    db/                        bảng MySQL
    sim/                       script mô phỏng, bản đồ
    tests/                     test tự động; fakes.py, mavlink_sim.py là giả lập dùng chung

## Nguồn và giấy phép bản đồ thành phố

| Phần | Nguồn | Giấy phép |
|---|---|---|
| Bố cục (`sim/worlds/city.sdf`) | `small_city.world`, github.com/leonhartyao/gazebo_models_worlds_collection | GPL-3.0 |
| Nhà, cây, ô tô | Gazebo Fuel, OpenRobotics (máy tự tải, không chép vào repo) | CC0 1.0 |
| Mặt đất, ánh sáng | PX4-Autopilot, `rover.sdf` | BSD-3-Clause |

## Quy ước đặt tên (theo PEP 8)

| Loại tên | Kiểu | Ví dụ |
|---|---|---|
| Class | PascalCase (viết hoa chữ đầu mỗi từ) | `VehicleInfo` |
| Hàm, biến, tham số | snake_case (viết thường, nối bằng `_`) | `parse_heartbeat`, `system_id` |
| Module, tên file | snake_case | `mavlink.py` |
| Hằng số | CHỮ_HOA, nối bằng `_` | `DEFAULT_TIMEOUT` |
| File test, hàm test | bắt đầu bằng `test_` | `test_vehicle.py`, `test_1_initial_state_is_waiting` |

- Mỗi file, class, hàm có docstring `"""..."""` ở dòng đầu: nói nó dùng để làm gì (file test ghi thêm thuộc story/task nào, ví dụ `"""US-01/T3: ..."""`).
- Hàm, biến của thư viện ngoài (ví dụ `get_srcSystem()` của pymavlink) giữ nguyên tên gốc.
- Comment `#` dùng để giải thích các dòng code bên trong: dòng này làm gì, vì sao.
- Docstring và comment: mỗi đoạn viết trên một dòng, không tự xuống hàng (bật `Alt+Z` trong VS Code để tự xuống dòng khi đọc).
