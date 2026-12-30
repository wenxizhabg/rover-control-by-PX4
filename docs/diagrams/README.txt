SƠ ĐỒ CỦA DỰ ÁN – DANH SÁCH VÀ CHUẨN TRÌNH BÀY
=============================================
Mỗi sơ đồ một thư mục: .mmd (nguồn Mermaid, sửa nội dung ở đây), .svg (ảnh), .txt (bài diễn giải và nguồn của
từng phần trong hình). Sáu sơ đồ chính giống các hình trong báo cáo (docs/report, không nằm trong git).

Sơ đồ                         Hình    Kích thước .svg (px)   Nội dung
use-case                      4.1      825 x  319            Use case
system-overview               5.1     1106 x   91            Tổng quan hệ thống
class                         5.2      856 x  592            Kiến trúc 4 tầng
activity-main-loop            5.3      576 x  561            Một vòng lặp của app
sequence/sequence             5.4      954 x 1506            Tuần tự: mở khóa, lái, dừng khẩn (cao quá khung slide)
state                         5.5     1008 x  453            Trạng thái kết nối và lái
sequence/sequence-1-arm       –        804 x  458            Bản cho slide: mở khóa
sequence/sequence-2-drive     –        871 x  567            Bản cho slide: lái và dừng khẩn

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
- Năm ảnh xếp tay: sửa thẳng chữ, khối, mũi tên trong file .svg cho khớp .mmd. Nếu sơ đồ đổi nhiều thì xuất lại từ .mmd.
Kích thước đổi thì sửa bảng trên (đo bằng thuộc tính width / height ở đầu file .svg).
Kiểm tra sau khi sửa: mở ảnh xem chữ không bị ngắt; mũi tên tam giác (hiện thực interface) gắn vào ô interface ở tầng 3.

SƠ ĐỒ WEB – SPRINT 7
--------------------
Sơ đồ                                    Kích thước SVG    Nội dung
system-overview/system-overview-web       1240 x 432         Trình duyệt, máy chủ, PX4 SITL, Gazebo và MySQL
web-overview/web-overview                 1320 x 428         MVC, bốn tầng và các thành phần web
use-case/use-case-web                     1080 x 882         Tác nhân và các use case UC1–UC10
sequence/sequence-web                     1760 x 1220        Luồng tự hành và xem lại hành trình

Cách sử dụng các sơ đồ trong báo cáo
- Phân tích yêu cầu: use-case-web trình bày tác nhân, phạm vi quyền hạn
  và mười use case. Dùng mã UC để đối chiếu với đặc tả và kiểm thử.
- Thiết kế hệ thống: system-overview-web mô tả giao tiếp với các hệ
  thống bên ngoài. Tiếp theo, web-overview giải thích cách tổ chức mã
  nguồn theo bốn tầng và phân chia trách nhiệm trong mô hình MVC.
- Thiết kế hành vi: sequence-web minh họa cách các thành phần phối hợp
  từ khi chọn điểm trên bản đồ đến khi phát lại hành trình.

Mỗi sơ đồ có ba tệp cùng tên. Tệp .mmd mô tả các thành phần và quan hệ,
.svg là hình minh họa được sắp bố cục thủ công, .txt là phần thuyết minh
kèm nguồn đối chiếu. Khi thay đổi nội dung, cần đồng bộ cả ba tệp.
