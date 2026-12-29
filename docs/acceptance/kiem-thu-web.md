# Kiểm thử ứng dụng web Rover

Dùng trên máy chạy PX4 SITL và Gazebo. Chuẩn bị hai trình duyệt hoặc hai điện thoại cùng Wi-Fi. Dùng tên khác nhau cho từng trang. Muốn kiểm tra hai xe và một người xem cùng lúc cần ba trang.

## 1. Chuẩn bị

Ở thư mục dự án, kiểm tra phiên bản đang thử và chạy test tự động.

```bash
cd ~/rover-control-by-PX4
git status -sb
git rev-parse --short HEAD
source venv/bin/activate
python -m pytest -q
```

Ghi lại kết quả thực tế. Chạy trên đúng nhánh đang thử. Các phiếu Sprint 6 và 7 lưu kết quả cũ. Dùng [bảng kết quả trống](ket-qua-web.csv) để ghi lần kiểm mới. Mỗi dòng tương ứng một AC. Không ghi đè kết quả nghiệm thu trước.

**Terminal A** dùng cho mô phỏng. Chờ hai xe sẵn sàng và dòng “Ctrl+C để tắt tất cả”.

```bash
cd ~/rover-control-by-PX4
MAP=yard sim/sim.sh
```

**Terminal B** dùng cho máy chủ. Để kiểm tra lịch sử US-09, cài MySQL 8 nếu máy chưa có, rồi tạo bảng trên máy thử.

```bash
cd ~/rover-control-by-PX4
sudo apt install mysql-server
sudo systemctl start mysql
sudo mysql < db/schema.sql
source venv/bin/activate
export ROVER_CAMERA_PYTHON="$PWD/venv/camera/bin/python"
python -m rover ackermann ackermann
```

Biến môi trường trên dùng cho máy dự án có venv/camera riêng. Máy khác có thể dùng Python hệ thống nếu nhập được gz.transport13, gz.msgs10 và PIL.Image. Nếu chưa có MySQL, thử các phần khác bằng `python -m rover ackermann ackermann --no-db`.

**Trình duyệt** mở http://localhost:8000. Điện thoại dùng địa chỉ IP Terminal B in ra, cầm ngang. A và B chọn Xe 1, C chọn Xe 2. A bấm Lái, chờ kết nối, bấm Mở khóa. B quan sát. Chỉ thử trong mô phỏng, dùng khoảng sân trống, dừng trước khi chạm tường.

## 2. Kiểm 35 tiêu chí theo thứ tự

### US-07 · Lái và quyền điều khiển

1. Kiểm tra trên máy tính và điện thoại ngang. Phía trên có hình, hai cần, phía dưới là nhật ký, không phải cuộn.
2. Đẩy ga rồi buông, cần ga giữ vị trí. Buông cần lái, cần về giữa. Kéo hai cần cùng lúc. PHANH đưa ga về 0. Lùi tối đa 25%. Khóa xe rồi thử kéo cần.
3. Giữ W+A, nhả, thử S, Space và X. Kiểm tra cần trên màn hình và chuyển động xe.
4. Đang chạy, A bấm DỪNG KHẨN. Kiểm tra trạng thái khóa và nhật ký. B bấm X không ảnh hưởng xe.
5. Chạy lại từng lần rồi chuyển tab, khóa màn hình, ngắt Wi-Fi, bấm sang cửa sổ khác. Ba ca đầu phải khóa, mất tiêu điểm đơn thuần đưa ga về 0. Dừng Terminal A bằng Ctrl+C, chờ trên 3 giây rồi mở lại để kiểm mất và khôi phục tín hiệu. Xe không tự tăng ga lại.
6. A và C lái độc lập. B chỉ nhận được quyền sau khi A nhả lái và Xe 1 dừng, khóa.
7. Trên điện thoại thử cả lái và dừng khẩn, ghi RTT trung vị và p95.

[Phiếu US-07](US-07-acceptance.txt)

### US-08 · Hình và số liệu

1. A và B cùng xem Xe 1. Đối chiếu chuyển động trên hình với Gazebo.
2. A vào Menu đổi 5 rồi 30 hình/s. Kiểm tra cả hai trang, B không đổi được.
3. Dừng mô phỏng và máy chủ bằng Ctrl+C ở từng terminal. Chạy lại Terminal A với `CAMERAS=0 MAP=yard sim/sim.sh`, sau đó bật lại máy chủ. Kiểm tra báo thiếu hình, ga, lái, dừng khẩn. Kết hợp US-11 AC6.
4. Đổi sang `MAP=rover sim/sim.sh` và khởi động lại máy chủ. Dùng mã đo AC4 trong phiếu dưới với `venv/camera/bin/python /tmp/toc_do.py`. Chênh tốc độ tối đa 0,2 m/s. Khi phanh và dừng hẳn hiện 0, mất tín hiệu hiện dấu gạch.
5. Dùng hai lệnh tạo dốc AC5 trong phiếu với world rover. Khi đứng trên mặt phẳng sai số trong ±2°. Dốc trái cho roll khoảng 3–8°, dốc thẳng cho pitch 8–11°. Xem chân trời giả.
6. Xe ban đầu nhìn Đông. Rẽ phải trọn vòng, la bàn lần lượt qua Nam, Tây, Bắc rồi trở lại Đông.

[Phiếu US-08 và lệnh đo](US-08-acceptance.txt)

### US-09 · Lịch sử MySQL

1. Dùng hai tên lái lần lượt, nhả lái và đợi xe dừng. Mở http://localhost:8000/history kiểm tra tên, xe, giờ, thời lượng, lý do và thứ tự mới nhất trước.
2. Phát lại lượt có rẽ trái và phải. Thử tạm dừng, kéo thanh thời gian, tiếp tục.
3. Đối chiếu thời điểm dừng khẩn, vị trí mũi tên và dòng nhật ký.
4. Chỉ trên MySQL dành riêng cho thử nghiệm, chạy `sudo systemctl stop mysql`. Lái thêm 30 giây và mở lịch sử để xem thông báo lỗi. Chạy `sudo systemctl start mysql`, đợi ghi bù, kiểm tra lại lịch sử.
5. A tiếp tục lái trong khi B phát lại lượt cũ. Xe A phải phản hồi liên tục theo thao tác của A.

[Phiếu US-09](US-09-acceptance.txt)

### US-10 · Bố cục và menu

1. Kiểm tra hai cần, PHANH, DỪNG KHẨN, một nút khóa và Menu.
2. Bấm Mở khóa rồi Khóa. Nhãn đổi theo phản hồi PX4.
3. Thử Nhả lái, Đổi xe, Toàn màn hình, FPS, Lộ trình. Bấm ra ngoài để đóng menu.
4. Mở menu khi xe chạy chậm. Kiểm tra lái, phanh và dừng khẩn.
5. Kiểm tra giao diện B khi đang xem và khi A nhả quyền. Kiểm lại US-07 AC2–AC5.

[Phiếu US-10](US-10-acceptance.txt)

### US-11 · Camera xoay

Khởi động lại hai terminal với MAP=yard. Xe 1 ban đầu hướng Đông.

1. Kiểm tra hình từ nóc, thân xe che tối đa 1/4, chạy đều không rung. Ghi FPS, RTF với hai xe.
2. Kéo chuột và vuốt một vòng. Từ E xanh dương nhìn sang trái qua N đỏ, W xanh lá, S cam rồi E. Kiểm tra ngẩng/cúi giới hạn ±30° và hình B.
3. Khi lệch, bấm Nhìn thẳng. Kiểm tra nút ẩn và hình về phía trước.
4. B vuốt trên hình. Góc camera không đổi.
5. A giữ ga, ngón khác xoay rồi bấm DỪNG KHẨN. Xe giữ hướng khi xoay và khóa khi dừng.
6. Dùng kịch bản mất camera US-08 AC3. Sau đó bật lại camera.

[Phiếu US-11](US-11-acceptance.txt)

### US-12 · Lộ trình

1. A mở Menu → Lộ trình, kiểm tra vị trí, thêm, bỏ cuối, xóa hết.
2. Từ chỗ xuất phát, chọn điểm cách xe 8 m sang phải rồi điểm cách điểm đầu 6 m xuống dưới. Bấm Mở khóa → Tự chạy. Kiểm thứ tự, khoảng cách và khóa cuối đường.
3. Từng lần dùng cần, phím, PHANH hoặc Lái tay để hủy.
4. Dừng khẩn, mở khóa lại. Xe đứng yên.
5. Chuyển tab, khóa màn hình và mất Wi-Fi từng lần. Kiểm tra từ B.
6. B xem được đường, không được chạy hoặc sửa.

[Phiếu US-12, cách đo và ghi kết quả](US-12-acceptance.txt)

## 3. Kịch bản demo 5 phút

| Thời gian | Thao tác | Điều cần chỉ trên màn hình |
|---|---|---|
| 0:00–0:45 | Mở hai trang và chọn Xe 1 | Một người lái, một người xem |
| 0:45–1:30 | Nhận quyền, xoay camera rồi Nhìn thẳng | Hai trang nhìn cùng hướng E |
| 1:30–2:30 | Mở lưới, chọn hai điểm chữ L, mở khóa và chạy | Điểm đích đổi màu, xe rẽ phải rồi khóa. Đọc khoảng cách GPS còn lại |
| 2:30–3:15 | Xóa đường, chọn điểm phía trước ở vùng trống, chạy lại rồi phanh | Trạng thái chuyển về lái tay |
| 3:15–4:00 | Lái chậm, bấm X, nhả lái | Nhật ký dừng khẩn, xe khóa, quyền được bàn giao |
| 4:00–5:00 | Mở /history khi MySQL đã bật và phát lại phiên vừa kết thúc | Vị trí xe, thời điểm phanh và dừng khẩn |

## 4. Kết thúc

Nhả quyền lái, chờ xe khóa, Ctrl+C ở Terminal B rồi Terminal A. Ghi mỗi kết quả gồm mã AC, thiết bị, bước thử, mong đợi, thực tế, Đạt/Không đạt và ảnh nếu lỗi. Ghi ca chưa thử là Chưa kiểm. Lỗi tái hiện được đưa vào [bug-log](../agile/bug-log.txt), sửa và kiểm lại trước khi kết luận.

Các phiếu US-01 đến US-05 là hồ sơ các phiên bản trước. Với bản web, kiểm kết nối theo US-07 AC5, mở/khóa theo US-10 AC2, lái theo US-07 AC2–4, telemetry theo US-08. US-06 đã được loại tại review Sprint 06.
