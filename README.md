# Course Crawler & Data Integration Platform
> **Hệ thống Tích hợp & Đánh giá Độ tương đồng Khóa học Đa nguồn**

Hệ thống tích hợp dữ liệu khóa học quy mô lớn từ nhiều nguồn đa dạng (MIT OCW, Coursera, edX, Stanford, Udemy...) áp dụng mô hình kiến trúc **LAV (Local As View)**, chuẩn hóa cơ sở dữ liệu trên **DuckDB & MongoDB**, xử lý ngôn ngữ tự nhiên (NLP) và đánh giá độ tương đồng đa tầng (**Multi-Level Similarity Engine**).

---

## 🏗️ Kiến trúc Hệ thống (4 Tầng)

Hệ thống được thiết kế theo 4 tầng xử lý dữ liệu chuẩn hóa:

```
┌─────────────────────────────────────────────────────────────────┐
│ Tầng 1: Raw Data Sources (MongoDB Collections)                   │
│         mit_ocw | coursera | edx | stanford | udemy             │
└─────────────────────────────────────────────────────────────────┘
                                │
                                ▼
┌─────────────────────────────────────────────────────────────────┐
│ Tầng 2: LAV Integration Layer (DuckDB Materialization)          │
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
  - `edx`
  - `stanford`
  - `udemy`

### 2. Tầng 2: LAV Integration Layer (Tích hợp dữ liệu theo Local As View)
* **Mediated Schema**: Thiết lập cấu trúc dữ liệu chuẩn hóa chung cho đối tượng khóa học:
  `Course(id, title, desc, topics, outcomes, prereqs, provider, url, source, duration, rating, enrollment, certificate_type, financial_aid)`
* **Source Views Mapping**: Thiết lập quy tắc ánh xạ Logic/Datalog giữa từng cấu trúc collection thô về Mediated Schema.
* **Data Unfolding & Materialization**: Chuyển đổi và nhúng toàn bộ dữ liệu thô đã được chuẩn hóa vào hệ quản trị CSDL quan hệ hiệu năng cao **DuckDB** (`data/course_catalog.duckdb`).

### 3. Tầng 3: Text Preprocessing & Tokenization (Tiền xử lý Văn bản)
* **Làm sạch văn bản**: Loạt bỏ các thẻ HTML, ký tự đặc biệt, chuẩn hóa chữ thường (lowercasing), và lọc danh sách từ dừng (stopwords) tiếng Anh.
* **Tách từ (Tokenization)**: Tách các văn bản thuộc tính (Title, Description, Topics, Outcomes) thành tập các token.
* **Tạo trọng số Corpus IDF**: Tính toán **Inverse Document Frequency (IDF)** trên toàn bộ kho dữ liệu khóa học để phục vụ bài toán so khớp văn bản có trọng số.

### 4. Tầng 4: Multi-Level Similarity Engine (Bộ tính độ tương đồng đa tầng)
Áp dụng công thức tổng hợp điểm tương đồng có trọng số ($FinalScore = \sum_{k=1}^5 w_k \times Sim_k$):

1. **Title Similarity ($w_1 = 0.25$)**: Kết hợp **Edit Distance (Levenshtein)** và **Jaro-Winkler Similarity** để so sánh tên môn học.
2. **Description Similarity ($w_2 = 0.35$)**: So sánh nội dung mô tả chi tiết môn học bằng **TF-IDF Cosine Similarity**.
3. **Topic Matching ($w_3 = 0.15$)**: So sánh chương mục và chủ đề khóa học bằng **Overlap Ratio** và **Jaccard Index**.
4. **Outcomes Similarity ($w_4 = 0.15$)**: So sánh chuẩn đầu ra của khóa học qua thuật toán **Soft TF-IDF / Jaccard**.
5. **Prerequisites Similarity ($w_5 = 0.10$)**: So sánh môn học điều kiện/tiên quyết bằng **Exact Token Match & Overlap**.

Kết quả so khớp được sắp xếp và lưu trữ tự động vào file báo cáo `data/raw/similarity_report.json` và collection `course_similarity` trong **MongoDB**.

---

## 📂 Cấu trúc Thư mục Project

```
.
├── config.py                 # Cấu hình kết nối MongoDB và thông số hệ thống
├── database.py               # Module kết nối MongoDB (PyMongo)
├── lav_duckdb_integration.py # Tầng 2: Ánh xạ LAV & Materialized vào DuckDB
├── text_preprocessor.py      # Tầng 3: NLP làm sạch, loại stopwords, tokenization
├── multilevel_similarity.py  # Tầng 4: Động cơ tính độ tương đồng 5 tiêu chí
├── run_pipeline.py           # Pipeline chính điều phối toàn bộ 4 tầng
├── main.py                   # Script chạy crawler / demo dữ liệu
├── export_samples.py         # Export dữ liệu mẫu phục vụ kiểm thử
├── debai.txt                 # Yêu cầu kỹ thuật & đề tài chi tiết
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

### 3. Chạy Pipeline Tích hợp & So khớp Khóa học
Để thực thi toàn bộ quy trình từ Tầng 1 đến Tầng 4:
```bash
python run_pipeline.py
```

---

## 📊 Output Dự án
Sau khi chạy thành công `run_pipeline.py`:
- Dữ liệu chuẩn hóa LAV được lưu trữ trong CSDL **DuckDB**: `data/course_catalog.duckdb`.
- File báo cáo kết quả so sánh dạng JSON được xuất ra tại: `data/raw/similarity_report.json`.
- Kết quả cặp khóa học tương đồng cao được lưu trữ vào MongoDB collection `course_similarity`.
