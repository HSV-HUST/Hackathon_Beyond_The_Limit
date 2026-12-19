# Kết quả thực nghiệm & Đối chiếu MVP v1 vs MVP v2 (Tài liệu cho Mục B3 Mẫu S1)

Tài liệu này tổng hợp toàn bộ kết quả benchmark chính thức giữa **MVP v1 (Baseline Bottom-Left Fill)** và **MVP v2 (AI Geometric Scorer + Interleaved Multi-Set NFP + Anytime Simulated Annealing)** trên tập dữ liệu thật của Ban Tổ chức (`ITHackathon`), kiểm chứng hoàn toàn bởi `src/checker.py` theo đúng luật chấm phạt của đề thi (`WA = L × W` khi `INVALID` hoặc `TIMEOUT`).

---

## 1. Thiết lập thực nghiệm

- **Kích thước tấm vải:** $L = 6.000\text{ mm},\ W = 1.500\text{ mm}$ (diện tích $9.000.000\text{ mm}^2 = 9{,}0\text{ m}^2$), khe dao cắt $g \ge 1\text{ mm}$, dung sai kiểm tra $\varepsilon = 10^{-6}\text{ mm}$.
- **Tập dữ liệu đánh giá (không trùng nhau, chia phân tầng 5 mức độ phức tạp từ [docs/eda-benchmark.md](eda-benchmark.md)):**
  1. **Tập `Val` (100 file — `benchmark/splits/val.txt`):** Chạy đơn luồng đối đầu ở ngân sách ngắn **`5 giây / file`** để kiểm chứng độ ổn định, tỉ lệ hợp lệ và khả năng phản hồi nhanh (phục vụ cả Web UI Demo).
  2. **Tập `Dev` (15 file — `benchmark/splits/dev.txt`) + 2 ca đặc biệt (`set_000000.json`, `set_000536.json`):** Chạy đơn luồng đối đầu ở ngân sách **`15 giây / file`** (tiệm cận tốt hơn với giới hạn `120 giây / file` của đề thi) để đo đầy đủ sức mạnh của NFP khi cache đã ấm, xếp xen kẽ đa bộ và Simulated Annealing.
- **Hai phiên bản đối chiếu:**
  - **MVP v1 (`solve_blf`):** Bottom-Left Fill cơ bản dùng `SheetCollisionIndex`, bước xoay rời rạc $30^\circ$, sắp xếp mảnh theo diện tích giảm dần.
  - **MVP v2 (`solve_v2`, `seed=42`):** Bộ chấm đặc trưng hình học AI (`src/ai_scorer.py`) + lõi NFP/IFP chính xác cho đa giác lõm (`src/nfp.py`) + xếp xen kẽ cụm 2 bộ khóa đầu–đuôi $0^\circ/180^\circ$ + Simulated Annealing trên `NfpCache` ấm.

---

## 2. Kết quả tổng hợp

| Bộ kiểm thử | Phiên bản | Hợp lệ (`OK`) | Tổng số bộ ($\sum n$) | Số bộ TB ($\bar{n}$) | Dùng vải TB | Dùng vải Max | Tổng $WA$ ($\text{mm}^2$) | Thời gian TB / Max |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Val (100 file, 5s/file)** | MVP v1 (BLF) | **100/100 (100%)** | 261 | 2,61 | 12,60% | 24,84% | 786.632.767,47 | 4,751s / 4,752s |
| **Val (100 file, 5s/file)** | **MVP v2 (AI+NFP+SA)** | **100/100 (100%)** | **498 (+90,8%)** | **4,98** | **20,67% (+8,08 đ%)** | **61,56%** | **713.931.186,23** | **4,335s / 4,515s** |
| **Dev (15 file, 15s/file)** | MVP v1 (BLF) | **15/15 (100%)** | 68 | 4,53 | 22,22% | 58,77% | 105.002.788,89 | 14,469s / 14,754s |
| **Dev (15 file, 15s/file)** | **MVP v2 (AI+NFP+SA)** | **15/15 (100%)** | **199 (+192,6%)** | **13,27** | **58,50% (+36,28 đ%)** | **71,94%** | **56.023.179,76** | **14,226s / 14,344s** |

- **Độ tin cậy tuyệt đối:** **230/230 lượt chạy** (100% trên cả `Val` và `Dev`) đều đạt trạng thái `OK` — **0 vi phạm khe cắt $1\text{ mm}$, 0 biến dạng hình học, 0 lỗi vượt giờ (`TIMEOUT`)**.
- **Hiệu quả kinh tế vải thừa:**
  - Trên **100 file `Val` (5s/file)**: MVP v2 xếp thêm **+237 bộ** (gấp **1,91 lần**), tiết kiệm **72,70 m² vải** và chạy nhanh hơn trung bình `0,42s/file`.
  - Trên **15 file `Dev` (15s/file)**: MVP v2 **thắng tuyệt đối 15/15 file (100%)**, xếp thêm **+131 bộ** (gấp **2,93 lần**), tăng hiệu suất dùng vải từ **22,22% lên 58,50% (+36,28 điểm %)**, cắt giảm **46,65% diện tích vải thừa** (tiết kiệm **48,98 m²** chỉ trên 15 tấm vải).

---

## 3. Phân tích theo 5 nhóm độ phức tạp

### 3.1. Tập `Dev` (15 file, ngân sách 15s/file) — Khi `NfpCache` đã ấm
| Nhóm độ phức tạp | Số file | $\bar{n}$ (v1 $\rightarrow$ v2) | Dùng vải TB (v1 $\rightarrow$ v2) | Tỉ lệ v2 thắng | Vải tiết kiệm ($\text{m}^2$) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| 1. Thấp nhất | 3 | 7,00 $\rightarrow$ **17,67** | 27,55% $\rightarrow$ **63,02%** | **3/3** | 9,58 |
| 2. Thấp | 3 | 5,00 $\rightarrow$ **17,67** | 18,57% $\rightarrow$ **66,28%** | **3/3** | 12,88 |
| 3. Trung bình | 3 | 4,00 $\rightarrow$ **14,33** | 13,86% $\rightarrow$ **49,32%** | **3/3** | 9,57 |
| 4. Cao | 3 | 4,33 $\rightarrow$ **10,67** | 31,29% $\rightarrow$ **64,62%** | **3/3** | 9,00 |
| 5. Cao nhất | 3 | 2,33 $\rightarrow$ **6,00** | 19,83% $\rightarrow$ **49,26%** | **3/3** | 7,95 |

### 3.2. Tập `Val` (100 file, ngân sách ngắn 5s/file) — Hiện tượng Cold-Start NFP & Hướng cải tiến
| Nhóm độ phức tạp | Số file | $\bar{n}$ (v1 $\rightarrow$ v2) | Dùng vải TB (v1 $\rightarrow$ v2) | Tỉ lệ v2 thắng | Vải tiết kiệm ($\text{m}^2$) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| 1. Thấp nhất | 20 | 3,55 $\rightarrow$ **9,30** | 11,92% $\rightarrow$ **30,43%** | **19/20** | +33,31 |
| 2. Thấp | 20 | 3,35 $\rightarrow$ **7,65** | 13,61% $\rightarrow$ **29,38%** | **16/20** | +28,38 |
| 3. Trung bình | 20 | 2,55 $\rightarrow$ **4,65** | 13,04% $\rightarrow$ **22,61%** | **15/20** | +17,23 |
| 4. Cao | 20 | 2,05 $\rightarrow$ **2,10** | 12,23% $\rightarrow$ 12,04% | 6/20 | -0,34 |
| 5. Cao nhất | 20 | 1,55 $\rightarrow$ 1,20 | 12,18% $\rightarrow$ 8,92% | 2/20 | -5,88 |

**Nhận xét khoa học quan trọng (định hướng nâng cấp Vòng Chung kết):**
- Ở ngân sách rất ngắn **5 giây**, trên các bộ rập siêu phức tạp (nhóm 4–5 có 1.200–2.500 đỉnh/bộ như `set_000536.json`), chi phí khởi tạo lạnh `NfpCache` (phân rã lồi + tổng Minkowski lần đầu) chiếm ~3–4 giây đầu, nên v2 mới xếp được 1–2 bộ đầu tiên.
- Tuy nhiên, ngay khi có ngân sách thực tế hơn (**15 giây**, vẫn chỉ bằng **1/8** giới hạn 120 giây của cuộc thi), chi phí khởi tạo lạnh được khấu hao hoàn toàn qua cache: MVP v2 **thắng 15/15 (100%) trên mọi tầng độ khó** — kể cả nhóm 5 Cao nhất (tăng từ `19,83%` lên **`49,26%`**!).
- Trong Vòng Chung kết, nhóm sẽ tiếp tục tăng tốc pha khởi tạo lạnh NFP bằng **đơn giản hóa bao ngoài bảo toàn** (outer-conservative simplification cho các đoạn cong mật độ đỉnh cao) hoặc tăng tốc C++/Cython.

---

## 4. Các bộ test tiêu biểu & Ảnh minh họa cho Mục B3

| File kiểm thử | Đặc điểm | MVP v1 (15s) | MVP v2 (15s) | Mức cải thiện |
| :--- | :--- | :---: | :---: | :---: |
| `set_000000.json` | 12 mảnh, 455 đỉnh ($n_{\max}=35$) | 10 bộ (27,88%) | **26 bộ (72,49%)** | **+16 bộ (+44,61 đ%)** |
| `set_000587.json` | Dev nhóm Thấp nhất ($n_{\max}=31$) | 8 bộ (25,02%) | **23 bộ (71,94%)** | **+15 bộ (+46,92 đ%)** |
| `set_000949.json` | Dev nhóm Cao ($n_{\max}=19$) | 4 bộ (20,30%) | **14 bộ (71,05%)** | **+10 bộ (+50,75 đ%)** |
| `set_000458.json` | Dev nhóm Thấp ($n_{\max}=22$) | 4 bộ (17,59%) | **16 bộ (70,38%)** | **+12 bộ (+52,79 đ%)** |
| `set_000536.json` | Ca nặng nhất toàn tập: 37 mảnh, 2.501 đỉnh ($n_{\max}=6$) | 2 bộ (28,69%) | 1 bộ (14,34%, 0 lỗi) | Hợp lệ 100%, không timeout |

### Danh sách hình ảnh SVG xuất sẵn cho Báo cáo Mẫu S1 (`outputs/b3_assets/`)
*(Thư mục `outputs/` nằm trong `.gitignore`; có thể tái tạo đầy đủ bằng các lệnh mục 5 bên dưới)*:
1. **Biểu đồ 1:** `outputs/b3_assets/chart_val_v1_vs_v2_bands.svg` — So sánh hiệu suất dùng vải & số bộ TB trên **100 file Val** theo 5 nhóm độ phức tạp.
2. **Biểu đồ 2:** `outputs/b3_assets/chart_dev_v1_vs_v2_sets.svg` — Đối chiếu số bộ $n$ (`v1` vs `v2` vs cận trên $n_{\max}$) trên **15 file Dev** (15s/file).
3. **Cặp sơ đồ cắt trực quan (Before v1 vs After v2):**
   - `outputs/b3_assets/layouts/set_000000_v1.svg` vs `set_000000_v2.svg` (10 bộ $\rightarrow$ 26 bộ, 72,49%).
   - `outputs/b3_assets/layouts/set_000587_v1.svg` vs `set_000587_v2.svg` (8 bộ $\rightarrow$ 23 bộ, 71,94%).
   - `outputs/b3_assets/layouts/set_000949_v1.svg` vs `set_000949_v2.svg` (4 bộ $\rightarrow$ 14 bộ, 71,05%).

---

## 5. Lệnh tái lập toàn bộ kết quả
```bash
# 1. Benchmark đối đầu 15 file Dev (15s/file) + xuất CSV & ảnh SVG sơ đồ cắt
python -m benchmark.run_benchmark data/ITHackathon --manifest benchmark/splits/dev.txt --solver both --time-limit 15 --out-csv outputs/benchmark/dev_15_15s.csv --save-dir outputs/b3_assets/layouts

# 2. Tái lập riêng ca tiêu biểu set_000000.json (15s/file) + xuất cặp ảnh SVG
python -m benchmark.run_benchmark data/ITHackathon --limit 1 --solver both --time-limit 15 --save-dir outputs/b3_assets/layouts

# 3. Benchmark đối đầu 100 file Val (5s/file) + xuất CSV
python -m benchmark.run_benchmark data/ITHackathon --manifest benchmark/splits/val.txt --solver both --time-limit 5 --out-csv outputs/benchmark/val_100_5s.csv

# 4. Xuất 2 biểu đồ SVG tổng hợp cho Mục B3
python -m benchmark.export_b3_assets --val-csv outputs/benchmark/val_100_5s.csv --dev-csv outputs/benchmark/dev_15_15s.csv --out-dir outputs/b3_assets
```
