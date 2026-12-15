# Phân tích dữ liệu và chọn tập kiểm thử – IT Hackathon 2026

**Một bộ điển hình có 25 mảnh và khoảng 969 đỉnh** (trung vị). Cả 1.000 bộ đều có mảnh lõm. Để thử nhanh, dùng [Dev](../benchmark/splits/dev.txt). Khi đã chốt cấu hình, dùng [Val](../benchmark/splits/val.txt) để so sánh các phiên bản và [Full](../benchmark/splits/full.txt) để tổng kết trên toàn bộ dữ liệu.

## Mỗi file mô tả gì?

Mỗi file JSON mô tả một tấm vải và các mảnh cần có để tạo ra một bộ sản phẩm. Phân tích khám phá dữ liệu (EDA) giúp nhóm ước lượng khối lượng xử lý hình học trước khi chạy thuật toán xếp vải. Ví dụ, một đa giác 5 đỉnh có `quantity = 3` đóng góp **1 loại mảnh, 3 mảnh và 15 đỉnh** vào thống kê của bộ.

Nhóm đã phân tích đủ 1.000 file trong `train/` của [dataset BTC](https://github.com/miqua2308/ITHackathon/tree/74dc598ba24ae50e4b483cc6d452a932927db66c/train), từ `set_000000.json` đến `set_000999.json`. Tất cả dùng tấm vải **6.000 × 1.500 mm**. Dataset gồm **11.593 loại mảnh** và **24.974 mảnh** nếu tính theo số lượng trong mỗi bộ. Tất cả mảnh trong bản dữ liệu này đều là đa giác.

## Phân bố trên 1.000 file

| Chỉ số | Nhỏ nhất | Q1 | Trung vị | Q3 | Trung bình | Lớn nhất |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Số loại mảnh/bộ | 6 | 9 | 12 | 14 | 11,59 | 16 |
| Tổng số mảnh/bộ | 9 | 19 | 25 | 30 | 24,97 | 40 |
| Tổng số đỉnh/bộ, tính theo số lượng mảnh | 307 | 751 | 968,5 | 1.232 | 1.008,10 | 2.501 |
| Tỉ lệ loại đa giác lõm trong mỗi bộ | 33,33% | 63,64% | 72,73% | 81,82% | 72,32% | 100% |
| Diện tích một bộ (mm²) | 201.517,71 | 304.237,78 | 420.050,40 | 569.099,00 | 462.671,13 | 1.350.210,06 |
| Cận trên số bộ theo diện tích | 6 | 15 | 21 | 29 | 22,51 | 44 |

Q1 và Q3 lần lượt là phân vị 25% và 75%, nội suy tuyến tính. Số đỉnh trên một loại đa giác nằm trong khoảng **4–96**, với trung vị **36** và trung bình **40,34**.

| Số đỉnh/loại đa giác | 4–8 | 9–16 | 17–32 | 33–64 | 65–96 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Số loại đa giác | 3.139 | 512 | 1.691 | 2.674 | 3.577 |

- **1.000/1.000 file có đa giác lõm.** Tỉ lệ gộp là 8.332/11.593 loại (**71,87%**) và 17.948/24.974 mảnh (**71,87%**) khi nhân theo `quantity`. Một đa giác được tính là lõm khi phần diện tích thiếu so với bao lồi, chia cho diện tích bao lồi, lớn hơn `1e-9`. Mẫu số của tỉ lệ lõm chỉ gồm đa giác.
- **Biên dạng nhiều đỉnh xuất hiện thường xuyên.** Có 6.251/11.593 loại đa giác (**53,92%**) có trên 32 đỉnh. Khi phân tích thời gian chạy, nên đối chiếu với tổng số đỉnh có tính `quantity` để phản ánh số mảnh solver thực sự phải xử lý.
- **244 file có cận trên từ 30 bộ trở lên.** Diện tích một bộ là $A_{\text{bộ}} = \sum_i q_i A_i$, với $q_i$ là số lượng của loại mảnh $i$. Cận $n_{\max} = \lfloor LW/A_{\text{bộ}}\rfloor$ chỉ xét tổng diện tích. Khe cắt 1 mm và hình dạng mảnh có thể làm số bộ xếp được thấp hơn. Với lời giải hợp lệ, có thể dùng $n_{\max} - n$ để báo cáo khoảng cách đến cận diện tích.

## Hai trường hợp để kiểm tra thuật toán

| File | Loại mảnh | Mảnh/bộ | Tổng đỉnh | Mảnh lõm | Diện tích bộ (mm²) | Cận trên (bộ) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `set_000000.json` | 6 | 12 | 455 | 8/12 | 250.928,31 | 35 |
| `set_000536.json` | 15 | 37 | 2.501 | 35/37 | 1.290.893,70 | 6 |

**Bộ có tổng số đỉnh lớn nhất là `set_000536.json`**. Tổng số đỉnh gấp 2,48 lần trung bình, trong khi mảnh nhiều đỉnh nhất của file này có 89 đỉnh. Có thể dùng ca này để đo chi phí kiểm tra va chạm khi xếp nhiều mảnh lõm. Với diện tích vải 9.000.000 mm², chia cho 1.290.893,70 mm² rồi làm tròn xuống cho cận 6 bộ.

Ở `set_000000.json`, mỗi bộ có ít đỉnh hơn nhưng cận lên tới 35 bộ. Khi so sánh thời gian chạy, hãy ghi cả số bộ thực tế đã xếp vì một bộ ít đỉnh vẫn có thể được lặp lại nhiều lần.

## Danh sách benchmark

| Tập | File | Mảnh/bộ | Tổng đỉnh/bộ | Cận diện tích | Mục đích |
| --- | ---: | ---: | ---: | ---: | --- |
| [Dev](../benchmark/splits/dev.txt) | 15 | 14–39 | 379–2.025 | 10–34 | Phát triển và tinh chỉnh |
| [Val](../benchmark/splits/val.txt) | 100 | 11–40 | 365–1.822 | 9–43 | So sánh các phiên bản solver |
| [Full](../benchmark/splits/full.txt) | 1.000 | 9–40 | 307–2.501 | 6–44 | Benchmark toàn bộ dữ liệu |

Dev và Val không trùng tên file. Full bao gồm cả hai tập. Để chọn mẫu, xếp hạng mỗi file theo ba đặc trưng có trọng số bằng nhau gồm số mảnh, tổng số đỉnh và tỉ lệ mảnh lõm, cả ba đều tính theo `quantity`. Các giá trị bằng nhau nhận hạng trung bình, còn tên file dùng để phá hòa khi tổng hạng bằng nhau. Chia thứ tự thành năm nhóm bằng nhau, lấy ba ca Dev trải trong mỗi nhóm và giữ hai đầu của toàn dải. Trong mỗi nhóm, loại Dev rồi lấy Val tại trung điểm của 20 khoảng đều trên thứ tự còn lại. Đây là độ khó ước lượng từ đầu vào. Runtime và chất lượng xếp thực tế cần đo bằng benchmark.

### 15 file Dev theo thứ tự thử

Mỗi hàng gồm ba file đại diện cho một nhóm 200 file. Cột tên ghi phần số trong `set_XXXXXX.json`, giữ cả các số 0 ở đầu.

| Mức phức tạp ước tính | Ba mã file Dev | Số file Val |
| --- | --- | ---: |
| Thấp nhất | `000587`, `000272`, `000037` | 20 |
| Thấp | `000857`, `000458`, `000591` | 20 |
| Trung bình | `000159`, `000940`, `000253` | 20 |
| Cao | `000949`, `000048`, `000408` | 20 |
| Cao nhất | `000814`, `000336`, `000167` | 20 |

Riêng `set_000536.json` đứng đầu theo số đỉnh. Việc chọn Dev dùng cả ba đặc trưng nên file này nằm ngoài danh sách Dev.

## Chạy lại

Từ thư mục gốc của repo, sau khi cài `requirements.txt`:

```sh
git clone https://github.com/miqua2308/ITHackathon.git data/ITHackathon
git -C data/ITHackathon checkout 74dc598ba24ae50e4b483cc6d452a932927db66c
python -m benchmark.run_eda data/ITHackathon
python -m benchmark.run_benchmark data/ITHackathon --manifest benchmark/splits/dev.txt
```

Lệnh EDA cập nhật ba danh sách và ghi chỉ số theo từng file vào `outputs/eda/instances.csv`. Mỗi dòng CSV ứng với một file. Cột `vertex_count_per_set` là tổng số đỉnh sau khi nhân số lượng, `max_vertices` là số đỉnh lớn nhất của một mảnh và `n_max` là cận diện tích.

Đổi tên danh sách trong lệnh benchmark thành `val.txt` hoặc `full.txt` để chạy tập tương ứng. Dùng `--limit` để kiểm tra nhanh một phần danh sách. Dataset gốc và CSV cục bộ nằm trong các thư mục đã được Git bỏ qua.
