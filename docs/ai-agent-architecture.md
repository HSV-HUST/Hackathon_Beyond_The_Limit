# Kiến trúc Thuật toán MVP v2 & Định hướng AI / AI Agent — IT Hackathon 2026

> Tài liệu kỹ thuật phục vụ trực tiếp cho **Mục B2 (Phương pháp & Tính sáng tạo)** và **Mục B5 (Định hướng phát triển Vòng Chung kết & AI có trách nhiệm)** trong Hồ sơ Thuyết minh **Mẫu S1**.

---

## 1. Tổng quan kiến trúc MVP v2 (Đã triển khai thực tế trong Repo)

Khác với cách tiếp cận lưới chữ nhật bao (AABB grid) ở MVP v1 (`src/solver.py::solve_blf`) vốn bỏ phí toàn bộ phần hõm của đa giác lõm (chiếm **71,87%** mảnh trong tập 1.000 file của BTC), **MVP v2 (`src/solver_v2.py`)** kết hợp 3 trụ cột kỹ thuật chạy 100% cục bộ (offline), xác định (`seed=42`) và đảm bảo **0% vi phạm** qua bộ kiểm định hình học vector (`src/checker.py`):

```mermaid
flowchart LR
    A["Input JSON (L, W, pieces)"] --> B["AI Geometric Scorer (src/ai_scorer.py)"]
    B --> C["Top-K Smart Angles + Priority Order"]
    C --> D["Stage 1: Fast 1-Angle NFP Seed (NfpSheet)"]
    D --> E["Stage 2: Interleaved Multi-Set (batch=2) + 0/180 Interlocking"]
    E --> F["Stage 3: Anytime Simulated Annealing (Warm NfpCache)"]
    F --> G["Atomic Complete-Set Commit & Deadline Guard"]
    G --> H["Valid JSON Output (>= 9 decimals) + SVG / Web UI"]
```

### 1.1. Bộ chấm điểm đặc trưng hình học nhẹ (`src/ai_scorer.py`)
- **Nguyên tắc tuân thủ đề thi:** Trích xuất đặc trưng hoàn toàn từ hình học đầu vào (không nhận diện tên file/mã băm, không kết nối mạng), suy luận thuần `numpy` trong `< 15 ms` ngay cả trên bộ 40 mảnh.
- **Vector đặc trưng 6 chiều $\phi(p, \theta)$:** Tỉ lệ diện tích (`area_ratio`), mật độ lấp đầy hộp bao (`bbox_fill_ratio`), tỉ số khung (`aspect_ratio`), độ lõm (`concavity`), độ gọn đẳng chu (`perimeter_compactness`) và độ phẳng cạnh đáy–trái (`bottom_left_flatness`).
- **Chọn góc thông minh & ghép cặp đảo chiều $180^\circ$:** Quét nhanh trục chính cực tiểu hóa chiều cao hộp bao (`find_principal_angle`) kết hợp các góc vuông chuẩn, luôn ghép cặp $(\theta^*, \theta^* + 180^\circ)$ để kích hoạt cơ chế **khóa đầu–đuôi (head-to-toe interlocking)** đặc thù của rập may mặc trong khi giữ `NfpCache` gọn nhẹ.

### 1.2. Xếp xen kẽ mảnh giữa nhiều bộ (`Interleaved Multi-Set Packing`)
- Thay vì đóng khung từng bộ rời rạc (`Bộ 1 -> Bộ 2 -> ...`), `solve_v2` gom cụm $k = 2$ bộ liên tiếp thành một đợt xếp chung:
  - Các mảnh lớn (thân quần/áo) của cả 2 bộ được đặt trước với góc xoay xen kẽ $0^\circ / 180^\circ$ để gài khít cạnh nghiêng vào nhau.
  - Toàn bộ mảnh nhỏ (túi, cạp, nẹp) của cả 2 bộ mới được thả vào tất cả các hốc lõm và khoảng trống còn lại trên miền khả thi $\text{IFP} \setminus \bigcup \text{NFP}$.
- **Đảm bảo tính trọn bộ nguyên tử:** Nếu cụm 2 bộ chạm biên phải trước khi đặt đủ mảnh, thuật toán `pop()` hoàn trả toàn bộ cụm dở dang và tự động hạ xuống nhồi bộ đơn (`batch_sets = 1`) ở phần đuôi tấm vải $\Rightarrow$ **0% lỗi thiếu mảnh**.

### 1.3. Anytime Simulated Annealing với hàm mục tiêu liên tục
- **Giải quyết vùng bằng phẳng của $WA$:** Vì $WA = L \times W - n \times A_{\text{bộ}}$ là hàm bậc thang theo số bộ nguyên $n$, `solve_v2` sử dụng hàm năng lượng liên tục trên cụm mẫu (warm `NfpCache`):
  $$E(S) = \text{max\_x}(S) + 10^{-4} \cdot \overline{x}(S)$$
  khi đánh giá cụm, và tiêu chuẩn từ điển $(-n, \text{max\_x})$ khi mở rộng toàn tấm vải. Việc ép ngắn chiều dài chiếm dụng $\text{max\_x}$ liên tục mở thêm không gian ở cuối khổ vải để nhét thêm bộ thứ $n+1$.
- **Kiến trúc Anytime & Fallback an toàn:** Giai đoạn 1 luôn chốt nhanh lời giải hợp lệ 1 góc trước khi mở rộng sang xen kẽ $0^\circ/180^\circ$ và SA; đồng thời giữ dự phòng `solve_blf` cho ngân sách thời gian cực ngắn trên file siêu nhiều đỉnh, cam kết dừng trước `deadline` và không bao giờ vượt giới hạn 120 giây.

### 1.4. Kết quả kiểm chứng sơ bộ (MVP v1 vs MVP v2)
- Trên `set_000587.json` (tập Dev, `6000 × 1500 mm`):
  - `5s`: MVP v1 (`solve_blf`) xếp **5 bộ (`15,64%`)** $\rightarrow$ MVP v2 (`solve_v2`) xếp **15 bộ (`46,92%`)**.
  - `15s` (kích hoạt đủ Xen kẽ bộ + SA): MVP v2 đạt **23 bộ (`71,94%` dùng vải)**, `0` vi phạm.
- Trên `set_000000.json`:
  - `5s`: MVP v1 xếp **6 bộ (`16,73%`)** $\rightarrow$ MVP v2 xếp **18 bộ (`50,19%`)**.
  - `15s`: MVP v2 đạt **26 bộ (`72,49%` dùng vải)**, `0` vi phạm.

---

## 2. Định hướng tích hợp AI / ML & AI Agent cho Vòng Chung kết (Mục B5 Mẫu S1)

Để đáp ứng yêu cầu kế thừa & phát triển thêm tại **Vòng Chung kết 24+ giờ (26–27/12/2026)** và tối ưu hóa điểm số ở **Tiêu chí 2 (Kỹ thuật & AI — 25 điểm)** cùng **Tiêu chí 6 (AI có trách nhiệm — 10 điểm)**:

### 2.1. Tầng Học máy (Offline ML trên 1.000 bộ rập BTC)
- **Pairwise NFP Affinity Model:** Huấn luyện offline (Gradient Boosted Trees / Lightweight MLP) trên đặc trưng hình học của cặp mảnh $(A, B)$ từ tập 1.000 file huấn luyện để dự đoán **điểm ăn khớp hình học** (mức độ lồng hõm của $B$ vào $A$ ở các góc tương đối), giúp chọn cặp mảnh khởi đầu và dẫn hướng toán tử đột biến trong Simulated Annealing / Beam Search thay vì chọn ngẫu nhiên.
- **Adaptive Time-Budget Predictor:** Dự đoán chi phí lạnh (cold NFP cost) từ tổng số đỉnh & độ lõm để tự động phân bổ tỉ lệ thời gian tối ưu giữa Giai đoạn 1 (khởi tạo), Giai đoạn 2 (xen kẽ) và Giai đoạn 3 (SA/Local Search).

### 2.2. Kiến trúc AI Agent hỗ trợ kỹ thuật viên giác sơ đồ (Marker-Making Copilot Agent)
```mermaid
flowchart TD
    U["Kỹ thuật viên giác sơ đồ (Web UI)"] --> AG1["Constraint Parser Agent (Canh sợi, phối size S-M-L, khe dao)"]
    AG1 --> OPT["Core Optimizer (NFP/IFP + Interleaved SA + ML Scorer)"]
    OPT --> CHK["Exact Vector Checker (0% vi phạm)"]
    CHK --> AG2["Visual Waste Inspector Agent (Phân tích vùng vải thừa trên SVG)"]
    AG2 --> U
```
1. **Constraint Parser Agent:** Chuyển đổi yêu cầu thực tế tại xưởng may (như ràng buộc canh sợi dọc `grainline` $0^\circ/180^\circ$, vải có hoa văn/kẻ sọc, phối tỉ lệ nhiều size S–M–L trên cùng một bàn cắt tại doanh nghiệp như PPJ Group) thành cấu hình ràng buộc toán học cho solver.
2. **Visual Waste & Bottleneck Inspector:** Dựa trên sơ đồ SVG đầu ra, tự động khoanh vùng các khoảng vải thừa lớn nhất ở biên phải và hốc lõm, giải thích trực quan nguyên nhân chưa xếp thêm được bộ $n+1$ và đề xuất nới góc/đổi khổ vải nếu cần.

### 2.3. Cam kết AI có trách nhiệm & Tuân thủ pháp luật (Luật TTNT 134/2025/QH15 & Điều 10 Thể lệ)
- **Minh bạch & Gắn nhãn AI:** Mọi đề xuất thứ tự/góc xoay hoặc phân tích do AI tạo ra đều được gắn nhãn rõ trên giao diện Web UI (`AI-guided NFP-SA` / `AI Suggestion`) để người dùng phân biệt rạch ròi với kết quả kiểm định hình học tất định của Checker.
- **Giám sát con người (Human-in-the-Loop):** Kỹ thuật viên luôn có quyền điều chỉnh giới hạn thời gian, lọc kiểm tra từng bộ trên SVG, tải file JSON/SVG và phê duyệt sơ đồ cắt cuối cùng trước khi đưa xuống máy cắt tự động.
- **An toàn dữ liệu doanh nghiệp:** Toàn bộ lõi tối ưu và suy luận ML chạy **100% cục bộ (offline)**, không gửi dữ liệu rập bí mật của Nhà tài trợ/doanh nghiệp ra dịch vụ AI đám mây bên ngoài (tuân thủ nghiêm Điều 10.4 Thể lệ).
