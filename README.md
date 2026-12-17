# IT Hackathon 2026 — Beyond The Limit

> Kho mã nguồn chính thức cho giai đoạn phát triển **MVP Vòng loại** của đội thi tham gia **IT Hackathon 2026** (Đoàn – Hội Sinh viên Khoa CNTT, Trường Đại học Quốc tế – ĐHQG TP.HCM & Nhà tài trợ **PPJ Group – Công ty CP Quốc tế Phong Phú**).

---

## 1. Giới thiệu về Repo & Mục tiêu dự án

Repo này được xây dựng nhằm:
1. Phát triển một **MVP hoàn chỉnh, chạy thực tế và hợp lệ 100% qua Checker chính thức** cho bài toán tối ưu sơ đồ cắt vải (2D Irregular Nesting / Marker Making) ở Vòng loại.
2. Tạo ra **bộ số liệu benchmark thực nghiệm và hình ảnh trực quan (SVG/Web UI)** trên tập 1.000 file dữ liệu của Ban Tổ chức để đưa vào mục **B3 (Kết quả nghiên cứu sơ khởi)** trong hồ sơ Thuyết minh Mẫu S1.
3. Chuẩn bị sẵn kiến trúc sạch, tách biệt module (`io_parser`, `checker`, `solver`, `benchmark`, `ui`) để sẵn sàng **kế thừa và mở rộng** cho Vòng Chung kết 24+ giờ (26–27/12/2026).

> **Lưu ý về quy định Git của cuộc thi:**
> - **Vòng loại (hiện tại):** Nhóm phát triển MVP trên repo này. Nếu dùng lại mã nguồn làm nền tảng kế thừa ở Vòng Chung kết, cần đảm bảo khai báo đầy đủ và tuân thủ Điều 9.2 Thể lệ.
> - **Vòng Chung kết (26/12/2026):** Bắt buộc tạo **repo mới** sau khi công bố đề Vòng Chung kết, cấp quyền đọc cho BTC và commit ít nhất mỗi **02 giờ**.

---

## 2. Chi tiết bài toán (Đề thi Vòng loại)

### 2.1. Phát biểu bài toán
Bài toán mô phỏng khâu **lập sơ đồ cắt vải (marker making)** trong ngành công nghiệp may mặc:
- Cho một tấm vải hình chữ nhật có kích thước chiều dài $L$ và chiều rộng $W$ (đơn vị `mm`, số nguyên; mặc định $L = 6000\text{ mm}, W = 1500\text{ mm}$).
- Một **bộ sản phẩm** gồm nhiều loại mảnh rập (`piece`), mỗi loại có số lượng cố định (`quantity`). Mỗi mảnh là:
  - Một **đa giác đơn** (3–256 đỉnh, không tự cắt, có thể lõm, không có lỗ, các đỉnh liệt kê ngược chiều kim đồng hồ), hoặc
  - Một **hình tròn** (bán kính nguyên $r \ge 1\text{ mm}$).
- **Mục tiêu:** Xếp được **nhiều bộ hoàn chỉnh nhất ($n$ lớn nhất)** lên tấm vải sao cho **diện tích vải thừa $WA$ (Waste Area) nhỏ nhất**:
  $$WA = L \times W - n \times A_{\text{bộ}} \quad (\text{mm}^2)$$
  trong đó $A_{\text{bộ}}$ là tổng diện tích tất cả các mảnh của một bộ.

### 2.2. Các ràng buộc bắt buộc (Checker kiểm tra bằng hình học vector chính xác)
1. **Hệ tọa độ:** Gốc $(0, 0)$ ở góc dưới-trái tấm vải; trục $x$ hướng sang phải $[0, L]$; trục $y$ hướng lên $[0, W]$ *(lưu ý ngược trục $y$ của SVG)*. Góc quay dương là ngược chiều kim đồng hồ.
2. **Phép biến đổi cứng (không lật):** Mỗi mảnh được xoay góc bất kỳ $\theta \in [0, 2\pi)$ và tịnh tiến đến vị trí bất kỳ:
   $$Q_i = T + \text{Rot}(\theta) \cdot P_i$$
   **Cấm lật (đối xứng gương)** và **cấm co giãn**. Các đỉnh nộp phải đúng số lượng và đúng thứ tự so với đầu vào.
3. **Nằm trọn trong tấm vải:** Toàn bộ hình nằm trong hình chữ nhật đóng $[0, L] \times [0, W]$ (được phép chạm mép vải).
4. **Khe dao cắt ($g = 1\text{ mm}$):** Khoảng cách Euclid nhỏ nhất giữa **mọi cặp mảnh bất kỳ** (kể cả cùng một bộ) phải $\ge 1\text{ mm}$. Không áp dụng khe cắt với mép vải.
5. **Mảnh lõm:** Cho phép đặt mảnh khác vào phần lõm của đa giác miễn khoảng cách vẫn $\ge 1\text{ mm}$.
6. **Tính trọn bộ:** Mọi mảnh có cùng `set_id` phải đủ tất cả loại mảnh với đúng `quantity`. Một bộ vi phạm bất kỳ ràng buộc nào hoặc thiếu đỉnh sẽ không được tính.
7. **Độ chính xác số thực:** Checker tính bằng `double` (IEEE 754) với dung sai $\varepsilon = 10^{-6}\text{ mm}$. Khuyến nghị xuất tọa độ **ít nhất 9 chữ số thập phân** và chừa biên an toàn nội bộ lớn hơn $\varepsilon$ (ví dụ dùng khe $1{,}001\text{ mm}$ khi tối ưu).
8. **Giới hạn kỹ thuật:**
   - Tối đa **30 loại mảnh**, tổng cộng tối đa **40 mảnh** mỗi bộ.
   - Thời gian chạy tối đa **2 phút / bộ test** (vượt quá hoặc không hợp lệ bị tính $WA = L \times W$).
   - Cấm truy cập mạng khi chạy và cấm hard-code/nhận diện bộ test.

### 2.3. Xếp hạng
- Tổng $WA$ nhỏ nhất thắng.
- Nếu hai tổng $WA$ chênh nhau dưới $0{,}01\text{ mm}^2$ thì coi là bằng nhau $\rightarrow$ lời giải **chạy nhanh hơn** thắng.

### 2.4. Định dạng dữ liệu Input / Output (JSON)
**Input:**
```json
{
  "L": 6000,
  "W": 1500,
  "pieces": [
    {"id": "R1", "quantity": 2, "vertices": [[0,0],[60,0],[60,80],[0,80]]},
    {"id": "C1", "quantity": 1, "radius": 50}
  ]
}
```
**Output:**
```json
{
  "placements": [
    {"set_id": 1, "piece_id": "R1", "vertices": [[0,0],[60,0],[60,80],[0,80]]},
    {"set_id": 1, "piece_id": "R1", "vertices": [[180,0],[180,60],[100,60],[100,0]]},
    {"set_id": 1, "piece_id": "C1", "center": [260, 50]}
  ]
}
```

---

## 3. Phân công công việc chi tiết (Đội 4 thành viên)

| Thành viên | Vai trò chính | Phạm vi & Nhánh Git | Đầu việc cụ thể (Deliverables) |
| :--- | :--- | :--- | :--- |
| **Nam Hải** | **Team Lead** — Software, Infra, Geometry & Core Algorithm | `main`, `feat/checker`, `feat/nfp-core` | • Thiết kế kiến trúc hệ thống, quản lý repo, review PR & CI/test (`tests/`).<br>• Xây dựng **Local Checker chính xác 100%** (`src/checker.py`): kiểm tra rigid fit ($\le 10^{-6}\text{ mm}$), biên $[0, L] \times [0, W]$, khe cắt $\ge 1\text{ mm}$ (đa giác lõm + hình tròn); đối chiếu khớp tuyệt đối với checker BTC.<br>• Cùng Minh Dương xây lõi hình học (**No-Fit Polygon / Inner-Fit Polygon**, spatial pruning) và tối ưu tốc độ chạy dưới 90–100s/test.<br>• Chốt kỹ thuật phần B2 & B5 trong Mẫu S1; đứng tên & ký Nhóm trưởng. |
| **Đồng Minh Dương** | **Algorithm & AI Lead** — Nesting Heuristic, Metaheuristic & AI | `feat/solver-blf`, `feat/solver-ai` | • Xây dựng **MVP v1 Baseline** (`src/solver.py`): Bottom-Left Fill (BLF) có xoay góc rời rạc + thứ tự sắp xếp mảnh (diện tích, chu vi, độ lõm).<br>• Nâng cấp **MVP v2** (cùng Nam Hải): Metaheuristic (Simulated Annealing / Genetic Algorithm / Local Search) tối ưu thứ tự đặt, tinh chỉnh góc xoay và xếp xen kẽ mảnh giữa nhiều bộ.<br>• Thiết kế hướng tích hợp **AI / ML / AI Agent** (dự đoán cấu hình khởi tạo từ 1.000 file dataset, kiến trúc Agent hỗ trợ phân tích sơ đồ cắt) phục vụ tiêu chí AI ở Chung kết.<br>• Viết nội dung phương pháp thuật toán/AI cho mục B2, B5 và cập nhật `AI_USAGE_AND_LICENSES.md`. |
| **Hải Yến** | **Data & UI/Visualization Lead** | `feat/data-benchmark`, `feat/ui-visualizer` | • Tải & phân tích EDA toàn bộ **1.000 file dataset** (`ITHackathon`): thống kê số mảnh, số đỉnh, độ lõm, diện tích $A_{\text{bộ}}$, tính cận trên lý thuyết $n_{\max} = \lfloor L \cdot W / A_{\text{bộ}} \rfloor$.<br>• Chia tập dữ liệu chuẩn: **Dev (15 file)**, **Val (100 file)**, **Full (1.000 file)**; hoàn thiện `benchmark/run_benchmark.py` xuất CSV & biểu đồ so sánh v1 vs v2.<br>• Xây công cụ vẽ sơ đồ cắt **SVG** (đúng hệ tọa độ trục $y$ hướng lên, tô màu theo `set_id`, đánh dấu vi phạm nếu có).<br>• Dựng **Web UI Demo** nhẹ (upload JSON $\rightarrow$ chạy solver $\rightarrow$ hiển thị sơ đồ cắt, $n$, $WA$, % dùng vải, runtime) và xuất ảnh chất lượng cao cho mục **B3 Báo cáo**. |
| **Đình Đạo** | **Market Research, Business & Proposal Lead** | `docs/proposal-s1` | • Nghiên cứu **thị trường & thực trạng ngành may mặc** (chi phí vải chiếm 50–70% giá thành, bài toán giác sơ đồ tại doanh nghiệp như PPJ Group, hạn chế của phần mềm thương mại Gerber/Lectra/Optitex về chi phí).<br>• **Chủ biên Thuyết minh Mẫu S1** (`01 - Hồ sơ đăng ký IT Hackathon.doc`): soạn sớm từ Ngày 1 các mục **A, B1, B2 (tính cấp thiết & giá trị ứng dụng), B4 (tài liệu tham khảo), B5, B6**.<br>• Lắp ghép số liệu benchmark + ảnh SVG từ đội kỹ thuật & Hải Yến vào mục **B3**, biên tập trình bày chuẩn đẹp (xóa dòng hướng dẫn đỏ/vàng).<br>• Gom thông tin hành chính + thẻ SV của 4 thành viên; theo dõi fanpage BTC (`cseiu.info`) & thực hiện nộp form đăng ký. |

---

## 4. Lộ trình thực hiện (Xong sớm trước deadline 3–4 ngày để làm báo cáo)

**Mốc cứng của BTC:** Hạn chót đăng ký & nộp hồ sơ Vòng loại là **23:59 ngày 20/12/2026**.  
**Mục tiêu nội bộ của nhóm:** Đóng băng MVP vào **chiều 16/12**, dành trọn **17–18/12** làm & duyệt báo cáo, **nộp form vào ngày 19/12** (dư nguyên ngày 20/12 dự phòng).

| Ngày | Nam Hải (Lead / Infra / Checker) | Đồng Minh Dương (Algorithm / AI) | Hải Yến (Data / UI) | Đình Đạo (Market / Báo cáo S1) |
| :--- | :--- | :--- | :--- | :--- |
| **13/12 (Tối)** | Khởi tạo repo, phân nhánh, thống nhất interface `io_parser` & `checker`. | Nghiên cứu đề + thiết kế kiến trúc MVP v1 (BLF). | Clone 1.000 file dataset, xem qua cấu trúc JSON & `README.md`. | Đọc kỹ Mẫu S1 & Thể lệ; gom thông tin hành chính + thẻ SV 4 người. |
| **14/12 (Ngày 1)** | Hoàn thiện **Local Checker 100%** (`src/checker.py`) + unit test hình học. | Hoàn thiện **MVP v1 (BLF baseline)** chạy ra JSON hợp lệ. | Chạy **EDA 1.000 file** + chia tập Dev/Val + viết hàm vẽ **SVG**. | Viết xong bản nháp **Mục A, B1, B2 (phần thị trường), B4**. |
| **15/12 (Ngày 2)** | Test chéo MVP v1 lên checker BTC (`vercel.app`); cùng Dương xây lõi **NFP/IFP**. | Nâng cấp **MVP v2** (Metaheuristic tối ưu góc xoay & thứ tự đặt, xen kẽ bộ). | Hoàn thiện `benchmark/run_benchmark.py` + dựng **Web UI Demo v1**. | Viết xong bản nháp **Mục B5, B6**; chuẩn hóa trích dẫn tài liệu B4. |
| **16/12 (Ngày 3 — Đóng băng MVP)** | Tối ưu tốc độ chạy (< 90s/test), kiểm tra 0% vi phạm, **đóng băng code MVP v2** (17:00). | Tinh chỉnh tham số MVP v2, viết tài liệu mô tả thuật toán & AI cho B2/B5. | Chạy **Benchmark chính thức** (v1 vs v2), xuất bảng số liệu, biểu đồ & ảnh SVG đẹp. | Nhận gói số liệu + ảnh từ Yến/Hải/Dương, bắt đầu ghép vào **Mục B3**. |
| **17/12 (Ngày 4 — Báo cáo)** | Review kỹ thuật toàn bộ Mẫu S1 (toán học, ràng buộc, kiến trúc). | Review phần thuật toán/AI trong Mẫu S1 & cập nhật `AI_USAGE_AND_LICENSES.md`. | Hoàn thiện giao diện UI Demo & kiểm tra tính chính xác biểu đồ/ảnh trong báo cáo. | Hoàn thiện bản **Full Mẫu S1 (A1–B6)**, căn chỉnh format sạch đẹp. |
| **18/12 (Ngày 5 — Tổng duyệt)** | Họp nhóm 30 phút tổng duyệt Mẫu S1, kiểm tra xóa chữ đỏ/highlight vàng ở B6, ký tên Nhóm trưởng. | Tổng duyệt cùng nhóm; chuẩn bị ý tưởng mở rộng cho Vòng Chung kết. | Tổng duyệt cùng nhóm; đóng gói ảnh/video demo ngắn nếu cần. | Xuất bản chính thức Mẫu S1 (DOCX/PDF), rà soát toàn bộ hồ sơ. |
| **19/12 (Ngày 6 — NỘP SỚM)** | Xác nhận nộp thành công & backup hồ sơ. | Chuẩn bị nghiên cứu nâng cao cho Vòng Chung kết. | Chuẩn bị nâng cấp UI cho Vòng Chung kết. | **Điền form đăng ký trực tuyến & nộp Mẫu S1 trước 18:00.** |
| **20/12 (Buffer)** | Dự phòng xử lý nếu BTC có thông báo bổ sung (hạn chót 23:59). | — | — | Kiểm tra email/fanpage xác nhận đã đăng ký thành công. |

---

## 5. Cấu trúc thư mục Repo

```text
.
├── docs/
│   └── Tài liệu cuộc thi/        # Hồ sơ mẫu S1 (.doc), Đề thi (.docx), Thể lệ (.docx)
├── src/
│   ├── __init__.py
│   ├── io_parser.py              # Đọc/ghi JSON Input & Output (>= 9 chữ số thập phân)
│   ├── checker.py                # Local Checker hình học vector chính xác (Nam Hải)
│   └── solver.py                 # Thuật toán xếp rập BLF / NFP / Metaheuristic (Dương + Hải)
├── benchmark/
│   └── run_benchmark.py          # Chạy benchmark hàng loạt, thống kê WA, n, % vải, runtime (Hải Yến)
├── tests/
│   └── test_smoke.py             # Unit test kiểm thử I/O, checker và solver
├── AI_USAGE_AND_LICENSES.md      # Nhật ký khai báo công cụ AI & giấy phép thư viện (bắt buộc theo Thể lệ)
├── requirements.txt              # Danh sách thư viện Python
├── .gitignore
└── README.md
```

---

## 6. Hướng dẫn cài đặt & Quy trình làm việc với Git

### 6.1. Cài đặt môi trường (Python 3.10+)
```powershell
git clone https://github.com/HSV-HUST/Hackathon_Beyond_The_Limit.git
cd Hackathon_Beyond_The_Limit

python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 6.2. Tải Dataset (không push lên repo)
```powershell
git clone https://github.com/miqua2308/ITHackathon.git data/ITHackathon
```
*(Thư mục `data/` đã được đưa vào `.gitignore` để tránh push 1.000 file JSON lên repo.)*

### 6.3. Chạy kiểm thử & Benchmark
```powershell
# Chạy unit tests
python -m unittest discover -s tests -v

# Chạy benchmark trên 10 file đầu tiên
python -m benchmark.run_benchmark data/ITHackathon --limit 10
```

### Web UI Demo (Issue #6)

Từ thư mục gốc, sau khi cài các thư viện ở mục 6.1, chạy `python -m ui.server` và mở http://127.0.0.1:8765. Trên Windows có thể mở `Mo-demo.bat` để tạo môi trường và chạy demo.

Web gọi `src.solver.solve` của phiên bản đang chạy. Nếu hàm trả về danh sách rỗng và còn thời gian, web dùng `NfpSheet` ở góc 0° trong thời gian còn lại. Nhãn **NFP (demo)** cho biết kết quả này chỉ dùng để minh họa. Không dùng kết quả dự phòng để so sánh BLF trong benchmark.

Trang tự chạy bộ mẫu minh họa trong `ui/sample.json`. Để thử dữ liệu BTC, chọn hoặc kéo một tệp từ `data/ITHackathon/train`, đặt giới hạn 1–120 giây và chọn **Chạy xếp rập**. Thời gian hiển thị là thời gian solver. Chọn màu của từng bộ để xem riêng, nhấn lại để xem tất cả. **Tải SVG** xuất toàn bộ sơ đồ. Nhấn Ctrl+C trong cửa sổ lệnh để dừng máy chủ.

### 6.4. Quy định Git: Tạo nhánh, Pull, Push & Duyệt Merge

> **Nguyên tắc cốt lõi:** Nhánh `main` được bảo vệ (**Branch Protection**). **Cấm push trực tiếp lên `main`**. Mọi thay đổi đều phải tạo **Pull Request (PR)** và **chỉ Team Lead – Nam Hải (`@NAMHAIIT2HUST`)** có quyền duyệt (Approve) và Merge vào `main`.

#### 1. Quy tắc đặt tên nhánh (Branch Naming)
Luôn tách nhánh mới từ `main` mới nhất theo định dạng `<loại>/<tên-ngắn-gọn>`:
- `feat/<tên>`: Tính năng mới (ví dụ: `feat/checker`, `feat/solver-blf`, `feat/solver-ai`, `feat/ui-visualizer`).
- `fix/<tên>`: Sửa lỗi (ví dụ: `fix/svg-y-axis`, `fix/gap-tolerance`).
- `data/<tên>`: Xử lý dữ liệu / benchmark (ví dụ: `data/eda-benchmark`).
- `docs/<tên>`: Tài liệu, báo cáo Mẫu S1, README (ví dụ: `docs/proposal-s1`).
- `chore/<tên>`: Cấu hình, test, refactor nhỏ.

#### 2. Quy trình Pull – Code – Push chuẩn (bắt buộc làm mỗi ngày)
```powershell
# Bước 1: Luôn cập nhật main mới nhất trước khi làm việc
git checkout main
git pull origin main

# Bước 2: Tạo nhánh mới (nếu bắt đầu task mới)
git checkout -b feat/ten-task

# (Hoặc nếu đã có nhánh, đồng bộ main mới nhất vào nhánh mình để tránh conflict)
git checkout feat/ten-task
git merge main

# Bước 3: Code, chạy test và kiểm tra file thay đổi
python -m unittest discover -s tests -v
git status

# Bước 4: Commit rõ ràng (theo Conventional Commits) và Push lên nhánh riêng
git add <các-file-liên-quan>
git commit -m "feat: mô tả ngắn gọn việc đã làm"
git push -u origin feat/ten-task
```

#### 3. Quy ước Commit Message
Dùng tiền tố rõ ràng: `feat:`, `fix:`, `docs:`, `data:`, `test:`, `refactor:`, `chore:`.
- Ví dụ tốt: `feat: implement bottom-left fill baseline with 15-deg rotation`
- Tránh viết: `update`, `fix bug`, `done`.

#### 4. Quy trình tạo Pull Request (PR) & Duyệt Merge
1. Sau khi `git push`, vào GitHub tạo **Pull Request** từ nhánh của bạn vào `main`.
2. Điền đầy đủ mẫu PR (liên kết Issue bằng `Closes #<số-issue>`, mô tả thay đổi, kết quả test).
3. GitHub sẽ tự động gắn reviewer là **@NAMHAIIT2HUST** (qua `.github/CODEOWNERS`).
4. **Nam Hải** sẽ review code, yêu cầu chỉnh sửa nếu cần (Request Changes) và là người duy nhất bấm **Merge** vào `main` sau khi đạt yêu cầu.
5. **Không tự ý merge, không force-push (`git push -f`)** lên nhánh chung, không push thư mục `data/`, `.venv/`, file output/SVG tạm.
6. Nếu cài thư viện mới hoặc dùng công cụ AI hỗ trợ, **bắt buộc** cập nhật `requirements.txt` và [AI_USAGE_AND_LICENSES.md](AI_USAGE_AND_LICENSES.md) ngay trong PR đó.

---

## 7. Tài nguyên & Lịch trình chính thức của cuộc thi

- **Link Demo & Checker chính thức:** https://it-hackathon-2026.vercel.app/
- **Link Dataset (1.000 test):** https://github.com/miqua2308/ITHackathon.git
- **Fanpage cập nhật thông báo & form đăng ký:** https://www.facebook.com/cseiu.info
- **Các mốc chính thức:**
  - `20/12/2026 (23:59)`: Hạn chót đăng ký & nộp đề cương Vòng loại.
  - `21/12/2026`: Chấm Vòng loại (chọn tối đa 10 đội).
  - `22/12/2026`: Công bố danh sách & hướng dẫn kỹ thuật.
  - `26/12 – 27/12/2026`: Vòng Chung kết lập trình 24+ giờ, thuyết trình và trao giải.
