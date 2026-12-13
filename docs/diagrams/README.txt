SƠ ĐỒ CỦA DỰ ÁN – DANH SÁCH VÀ CHUẨN TRÌNH BÀY
=============================================
Mỗi sơ đồ một thư mục: .mmd (nguồn Mermaid, sửa ở đây), .svg (ảnh xuất từ nguồn), .txt (bài diễn giải và nguồn của
từng phần trong hình).

Sơ đồ                         Kích thước .svg (px)   Dùng ở slide
system-overview               1105 x  91            Tổng quan hệ thống
use-case                       825 x 319            Use case
class                          857 x 592            Kiến trúc 4 tầng (slide chỉ có tiêu đề, không chữ)
activity-main-loop             577 x 561            Một vòng lặp (nửa trái slide, chữ nửa phải)
sequence/sequence-1-arm        804 x 415            Mở khóa
sequence/sequence-2-drive      871 x 524            Lái và dừng khẩn
state                         1008 x 453            Trạng thái kết nối và lái

CHUẨN ĐỂ CHỮ TRÊN MỌI SLIDE CÙNG CỠ VÀ ĐỦ TO
--------------------------------------------
1. Cùng cấu hình: đầu mỗi file .mmd có cùng một khối "config": phông Arial, chữ 20 px, nhãn dạng SVG thuần
   (htmlLabels: false, vì PowerPoint không hiện chữ dạng HTML trong SVG), không tự co theo khung (useMaxWidth: false).
   Sửa sơ đồ thì giữ nguyên khối này; muốn đổi cỡ chữ thì đổi ở cả 6 sơ đồ.
2. Cùng một tỷ lệ chèn: coi bề ngang slide là 1280 px, tức sơ đồ rộng W px thì chiếm W / 1280 bề ngang slide,
   không kéo to nhỏ khác đi. Slide 13,33 in (khổ mặc định PowerPoint): rộng W / 96 in, chữ 20 px thành 15 pt.
   Slide 20 in (khổ của Bao_cao_Rover_PX4.pdf và bộ slide cuối kỳ): rộng W / 64 in, chữ thành 22,5 pt.
   Cả hai trường hợp, chữ trong sơ đồ chiếm cùng một tỷ lệ so với slide, và sơ đồ nào cũng như nhau.
3. Khung tối đa (quy về slide 1280 x 720, đã chừa tiêu đề và đường kẻ của theme): rộng 1220 px; cao 587 px nếu sơ đồ
   nằm bên trái dải xanh góc dưới phải (mép phải < 979 px), 541 px nếu phải đè lên vùng dải xanh.
   Sơ đồ vượt khung thì rút gọn hoặc tách sơ đồ, không thu nhỏ.

CÁCH XUẤT .svg
--------------
Mở file .mmd bằng extension xem Mermaid trong VS Code, hoặc dán vào https://mermaid.live, rồi xuất SVG.
Phiên bản Mermaid khác nhau có thể làm kích thước lệch vài px; đo lại bằng thuộc tính width / height ở dòng đầu file .svg.
Các file .svg hiện tại xuất bằng Mermaid 11.17.2.
Đường nối dùng curve: rounded (đoạn thẳng, bo tròn chỗ gấp). Mermaid 11.17.2 có lỗi với kiểu này: đường nào bắt đầu bằng
một đoạn rất ngắn đi ngược chiều thì đầu mũi tên bị quay ngược, trôi khỏi ô (gặp ở mũi tên MavlinkVehicleLink -> VehicleLink
của sơ đồ lớp). Các .svg hiện tại đã sửa bằng cách bỏ đoạn ngắn đó; xuất lại bằng extension thì kiểm tra lại chỗ này.
