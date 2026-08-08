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
│         Title + Description + Syllabus (weighted, None-aware)   │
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
  `Course(id, title, title_norm, description, outcomes, subject_tags, sections_json, provider, academic_level, difficulty, workload, rating_score, enrollment, certificate_type, financial_aid, url, source)`
* **Chuẩn hóa ngữ nghĩa field**: mỗi nguồn nhét nội dung khác nhau vào cùng một key thô, nên `extract_mediated_content()` định tuyến lại theo nguồn — `outcomes` chỉ chứa chuẩn đầu ra thật, `sections_json` chỉ chứa cấu trúc môn học thật, phân loại ngành của MIT tách sang `subject_tags`. Field rỗng là khoảng trống trung thực để engine bỏ qua, tốt hơn là nhồi text sai loại vào.
* **Source Views Mapping**: Thiết lập quy tắc ánh xạ Logic/Datalog giữa từng cấu trúc collection thô về Mediated Schema.
* **Data Unfolding & Materialization**: Chuyển đổi và nhúng toàn bộ dữ liệu thô đã được chuẩn hóa vào collection **Silver** `integrated_data` trong MongoDB. Việc đọc/ghi cả một layer gói trong `storage.py` (`LayerStorage`).

### 3. Tầng 3: Text Preprocessing & Tokenization (Tiền xử lý Văn bản)
Tách theo nơi dữ liệu thực sự cần: mỗi phần chạy đúng tầng sở hữu dữ liệu đó, tránh dồn hết vào bước transform.
* **Làm sạch HTML (Bronze/crawler)**: `TextPreprocessor.sanitize_text()` gỡ thẻ HTML/entity/URL, giữ nguyên chữ hoa-thường và dấu câu. Chạy ngay tại crawler (`build_raw_document` trong `crawlers/base.py`, và tại `coursera.py` cho field `description` lấy từ JSON-LD) vì mỗi nguồn có markup thô khác nhau — xử lý sát nguồn tránh Silver phải biết chi tiết HTML từng site.
* **Tách từ & chuẩn hóa để so khớp (Gold)**: `TextPreprocessor.clean_text()`/`tokenize()` (lowercasing, bỏ ký tự đặc biệt, lọc stopwords) chạy trong `MultiLevelSimilarityEngine.precompute()` — chỉ dùng cho việc tính điểm tương đồng, không đụng vào text gốc hiển thị.
* **Tạo trọng số Corpus IDF (Gold)**: `CorpusIDF` (trong `text_preprocessor.py`) tính **Inverse Document Frequency** trên toàn kho khóa học, đóng băng ra `data/corpus_idf.json` và dùng chung cho cả pipeline lẫn evaluation — xem Tầng 4.

Tầng Silver (`silver_integration.py`) không chạm text-cleaning nào — chỉ map schema (LAV), dedup theo `url`, và chuẩn hóa kiểu dữ liệu (`rating_score`, `enrollment`, `financial_aid`...).

### 4. Tầng 4: Multi-Level Similarity Engine (Bộ tính độ tương đồng đa tầng)

Điểm cuối là **trung bình có trọng số trên những feature thực sự so sánh được** của cặp đang xét:

$$FinalScore(A,B) = \frac{\sum_k w_k \cdot Sim_k(A,B)}{\sum_k w_k} \quad \text{với } k \text{ chạy trên các feature có } Sim_k \neq \text{None}$$

`Sim_k = None` nghĩa là **một trong hai bên không có dữ liệu ở field đó** — khác hẳn với "so ra 0 điểm". Nếu tính None thành 0, một môn sẽ bị trừ điểm chỉ vì nguồn của nó không công bố field đó. Feature thiếu bị loại khỏi cả tử số lẫn mẫu số, phần trọng số còn lại tự chuẩn hóa lại về 1.

#### Ba feature

| # | Feature | Trọng số | Kỹ thuật | Nguồn dữ liệu (Silver) |
|---|---|---|---|---|
| 1 | **Title Similarity** | **0.35** | `max(` Levenshtein normalized similarity, Jaccard trên tập token `)` | `title_norm` |
| 2 | **Description Similarity** | **0.45** | TF-IDF Cosine Similarity, IDF lấy từ corpus đóng băng | `description` |
| 3 | **Syllabus Similarity** | **0.20** | Monge-Elkan best-match trung bình hai chiều trên danh sách chương mục | `sections_json` |

**1. Title** dùng `title_norm` — bản đã gỡ tiền tố mã môn. Stanford ghi tiêu đề dạng `"CS 46: Working with Data"` (100% số môn), ba nguồn còn lại không có mã trong tiêu đề; để nguyên thì tiền tố đó là hằng số riêng của một nguồn, làm lệch mọi phép so chéo nguồn.

**2. Description** là feature xương sống: đây là field duy nhất phủ 100% ở cả bốn nguồn, nên nhận trọng số cao nhất.

**3. Syllabus** so từng cặp chương mục bằng `0.4 × Sim(tên) + 0.6 × Sim(mô tả)`, lấy tối đa 6 chương mục mỗi môn để chặn chi phí $O(n \times m)$, rồi lấy trung bình best-match hai chiều (Monge-Elkan). Đây là feature duy nhất chạm tới **cấu trúc** đề cương, nhưng thưa: chỉ MIT (lecture list) và Coursera (module) có cấu trúc thật, nên nó chỉ kích hoạt ở **2.9% số cặp chéo nguồn**. Phần lớn cặp được chấm bằng title + description.

#### Corpus IDF đóng băng

IDF là **một phần của hàm chấm điểm**, không phải thống kê phụ trợ. Nếu tính lại mỗi lần chạy thì thêm vài môn mới là toàn bộ điểm số cũ dịch chuyển — nhãn vàng gán trước đó và ngưỡng đã hiệu chuẩn lập tức hết hiệu lực, evaluation mất tính tái lập.

Vì vậy `CorpusIDF.load_or_build()` tính một lần rồi lưu ra `data/corpus_idf.json` và tái sử dụng ở cả `main.py` lẫn `evaluation.py`. Muốn đổi phải chủ động chạy `--rebuild-idf`, và phải làm lại gold set + ngưỡng sau đó. Từ chưa từng xuất hiện trong corpus nhận IDF **cao nhất** ($\log(1+N)+1$, ứng với $df=0$) vì nó là từ hiếm nhất có thể.

#### Những feature đã loại bỏ

Bốn feature trong bản trước đã bị gỡ sau khi đo trên dữ liệu thật (1283 môn):

| Feature | Lý do loại |
|---|---|
| `prereqs` | Coverage **0%** ở MIT, Stanford, Harvard. Chỉ Coursera có 21% |
| `provider` | Mã hóa **danh tính nguồn**, ngược dấu với mục tiêu tìm trùng lặp *xuyên trường* |
| `level` | Mang hai thang khác nhau: MIT/Stanford là bậc học (Undergraduate/Graduate), Harvard/Coursera là độ khó (Introductory/Advanced) — không so được với nhau. Đã tách thành `academic_level` và `difficulty` ở Silver |
| `topics` | Trùng khít **100%** với tên các chương mục trong `sections_json` — cùng một dữ liệu bị đếm hai lần |
| `outcomes` | Vẫn giữ trong mediated schema nhưng không dùng làm feature: không cặp nguồn nào chia sẻ field này quá 24%, và MIT không công bố chuẩn đầu ra |

Kết quả được sắp xếp giảm dần và lưu vào collection **Gold** `similarity_pairs` trong MongoDB, kèm snapshot JSON tại `data/raw/similarity_report.json`.

---

## 📂 Cấu trúc Thư mục Project

```
.
├── config.py                 # Cấu hình kết nối MongoDB và thông số hệ thống
├── database.py               # Module kết nối MongoDB (PyMongo)
├── silver_integration.py     # Tầng 2: Ánh xạ LAV, Bronze -> Silver (integrated_data)
├── storage.py                # Đọc/ghi trọn một layer trong MongoDB
├── text_preprocessor.py      # Tầng 3: làm sạch, loại stopwords, tokenization, corpus IDF
├── multilevel_similarity.py  # Tầng 4: Động cơ tính độ tương đồng 3 tiêu chí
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
