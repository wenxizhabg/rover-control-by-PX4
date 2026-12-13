SƠ ĐỒ CỦA DỰ ÁN – DANH SÁCH VÀ CHUẨN TRÌNH BÀY
=============================================
Mỗi sơ đồ một thư mục: .mmd (nguồn Mermaid, sửa ở đây), .svg (ảnh xuất từ nguồn), .txt (bài diễn giải và nguồn của
từng phần trong hình).

Sơ đồ                         Kích thước .svg (px)   Nội dung
system-overview               1121 x  85            Tổng quan hệ thống
use-case                       897 x 423            Use case
class                          935 x 840            Kiến trúc 4 tầng
activity-main-loop             688 x 640            Một vòng lặp của app
sequence/sequence-1-arm        804 x 458            Tuần tự: mở khóa
sequence/sequence-2-drive      871 x 567            Tuần tự: lái và dừng khẩn
state                          870 x 623            Trạng thái kết nối và lái
Các .svg trong repo xuất bằng extension Mermaid Viewer trong VS Code (đường nối vuông góc, bo góc).
Bản dùng cho slide xuất riêng cho vừa khung (mục 3 dưới đây), nên kích thước có thể khác bảng trên.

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
Kiểm tra sau khi xuất: mũi tên tam giác (hiện thực interface) phải gắn vào ô interface ở tầng 3, không lệch khỏi ô.
