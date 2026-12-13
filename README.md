# IT Hackathon 2026 — Beyond The Limit

Giải pháp bài toán **2D Irregular Nesting / Marker Making** (lập sơ đồ cắt vải tối ưu trong ngành may) cho **IT Hackathon 2026**.

## Mục tiêu bài toán
- Tấm vải chữ nhật kích thước $L \times W$ (mặc định $6000 \times 1500\text{ mm}$).
- Xếp nhiều bộ rập hoàn chỉnh ($n$) nhất có thể để **diện tích vải thừa $WA = L \times W - n \times A_{\text{bộ}}$** nhỏ nhất.
- Ràng buộc:
  - Xoay bất kỳ $[0, 2\pi)$ và tịnh tiến (không lật).
  - Nằm trọn trong $[0, L] \times [0, W]$.
  - Khoảng cách Euclid giữa hai mảnh bất kỳ $\ge 1\text{ mm}$ (dung sai checker $\varepsilon = 10^{-6}\text{ mm}$).
  - Thời gian chạy tối đa **2 phút / bộ test**.

## Cấu trúc thư mục
```text
.
├── src/
│   ├── __init__.py
│   ├── io_parser.py        # Đọc/ghi JSON Input & Output (>= 9 chữ số thập phân)
│   ├── checker.py          # Local Checker hình học vector & xuất SVG
│   └── solver.py           # Thuật toán xếp rập (BLF / NFP / Metaheuristic)
├── benchmark/
│   └── run_benchmark.py    # Chạy đánh giá trên tập dataset (WA, n, runtime)
├── tests/
│   └── test_smoke.py       # Kiểm thử nhanh định dạng I/O & example đề bài
├── AI_USAGE_AND_LICENSES.md # Nhật ký khai báo công cụ AI & thư viện mã nguồn mở
├── requirements.txt
└── README.md
```

## Phân công nhóm (4 thành viên)
- **TV1 (Nhóm trưởng & Core Algorithm):** Thiết kế & tối ưu thuật toán xếp rập (`src/solver.py`).
- **TV2 (Geometry & Local Checker):** Xử lý hình học vector chính xác, viết `src/checker.py` & xuất SVG.
- **TV3 (Data & Benchmark):** Tải dataset, viết `benchmark/run_benchmark.py`, đo hiệu năng & tinh chỉnh tham số.
- **TV4 (Hồ sơ Mẫu S1 & Demo UI):** Hoàn thiện Thuyết minh Mẫu S1, dựng giao diện demo, quản lý nộp bài.

## Cài đặt môi trường
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Chạy thử nhanh
```powershell
python -m unittest discover -s tests
```

## Tài nguyên cuộc thi
- Dataset (1.000 test): https://github.com/miqua2308/ITHackathon.git
- Demo & Checker chính thức: https://it-hackathon-2026.vercel.app/
