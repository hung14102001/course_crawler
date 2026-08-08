# Hướng dẫn gán nhãn `data/gold_labels.csv`

Điền cột **`label`** cho từng dòng. Cột `note` tùy chọn — ghi lý do khi phân vân, rất có ích lúc phân tích lỗi sau này.

## Câu hỏi cần trả lời

> **Hai môn này có dạy cùng một nội dung không?**

Chỉ xét **nội dung giảng dạy**. Bỏ qua: trường nào dạy, bậc học, độ khó, thời lượng, có chứng chỉ hay không, tên môn giống nhau bao nhiêu.

## Đánh giá dựa trên trang gốc, không dựa trên dữ liệu đã crawl

**Mở `url_1` và `url_2`**, đọc đề cương thật trên trang của trường/nền tảng rồi mới quyết định. Cần thì tra thêm trên internet (mã môn, tên môn, syllabus công bố).

Lý do: dữ liệu trong Silver là bản crawl rút gọn, có nguồn thiếu chương mục, có nguồn mô tả chỉ vài dòng. Gán nhãn dựa trên bản rút gọn đó thì nhãn kế thừa đúng những khoảng trống mà hệ thống đang có — không còn là thước đo độc lập nữa.

File CSV **cố ý không có** cột `sim_*` hay `final_score`. Nhãn phải độc lập với điểm hệ thống đã chấm; nhìn thấy điểm trước khi gán nhãn sẽ bị neo theo nó, và rốt cuộc là lấy đầu ra của hệ thống để chấm chính hệ thống.

Cột `stratum` chỉ để phân tích nội bộ — **bỏ qua khi gán nhãn**.

## Ba nhãn

### `2` — Trùng lặp
Một sinh viên học xong môn này thì **không cần học môn kia**. Chủ đề cốt lõi trùng nhau phần lớn.

| Ví dụ |
|---|
| Coursera `Neural Networks and Deep Learning` ↔ MIT `Hands-On Deep Learning` |
| MIT `Signals and Systems` ↔ Stanford `EE 102A: Signals and Systems I` |
| Coursera `Design Thinking for Innovation` ↔ Harvard `Design Thinking and Innovation` |

### `1` — Trùng một phần
Chồng lấn đáng kể nhưng **không thay thế được nhau** — khác phạm vi, khác độ sâu, hoặc là hai phần nối tiếp của cùng một chuỗi.

| Ví dụ | Vì sao là `1` chứ không phải `2` |
|---|---|
| Coursera `Matrix Algebra for Engineers` ↔ MIT `Calculus Revisited: Multivariable Calculus` | Chung phần đại số tuyến tính, nhưng mỗi bên còn nửa nội dung riêng |
| Stanford `MATH 19ACE: Calculus` ↔ `MATH 20ACE: Calculus` | **Môn nối tiếp** — học phần 1 rồi vẫn phải học phần 2 |
| Stanford `CHEM 141: Chemical Principles of Life I` ↔ `CHEM 143: ... II` | Nối tiếp, cùng chuỗi, nội dung kế nhau chứ không trùng |
| `Introduction to Machine Learning` ↔ `Deep Learning` | Một cái là tập con/phần mở rộng của cái kia |

> **Môn nối tiếp (Part I / II, số hiệu liền nhau) luôn là `1`, không bao giờ là `2`** — kể cả khi tên giống hệt nhau sau khi gỡ mã môn.

### `0` — Khác
Không chồng lấn đáng kể. Chung vài từ khóa chung chung không tính.

| Ví dụ |
|---|
| `Linear Algebra` ↔ `Organic Chemistry` |
| `Introduction to Robotics on AWS` ↔ `Introduction to Computational Thinking` — chỉ chung chữ "Introduction" |
| `Intensive Review of Nephrology` ↔ `Cybersecurity Tools` |

## Nguyên tắc khi phân vân

1. **Cùng lĩnh vực ≠ trùng lặp.** Hai môn CS khác nhau vẫn là `0`.
2. **Tên giống ≠ trùng lặp.** `Networks` (lý thuyết đồ thị mạng xã hội) và `Networks` (mạng máy tính) là `0`.
3. **Tên khác ≠ không trùng.** `Neural Networks` và `Deep Learning` có thể là `2`.
4. Phân vân giữa `1` và `2` → chọn **`1`**.
5. Phân vân giữa `0` và `1` → chọn **`0`**.

Hai quy tắc cuối giữ nhãn `2` cho những cặp thật sự rõ ràng, tránh thổi phồng kết quả.

## Gán nhãn bằng AI

Prompt sẵn dùng: [`LABELING_PROMPT.md`](LABELING_PROMPT.md) — buộc model tra cứu trên internet trước khi quyết định, và trả về danh sách chủ đề tìm được ở mỗi môn để kiểm chứng lại. Chỉ dùng với model có duyệt web.

## Sau khi gán xong

```bash
python evaluation.py --ablate
```

Chạy được từ **30 nhãn** trở lên — không cần điền hết mới xem được kết quả.
