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
Sprint 7 đã hoàn thành. Bản web hỗ trợ xoay camera, tự hành theo lộ trình
trên ảnh sân Gazebo và xem lại hành trình thực tế đã lưu.
Xem [Sprint Backlog](docs/agile/sprints/sprint-07.txt) để đối chiếu kết quả.

## Bắt đầu với bản web

Thực hiện lần lượt các bước dưới đây sau khi tải mã nguồn. Các lệnh
chạy trong terminal trên máy cài PX4 và Gazebo. Điện thoại chỉ cần mở
trang web qua cùng mạng Wi-Fi.

### Chuẩn bị môi trường
- Ubuntu, VS Code
- PX4-Autopilot (PX4 SITL + Gazebo)
- Python 3 với môi trường ảo. Driver camera và hướng mô phỏng dùng
  `/usr/bin/python3` có Gazebo Transport; bộ đọc JPEG cần Pillow trong
  Python hệ thống.
- MySQL 8 nếu cần ghi và xem lịch sử phiên.

### 1. Clone và cài Python

    git clone https://github.com/wenxizhabg/rover-control-by-PX4.git
    cd rover-control-by-PX4
    python3 -m venv venv
    source venv/bin/activate
    pip install -r requirements.txt

### 2. Chuẩn bị PX4

Nếu PX4 chưa được build cho Gazebo Ackermann, chạy
`make px4_sitl gz_rover_ackermann` trong thư mục PX4-Autopilot. Thoát phiên
mô phỏng đó sau khi build để bản web tự mở sân. Nếu mã nguồn PX4 ở vị trí
khác `~/PX4-Autopilot`, đặt `PX4_DIR` trước lệnh chạy web.

### 3. Chạy mô phỏng và máy chủ web

Kết thúc phiên PX4 cũ trước khi mở sân. Chạy từ thư mục vừa clone:

```bash
source venv/bin/activate
bash sim/sim.sh python -m rover.web.server ackermann
```

Mở `http://localhost:8000` trên máy chủ hoặc `http://<IP-máy-chủ>:8000`
trên thiết bị cùng Wi-Fi. Yard là mặc định. Dùng `MAP=city` để mở City,
`HEADLESS=1` để chạy Gazebo ở chế độ máy chủ, hoặc `CAMERAS=0` để tắt
camera. Lần đầu mở City có thể cần Internet để tải tài nguyên Gazebo Fuel.
Khi đổi sân, khóa xe, dừng lệnh hiện tại bằng `Ctrl+C`, rồi chạy lại.

Sân SDF tùy chỉnh dùng đường dẫn tuyệt đối trong `MAP`. Nếu tên sân chưa
có phạm vi ảnh cấu hình sẵn, đặt `ROVER_MAP_BOUNDS` theo thứ tự
tây, nam, đông, bắc, tính bằng mét trong hệ Gazebo. Ví dụ:

```bash
MAP=/duong/dan/san.sdf ROVER_MAP_BOUNDS=-30,-30,30,30 bash sim/sim.sh python -m rover.web.server ackermann
```

### 4. Lái xe và xoay camera

Nhập tên rồi tạo xe để lái, hoặc chọn xe đang có để xem. Người lái bấm
**Mở khóa** rồi dùng hai cần hoặc W/A/S/D. Space để phanh, X để dừng khẩn.
Trên điện thoại, dùng các nút trên màn hình. **Toàn màn hình** xuất hiện
khi trình duyệt hỗ trợ.

Kéo trực tiếp trên ảnh bằng chuột hoặc cảm ứng để xoay camera. Camera xoay
ngang 360° và theo chiều dọc trong phạm vi ±30°. Bấm **Về phía trước**
để đưa camera về góc nhìn ngang sát nóc. La bàn và mũi tên bản đồ
theo hướng đầu xe, độc lập với góc camera. Nguồn camera Ackermann có độ
phân giải 1600×900 và được cấu hình ở 30 FPS. Số ảnh nhận được tùy tốc độ
mô phỏng và trình duyệt.

### 5. Tự hành trên bản đồ

1. Mở **Bản đồ**, chạm hoặc bấm trên ảnh sân để thêm điểm. Dùng **Bỏ điểm
   cuối** hoặc **Xóa lộ trình** để sửa đường.
2. Chọn đoạn đường trống. Nếu xe đang khóa, bấm **Mở khóa xe** rồi chờ
   PX4 xác nhận. Bấm **Bắt đầu** để chạy theo thứ tự các điểm.
3. Theo dõi điểm đang bám và lý do dừng trên bản đồ. **Hủy tự hành** hoặc
   **Phanh** đưa ga và lái về 0. **Dừng khẩn** đồng thời yêu cầu khóa xe.
4. Khi tới đích, chờ xe khóa và GPS xác nhận đứng yên. Mở khóa lại rồi
   bấm **Bắt đầu** để chạy lượt tiếp theo nếu cần.

Khi mở bản đồ, đồng hồ và nhật ký nhường chỗ cho vùng ảnh. Các nút Phanh
và Dừng khẩn vẫn có thể thao tác. Lộ trình tự hành dùng đường trống,
không có chức năng tự tránh vật cản.

### 6. Lưu và xem lại lịch sử bằng MySQL

Để lưu lịch sử, khởi động MySQL cục bộ và thiết lập một lần sau khi clone.
Kích hoạt venv rồi chạy lệnh sau.
Lệnh cần quyền `sudo mysql` và lưu cấu hình cá nhân ngoài repo.

```bash
python -m rover.drivers.mysql_setup
```

Sau đó chạy máy chủ web như bình thường. Máy chủ tự tạo hoặc nâng cấp bảng
lịch sử. Cấu hình nằm trong `~/.config/rover-control/mysql.ini` hoặc thư mục
`XDG_CONFIG_HOME` tương ứng. Khi dùng MySQL đã cấu hình riêng, các biến
`ROVER_DB_*` được ưu tiên. Tài khoản cần quyền tạo hoặc sửa bảng nếu schema
chưa đầy đủ.

Lái rồi bấm **Rời xe** và chờ hoàn tất phiên. Mở **Xem lại đường đi** từ
sảnh hoặc vào `/history`. Trang mở phiên đã kết thúc mới nhất. Chọn phiên
khác trong danh sách, bấm **Phát lại** hoặc kéo thanh thời gian. Đường ngắn
được phóng trên ảnh sân của phiên. Bấm **Toàn sân** để xem toàn bộ ảnh.
Phiên cũ thiếu ảnh, gốc hoặc mẫu hành trình vẫn xem được thông tin phiên.

Dùng `bash sim/sim.sh python -m rover.web.server ackermann --no-db` khi
chạy thử không ghi lịch sử.

## Tổng quan hệ thống web

![MVC và bốn tầng của bản web](docs/diagrams/web-overview/web-overview.svg)

Xem [chú thích MVC](docs/diagrams/web-overview/web-overview.txt),
[tổng quan hệ thống web](docs/diagrams/system-overview/system-overview-web.svg),
[sơ đồ use case web](docs/diagrams/use-case/use-case-web.svg),
[luồng tự hành và xem lại phiên](docs/diagrams/sequence/sequence-web.svg)
và [mô tả use case](docs/agile/use-cases.txt).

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
| `docs/agile/use-cases.txt` | Use case ứng dụng desktop và bản web đến Sprint 7 |
| `docs/diagrams/system-overview/` | Sơ đồ tổng quan hệ thống |
| `docs/diagrams/use-case/` | Sơ đồ use case |
| `docs/diagrams/class/` | Sơ đồ lớp theo 4 tầng và API contract đầy đủ trong `class.txt` |
| `docs/diagrams/activity-main-loop/` | Sơ đồ hoạt động một vòng lặp của app |
| `docs/diagrams/sequence/` | Sơ đồ tuần tự: mở khóa, lái, dừng khẩn |
| `docs/diagrams/state/` | Sơ đồ trạng thái kết nối và lái xe |

## Chạy kiểm thử tự động

    pytest tests spikes/web -q
    pytest -v       # hiện tên từng test và PASSED/FAILED

Kết quả đạt: dòng cuối báo toàn bộ `passed`, không có `failed`.


## Bật và tắt mô phỏng cho ứng dụng desktop

### Bật
Mở một terminal riêng cho mô phỏng (giữ nguyên terminal này trong suốt quá trình làm việc):

    cd ~/PX4-Autopilot
    make px4_sitl gz_rover_ackermann     # xe lái như ô tô (mặc định của app)
    make px4_sitl gz_r1_rover            # hoặc: xe vi sai Aion R1, quay tại chỗ được

- Lần đầu chạy sẽ biên dịch PX4, mất vài phút. Những lần sau chạy nhanh hơn.
- Bật xong khi: cửa sổ Gazebo hiện xe và terminal hiện dấu nhắc `pxh>`.

### Kiểm tra PX4 đang gửi MAVLink cho ứng dụng
Tại dấu nhắc `pxh>`, gõ:

    mavlink status

Tìm instance có `mode: Onboard` và dòng:

    transport protocol: UDP (14580, remote port: 14540)

Nghĩa là PX4 gửi MAVLink  tới cổng 14540 trên localhost. Đây là cổng ứng dụng của nhóm nghe.
Instance mà có `remote port: 14550` dành cho QGroundControl.

### Tắt
Tại dấu nhắc `pxh>`, gõ `shutdown`, hoặc nhấn `Ctrl+C` trong terminal mô phỏng.

Nếu lần bật sau báo lỗi do Gazebo cũ vẫn còn chạy:

    pkill -9 -f "gz sim"

## Chạy ứng dụng desktop

Kích hoạt môi trường ảo rồi chạy:

    source venv/bin/activate
    python -m rover          # xe gz_rover_ackermann
    python -m rover r1       # xe gz_r1_rover

Tham số là hồ sơ xe, phải khớp với xe đang bật trong Gazebo: cùng một mức lái, xe ackermann hiểu là góc bẻ bánh trước, xe vi sai hiểu là tốc độ quay (HEARTBEAT của hai xe giống nhau nên app không tự nhận ra được). Thông số và số đo của từng xe nằm ở `PROFILES` trong `rover/core/vehicle.py`.

App mở một cửa sổ (pygame) và tự kết nối tới xe: dòng `KẾT NỐI` chuyển từ `WAITING` sang `CONNECTED`. Bấm chuột vào cửa sổ app để cửa sổ nhận phím.

Màn hình in số liệu thô: các trường gốc của HEARTBEAT (`base_mode`, `custom_mode`, `system_status`), LOCAL_POSITION_NED, ATTITUDE, tổng số gói đã nhận, giá trị `send_drive` đang gửi, và nhật ký sự kiện có mốc thời gian (lệnh gửi, COMMAND_ACK `result`, đổi trạng thái kết nối / khóa).

Lái kiểu game: **giữ** phím thì xe chạy, **nhả** thì xe chậm dần rồi dừng.

| Phím | Tác dụng |
|---|---|
| `R` / `F` | mở khóa xe (arm) / khóa xe (disarm) |
| giữ `W` / `S` | tiến / lùi, ga tăng dần như đạp ga (khoảng 1.25 s tới hết ga); đang tiến mà giữ `S` thì phanh trước rồi mới lùi |
| giữ `A` / `D` | rẽ trái / phải; giữ cùng `W` hoặc `S` thì vừa chạy vừa rẽ. Xe ackermann đứng yên chỉ bẻ bánh, không quay; xe r1 quay tại chỗ |
| giữ `Space` | phanh: ga và lái về 0 ngay |
| `X` | dừng khẩn: về 0 ngay, gửi lệnh khóa xe; bấm `R` để chạy lại |
| `Q` | thoát (đóng cửa sổ hoặc `Ctrl+C` cũng thoát) |


## Cấu trúc code

Với bản web, `rover/web/static/` chứa View, `rover/web/controller.py` nhận
thao tác và `rover/web/server.py` ghép driver. `VehicleModel` trong
`rover/core/vehicle_model.py` giữ quyền lái, tự hành và các quy tắc an toàn.
`rover/hal.py` định nghĩa interface; `rover/drivers/` triển khai MAVLink,
Gazebo và MySQL.

Ứng dụng desktop cũng chia bốn tầng. Xem
[API contract của ứng dụng desktop](docs/diagrams/class/class.txt).

    rover/
    ├── __main__.py        python -m rover -> chạy app
    ├── app.py             Tầng 1  ứng dụng: RoverApp (vòng lặp chính), run_app (nơi duy nhất tạo driver)
    ├── core/              Tầng 2  xử lý thuần, không dùng pymavlink, pygame, time
    │   ├── model.py       kiểu dữ liệu dùng chung: LinkState, Action, InputState, VehicleInfo, Heartbeat, ArmAck
    │   ├── vehicle.py     trạng thái xe: LinkMonitor (kết nối), ArmControl (mở / khóa), DriveController (ga, lái), VehicleProfile (thông số lái từng xe)
    │   └── view.py        giao diện: phím -> hành động, nhật ký sự kiện (EventLog), dựng các dòng chữ thô của màn hình
    ├── hal.py             Tầng 3  interface: VehicleLink, Screen, Clock
    └── drivers/           Tầng 4  driver thật
        ├── mavlink.py     MAVLink qua UDP: MavlinkVehicleLink, parse_heartbeat
        └── screen.py      cửa sổ, bàn phím (pygame) và đồng hồ hệ thống
    tests/                 test tự động; fakes.py, mavlink_sim.py là giả lập dùng chung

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
