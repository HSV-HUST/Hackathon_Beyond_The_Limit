# Khai báo sử dụng công cụ AI & Tài nguyên bên thứ ba

Theo **Điều 10** và **Điều 22** Thể lệ cuộc thi *IT Hackathon 2026*, nhóm ghi nhận đầy đủ các công cụ AI và thư viện mã nguồn mở được sử dụng trong quá trình phát triển sản phẩm.

## 1. Công cụ AI đã sử dụng
| Thời gian | Công cụ AI | Phạm vi sử dụng | Mục đích | Ghi chú kiểm tra |
| :--- | :--- | :--- | :--- | :--- |
| 13/12/2026 | *(Điền tên công cụ nếu dùng)* | Khung dự án / Gợi ý thuật toán | Hỗ trợ khởi tạo cấu trúc code & kiểm thử | Nhóm tự kiểm tra và chịu trách nhiệm toàn bộ mã nguồn |
| 14–15/12/2026 | OpenAI Codex | Issue #5 – EDA và chia tập benchmark | Hỗ trợ viết script, chạy thống kê, lập danh sách Dev/Val/Full và soạn báo cáo | Đã chạy trên đủ 1.000 file BTC và đối chiếu danh sách đầu ra |
| 17/12/2026 | OpenAI Codex | Issue #6 – Xuất SVG | Vẽ sơ đồ theo bộ và đánh dấu vi phạm khe cắt | Kiểm tra trục Y, ngưỡng 1 mm và các mảnh trùng mã |
| 17/12/2026 | OpenAI Codex | Issue #6 – Web UI Demo | Tích hợp solver và NFP dự phòng, kiểm tra JSON, hiển thị chỉ số và xuất SVG | Chạy thử trên Chromium với dữ liệu mẫu và set_000587.json |

## 2. Thư viện mã nguồn mở & Tài nguyên bên thứ ba
| Tên thư viện / Tài nguyên | Giấy phép (License) | Mục đích sử dụng |
| :--- | :--- | :--- |
| `shapely` | BSD-3-Clause | Tính toán hình học 2D vector |
| `numpy` | BSD-3-Clause | Tính toán ma trận, phép quay và tọa độ |
| `pytest` | MIT | Kiểm thử tự động |
| Dataset `ITHackathon` (BTC) | Theo quy định cuộc thi | Dữ liệu huấn luyện & benchmark |
