# Khai báo sử dụng công cụ AI & Tài nguyên bên thứ ba

Theo **Điều 10** và **Điều 22** Thể lệ cuộc thi *IT Hackathon 2026*, nhóm ghi nhận đầy đủ các công cụ AI và thư viện mã nguồn mở được sử dụng trong quá trình phát triển sản phẩm.

## 1. Công cụ AI đã sử dụng
| Thời gian | Công cụ AI | Phạm vi sử dụng | Mục đích | Ghi chú kiểm tra |
| :--- | :--- | :--- | :--- | :--- |
| 13–14/12/2026 | Google Antigravity (Gemini / Claude) | Khung dự án, Issue #1 (Checker), Issue #2 (Lõi NFP/IFP), `geometry_utils.py`, PR reviews | Hỗ trợ khởi tạo cấu trúc code, thuật toán hình học, kiểm thử tự động và rà soát PR | Nhóm tự kiểm tra, chạy toàn bộ unit test & benchmark và chịu trách nhiệm toàn bộ mã nguồn |
| 14–15/12/2026 | OpenAI Codex | Issue #5 – EDA và chia tập benchmark | Hỗ trợ viết script, chạy thống kê, lập danh sách Dev/Val/Full và soạn báo cáo | Đã chạy trên đủ 1.000 file BTC và đối chiếu danh sách đầu ra |
| 17/12/2026 | OpenAI Codex | Issue #6 – Xuất SVG | Vẽ sơ đồ theo bộ và đánh dấu vi phạm khe cắt | Kiểm tra trục Y, ngưỡng 1 mm và các mảnh trùng mã |
| 17/12/2026 | OpenAI Codex | Issue #6 – Web UI Demo | Tích hợp solver và NFP dự phòng, kiểm tra JSON, hiển thị chỉ số và xuất SVG | Chạy thử trên Chromium với dữ liệu mẫu và set_000587.json |
| 17–18/12/2026 | OpenAI Codex & Google Antigravity | Issue #3 – MVP v1 BLF (`src/solver.py`) | Hỗ trợ cài đặt BLF, tối ưu cắt tỉa biên, bổ sung unit tests và kiểm thử trên tập Dev | Đã chạy pass 71/71 unit tests và 15/15 file Dev hợp lệ 100% qua checker |
| 18/12/2026 | Google Antigravity | Issue #4 – MVP v2 (`src/ai_scorer.py`, `src/solver_v2.py`, `docs/ai-agent-architecture.md`) | Hỗ trợ thiết kế bộ chấm đặc trưng hình học NumPy, xếp xen kẽ đa bộ NFP + Simulated Annealing, kiểm thử và soạn kiến trúc AI/Agent cho Mẫu S1 | Đã chạy pass toàn bộ unit tests và benchmark đối chiếu v1 vs v2 với 0% vi phạm qua checker |
| 18/12/2026 | Google Antigravity | Issue #7 – Benchmark v1 vs v2 & tài sản Mục B3 (`benchmark/run_benchmark.py`, `benchmark/export_b3_assets.py`, `docs/benchmark-b3.md`) | Hỗ trợ nâng cấp xuất CSV/SVG, viết script vẽ biểu đồ SVG so sánh và tổng hợp số liệu thực nghiệm | Đã chạy thực tế trên 100 file Val (5s) + 15 file Dev (15s) đạt 100% hợp lệ và pass toàn bộ 80/80 unit tests |
| 19/12/2026 | Google Antigravity | Biên tập Hồ sơ đăng ký Mẫu S1 (`docs/Tài liệu cuộc thi/01 - Hồ sơ đăng ký IT Hackathon - HSV_HUST.docx`), xuất ảnh PNG `docs/images/` & cập nhật `README.md` | Hỗ trợ tổng hợp tài liệu tham khảo học thuật, chuẩn hóa định dạng OOXML/Times New Roman, kết xuất hình ảnh Mục B3 và đồng bộ liên kết kho mã nguồn | Nhóm tự điền & xác thực thông tin thành viên, đối chiếu toàn bộ số liệu thực nghiệm và kiểm tra trực quan 12 trang PDF trước khi nộp |

## 2. Thư viện mã nguồn mở & Tài nguyên bên thứ ba
| Tên thư viện / Tài nguyên | Giấy phép (License) | Mục đích sử dụng |
| :--- | :--- | :--- |
| `shapely` | BSD-3-Clause | Tính toán hình học 2D vector |
| `numpy` | BSD-3-Clause | Tính toán ma trận, phép quay và tọa độ |
| `pytest` | MIT | Kiểm thử tự động |
| Dataset `ITHackathon` (BTC) | Theo quy định cuộc thi | Dữ liệu huấn luyện & benchmark |
