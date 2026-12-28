SƠ ĐỒ CỦA DỰ ÁN – DANH SÁCH VÀ CHUẨN TRÌNH BÀY
=============================================
Mỗi sơ đồ một thư mục: .mmd (nguồn Mermaid, sửa nội dung ở đây), .svg (ảnh), .txt (bài diễn giải và nguồn của
từng phần trong hình). Bản hiện tại vẽ theo app web (Sprint 6). Cột Hình là số hình trong báo cáo (docs/report, không nằm
trong git); báo cáo viết ở Sprint 4 còn dùng bản cũ, cần thay hình.

Sơ đồ                         Hình    Kích thước .svg (px)   Nội dung
use-case                      4.1      960 x  470            Use case
system-overview               5.1     1190 x  270            Tổng quan hệ thống
class                         5.2     1210 x  540            Kiến trúc MVC và 4 tầng
activity-main-loop            5.3      800 x  582            Một vòng lặp lái của máy chủ
sequence/sequence             5.4     1315 x 2332            Tuần tự đầy đủ (quá khung slide, chỉ dùng trong báo cáo)
state                         5.5     1215 x  470            Trạng thái kết nối, lái, quyền lái
sequence/sequence-1-arm       –        937 x  545            Bản cho slide: nhận lái, mở khóa
sequence/sequence-2-drive     –        911 x  546            Bản cho slide: lái và dừng khẩn

Ảnh .svg có hai loại:
- Ba ảnh sequence: xuất từ .mmd.
- Năm ảnh còn lại: bố cục xếp tay cho báo cáo, cùng khối, nhãn, mũi tên với .mmd. Xuất lại từ .mmd sẽ mất bố cục này
  (Mermaid tự xếp, có chỗ ngắt chữ giữa từ), nên xem mục CÁCH CẬP NHẬT .svg.

CHUẨN ĐỂ CHỮ TRÊN MỌI SLIDE CÙNG CỠ VÀ ĐỦ TO
--------------------------------------------
1. Cùng cấu hình: đầu mỗi file .mmd có cùng một khối "config": phông Arial, chữ 20 px, nhãn dạng SVG thuần
   (htmlLabels: false, vì PowerPoint không hiện chữ dạng HTML trong SVG), không tự co theo khung (useMaxWidth: false).
   Sửa sơ đồ thì giữ nguyên khối này; muốn đổi cỡ chữ thì đổi ở mọi file .mmd.
   Năm ảnh xếp tay dùng chữ 19–20 px cho tên khối, 17–18 px cho nhãn phụ.
2. Cùng một tỷ lệ chèn: coi bề ngang slide là 1280 px, tức sơ đồ rộng W px thì chiếm W / 1280 bề ngang slide,
   không kéo to nhỏ khác đi. Slide 13,33 in (khổ mặc định PowerPoint): rộng W / 96 in, chữ 20 px thành 15 pt.
   Slide 20 in (khổ của Bao_cao_Rover_PX4.pdf và bộ slide cuối kỳ): rộng W / 64 in, chữ thành 22,5 pt.
   Cả hai trường hợp, chữ trong sơ đồ chiếm cùng một tỷ lệ so với slide, và sơ đồ nào cũng như nhau.
3. Khung tối đa (quy về slide 1280 x 720, đã chừa tiêu đề và đường kẻ của theme): rộng 1220 px; cao 587 px nếu sơ đồ
   nằm bên trái dải xanh góc dưới phải (mép phải < 979 px), 541 px nếu phải đè lên vùng dải xanh.
   Sơ đồ vượt khung thì rút gọn hoặc tách sơ đồ, không thu nhỏ.

CÁCH CẬP NHẬT .svg
------------------
Sửa .mmd thì cập nhật .svg trong cùng commit (docs/agile/definition-of-done.txt).
- Ảnh sequence: mở .mmd bằng extension Mermaid Viewer trong VS Code (hoặc dán vào https://mermaid.live) rồi xuất SVG.
  Mermaid chỉ vẽ đường dọc của các cột tới y = 2000. sequence.svg cao hơn mức đó nên phải kéo dài: sửa y2 của các đường
  có class "actor-line" cho bằng đáy ảnh.
- Năm ảnh xếp tay: sửa thẳng chữ, khối, mũi tên trong file .svg cho khớp .mmd. Nếu sơ đồ đổi nhiều thì xuất lại từ .mmd.
Kích thước đổi thì sửa bảng trên (đo bằng thuộc tính width / height ở đầu file .svg).
Kiểm tra sau khi sửa: mở ảnh xem chữ không bị ngắt; mũi tên tam giác (hiện thực interface) gắn vào ô interface ở tầng 3.
