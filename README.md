# Course Crawler & Data Integration Platform
> **Hệ thống Tích hợp & Đánh giá Độ tương đồng Khóa học Đa nguồn**

Hệ thống tích hợp dữ liệu khóa học từ 1 công ty edtech (Coursera) và 3 trường đại học (MIT, Stanford, Harvard) áp dụng mô hình kiến trúc **LAV (Local As View)** kết hợp **Medallion Architecture (Bronze/Silver/Gold)**, lưu trữ toàn bộ trên **MongoDB** (mỗi layer là 1 collection, dễ đổi backend riêng cho từng layer sau này), xử lý ngôn ngữ tự nhiên (NLP) và đánh giá độ tương đồng đa tầng (**Multi-Level Similarity Engine**).

---

## 🏗️ Kiến trúc Hệ thống (4 Tầng)

Hệ thống được thiết kế theo 4 tầng xử lý dữ liệu chuẩn hóa:

```
┌─────────────────────────────────────────────────────────────────┐
│ Tầng 1: Raw Data Sources (MongoDB Collections)                   │
│         mit_ocw | coursera | stanford | harvard                 │
└─────────────────────────────────────────────────────────────────┘
                                │
                                ▼
┌─────────────────────────────────────────────────────────────────┐
│ Tầng 2: LAV Integration Layer (Silver: MongoDB `integrated_data`)│
│         Mediated Schema: Course(id, title, desc, topics, ...)     │
└─────────────────────────────────────────────────────────────────┘
                                │
                                ▼
┌─────────────────────────────────────────────────────────────────┐
│ Tầng 3: Text Preprocessing & Corpus IDF Tokenization            │
│         Cleaning, Stopwords Removal, Tokenization, IDF Build     │
└─────────────────────────────────────────────────────────────────┘
                                │
                                ▼
┌─────────────────────────────────────────────────────────────────┐
│ Tầng 4: Multi-Level Similarity Engine                           │
│         Title + Description + Topics + Outcomes + Prerequisites │
└─────────────────────────────────────────────────────────────────┘
```

---

Thiết kế chi tiết cho hệ thống:

```mermaid
---
config:
  layout: elk
---
flowchart TB
 subgraph S1["1. Raw Data Sources (MongoDB Collections)"]
        C1[("Collection 1<br>mit_courses")]
        C2[("Collection 2<br>coursera_courses")]
        C3[("Collection 3<br>edx_courses")]
  end
 subgraph Views["Source View Definitions (Logic Mapping)"]
        V1["View_MIT(t, d, top) :- Course(...)"]
        V2["View_Coursera(t, d, top) :- Course(...)"]
        V3["View_EdX(t, d, top) :- Course(...)"]
  end
 subgraph S2["2. LAV Integration Layer (Data Unfolding)"]
        MS["Mediated Schema Definition<br>Course(id, title, desc, topics)"]
        Views
        TRANS["Data Unfolding &amp; Materialization<br>(Extract &amp; Transform to Unified Schema)"]
  end
 subgraph Embedding["Feature Extraction (Sentence Transformers)"]
        E_TITLE["Encode Title Vector"]
        E_DESC["Encode Description Vector"]
        E_TOPIC["Encode Topics Vectors List"]
  end
 subgraph S3["3. Text Preprocessing & Vectorization"]
        CLEAN["Clean Text<br>(Strip HTML, Special Chars, Lowercase)"]
        Embedding
  end
 subgraph S4["4. Multi-Level Similarity Engine"]
        m1["1. Title Similarity<br>CosineSim(Title_A, Title_B)"]
        m2["2. Description Similarity<br>CosineSim(Desc_A, Desc_B)"]
        m3["3. Topic-level Matching Matrix<br>Bi-directional Average Best-Match"]
        SCORE["Score Aggregation (Weighted Sum)<br>Final_Score = w1*Sim_T + w2*Sim_D + w3*Sim_Top"]
  end
 subgraph S5["5. Output & Storage"]
        STORE[("Course Overlap Collection / Matrix")]
        REPORT["Export Overlap Report / Heatmap (%)"]
  end
    C1 --> TRANS
    C2 --> TRANS
    C3 --> TRANS
    MS --- Views
    Views --> TRANS
    TRANS --> CLEAN
    CLEAN --> E_TITLE & E_DESC & E_TOPIC
    E_TITLE --> m1
    E_DESC --> m2
    E_TOPIC --> m3
    m1 --> SCORE
    m2 --> SCORE
    m3 --> SCORE
    SCORE --> STORE
    STORE --> REPORT

    style S1 fill:#e1f5fe,stroke:#0288d1,stroke-width:2px
    style S2 fill:#e8f5e9,stroke:#388e3c,stroke-width:2px
    style S3 fill:#fff3e0,stroke:#f57c00,stroke-width:2px
    style S4 fill:#f3e5f5,stroke:#7b1fa2,stroke-width:2px
    style S5 fill:#ffebee,stroke:#d32f2f,stroke-width:2px
```


### 1. Tầng 1: Raw Data Sources (Nguồn dữ liệu thô)
* Lưu trữ dữ liệu thô thu thập từ nhiều nền tảng giáo dục khác nhau vào các collections riêng biệt trong **MongoDB**:
  - `mit_ocw`
  - `coursera`
  - `stanford`
  - `harvard`

### 2. Tầng 2: LAV Integration Layer (Tích hợp dữ liệu theo Local As View)
* **Mediated Schema**: Thiết lập cấu trúc dữ liệu chuẩn hóa chung cho đối tượng khóa học:
  `Course(id, title, desc, topics, outcomes, prereqs, provider, url, source, duration, rating, enrollment, certificate_type, financial_aid)`
* **Source Views Mapping**: Thiết lập quy tắc ánh xạ Logic/Datalog giữa từng cấu trúc collection thô về Mediated Schema.
* **Data Unfolding & Materialization**: Chuyển đổi và nhúng toàn bộ dữ liệu thô đã được chuẩn hóa vào collection **Silver** `integrated_data` trong MongoDB. Tầng lưu trữ được trừu tượng qua `storage.py` (`LayerStorage`), nên đổi backend cho Gold layer (ví dụ sang DuckDB) sau này chỉ cần thêm 1 class, không sửa code gọi.

### 3. Tầng 3: Text Preprocessing & Tokenization (Tiền xử lý Văn bản)
Tách theo nơi dữ liệu thực sự cần: mỗi phần chạy đúng tầng sở hữu dữ liệu đó, tránh dồn hết vào bước transform.
* **Làm sạch HTML (Bronze/crawler)**: `TextPreprocessor.sanitize_text()` gỡ thẻ HTML/entity/URL, giữ nguyên chữ hoa-thường và dấu câu. Chạy ngay tại crawler (`build_raw_document` trong `crawlers/base.py`, và tại `coursera.py` cho field `description` lấy từ JSON-LD) vì mỗi nguồn có markup thô khác nhau — xử lý sát nguồn tránh Silver phải biết chi tiết HTML từng site.
* **Tách từ & chuẩn hóa để so khớp (Gold)**: `TextPreprocessor.clean_text()`/`tokenize()` (lowercasing, bỏ ký tự đặc biệt, lọc stopwords) chạy trong `MultiLevelSimilarityEngine.precompute()` — chỉ dùng cho việc tính điểm tương đồng, không đụng vào text gốc hiển thị.
* **Tạo trọng số Corpus IDF (Gold)**: `main.py build_corpus_idfs()` tính **Inverse Document Frequency (IDF)** trên toàn bộ kho dữ liệu khóa học để phục vụ so khớp văn bản có trọng số.

Tầng Silver (`silver_integration.py`) không chạm text-cleaning nào — chỉ map schema (LAV), dedup theo `url`, và chuẩn hóa kiểu dữ liệu (`rating_score`, `enrollment`, `financial_aid`...).

### 4. Tầng 4: Multi-Level Similarity Engine (Bộ tính độ tương đồng đa tầng)
Áp dụng công thức tổng hợp điểm tương đồng có trọng số ($FinalScore = \sum_{k=1}^5 w_k \times Sim_k$):

1. **Title Similarity ($w_1 = 0.25$)**: Kết hợp **Edit Distance (Levenshtein)** và **Jaro-Winkler Similarity** để so sánh tên môn học.
2. **Description Similarity ($w_2 = 0.35$)**: So sánh nội dung mô tả chi tiết môn học bằng **TF-IDF Cosine Similarity**.
3. **Topic Matching ($w_3 = 0.15$)**: So sánh chương mục và chủ đề khóa học bằng **Overlap Ratio** và **Jaccard Index**.
4. **Outcomes Similarity ($w_4 = 0.15$)**: So sánh chuẩn đầu ra của khóa học qua thuật toán **Soft TF-IDF / Jaccard**.
5. **Prerequisites Similarity ($w_5 = 0.10$)**: So sánh môn học điều kiện/tiên quyết bằng **Exact Token Match & Overlap**.

Kết quả so khớp được sắp xếp và lưu trữ tự động vào collection **Gold** `evaluation_data` trong MongoDB, kèm bản snapshot JSON tại `data/raw/similarity_report.json` để xem nhanh.

---

## 📂 Cấu trúc Thư mục Project

```
.
├── config.py                 # Cấu hình kết nối MongoDB và thông số hệ thống
├── database.py               # Module kết nối MongoDB (PyMongo)
├── silver_integration.py     # Tầng 2: Ánh xạ LAV, Bronze -> Silver (integrated_data)
├── storage.py                 # Trừu tượng lưu trữ theo layer (Bronze/Silver/Gold), hiện chỉ có MongoDB
├── text_preprocessor.py      # Tầng 3: NLP làm sạch, loại stopwords, tokenization
├── multilevel_similarity.py  # Tầng 4: Động cơ tính độ tương đồng 5 tiêu chí
├── main.py                   # Entrypoint duy nhất: Bronze (crawl) -> Silver -> Gold
├── evaluation.py              # Tuning trọng số & ngưỡng: sample-pool / ablate / calibrate
├── docker-compose.yml        # Docker config khởi chạy MongoDB container
└── requirements.txt          # Danh sách thư viện Python phụ thuộc
```

---

## 🚀 Hướng dẫn Cài đặt & Chạy Dự án

### 1. Cài đặt Phụ thuộc
Đảm bảo đã cài đặt Python (Phiên bản >= 3.8):
```bash
pip install -r requirements.txt
```

### 2. Khởi chạy CSDL MongoDB
Khởi chạy dịch vụ MongoDB bằng Docker Compose:
```bash
docker-compose up -d
```

### 3. Chạy toàn bộ pipeline (Bronze -> Silver -> Gold)
```bash
python main.py                              # crawl + tích hợp + so khớp, mặc định mit/coursera/stanford/harvard
python main.py --sources mit stanford        # chỉ crawl 2 nguồn này
python main.py --skip-crawl                  # bỏ qua crawl, dùng lại raw_courses đã có
python main.py --crawl-only                  # chỉ crawl (Bronze), không chạy Silver/Gold
python main.py --score-threshold 0.1 --max-pairs 1000
```

---

## 📊 Output Dự án
Sau khi chạy `main.py` (không có `--crawl-only`):
- Dữ liệu thô (Bronze) nằm trong MongoDB collection `raw_courses`.
- Dữ liệu chuẩn hóa LAV (Silver) được lưu trong MongoDB collection `integrated_data`.
- Kết quả đối sánh (Gold) được lưu trong MongoDB collection `evaluation_data`, kèm snapshot JSON tại `data/raw/similarity_report.json`.

---

## 🎯 Tuning trọng số & Ngưỡng đối sánh (evaluation.py)

`main.py` mặc định dùng trọng số cố định và ngưỡng `0.15` — con số này không có cơ sở, chỉ để chạy thử. Để tune có căn cứ (thay vì đoán), dùng `evaluation.py`:

```bash
# 1. Lấy mẫu cặp course trải đều toàn dải điểm (không chỉ top) để gán nhãn tay
python evaluation.py --sample-pool --n 200
# -> mở data/gold_labels.csv, điền cột `label`: 1 = 2 course thực sự trùng nội dung, 0 = không.
#    Chạy lại --sample-pool không mất nhãn đã điền (chỉ bổ sung dòng mới).

# 2. Sau khi có nhãn, so sánh nhiều bộ trọng số (mặc định, bỏ từng feature, uniform...)
python evaluation.py --ablate
# -> xếp hạng theo Average Precision. Nếu "drop_w_X" > "default": feature X đang gây nhiễu, nên bỏ hoặc giảm trọng số.

# 3. Ngưỡng "trùng hay không" tính từ phân bố null (cặp khác nguồn ngẫu nhiên, coi như chắc chắn không trùng)
python evaluation.py --calibrate --alpha 0.001
# -> ngưỡng = phân vị (1-alpha) của phân bố đó. Có cơ sở thống kê, không phải số tự chọn.
```

Cách đọc kết quả `--calibrate`: nếu alpha=0.001 cho threshold=0.18, nghĩa là chỉ 0.1% cặp course khác nguồn ngẫu nhiên (gần như chắc chắn không trùng) đạt điểm ≥0.18 — vượt ngưỡng này mới đáng tin là trùng thật.
