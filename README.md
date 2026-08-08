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
│         Syllabus + Description + Title (weighted, None-aware)   │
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

`Sim_k = None` nghĩa là **một trong hai bên không có dữ liệu ở field đó** — khác hẳn "so ra 0 điểm". Feature thiếu rơi khỏi cả tử lẫn mẫu, phần trọng số còn lại tự chuẩn hóa về 1.

| # | Feature | Trọng số | Kỹ thuật | Field Silver |
|---|---|---|---|---|
| 1 | **Title** | 0.25 | `max(` Levenshtein normalized, Jaccard token `)` | `title_norm` |
| 2 | **Description** | 0.30 | TF-IDF Cosine, IDF từ corpus đóng băng | `description` |
| 3 | **Syllabus** | **0.45** | Tỉ lệ chương mục trùng trên môn ngắn hơn | `sections_json` |

`CorpusIDF` đóng băng ra `data/corpus_idf.json` và dùng chung cho `main.py` lẫn `evaluation.py`; đổi phải chủ động `--rebuild-idf`.

Kết quả sắp xếp giảm dần, lưu vào collection **Gold** `similarity_pairs`, kèm snapshot `data/raw/similarity_report.json`.

> Lý do chọn từng feature/trọng số, các feature đã loại và toàn bộ lịch sử hiệu chỉnh: xem [Trace: Nhật ký hiệu chỉnh Evaluation](#-trace-nhật-ký-hiệu-chỉnh-evaluation).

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
- Kết quả đối sánh (Gold) được lưu trong MongoDB collection `similarity_pairs`, kèm snapshot JSON tại `data/raw/similarity_report.json`.

---

## 🎯 Tuning trọng số & Ngưỡng đối sánh (evaluation.py)

`main.py` mặc định dùng ngưỡng `0.15` — số tạm để chạy thử, chưa có cơ sở. Quy trình tune bằng dữ liệu:

```bash
# 1. Lấy mẫu cặp course để gán nhãn tay
python evaluation.py --sample-pool --n 200
# -> điền cột `label` trong data/gold_labels.csv. Chạy lại không mất nhãn đã điền.

# 2. So sánh các bộ trọng số (mặc định, bỏ từng feature, uniform, ...)
python evaluation.py --ablate
# -> xếp hạng theo Average Precision. "drop_w_X" > "default" nghĩa là feature X gây nhiễu.

# 3. Ngưỡng từ phân bố null (cặp khác nguồn ngẫu nhiên)
python evaluation.py --calibrate --alpha 0.001
```

> Thiết kế nhãn, cách lấy mẫu, metric và các quyết định đang treo: xem [Trace](#-trace-nhật-ký-hiệu-chỉnh-evaluation).

---

## 🔬 Trace: Nhật ký hiệu chỉnh Evaluation

Mục này ghi lại **vì sao** công thức có hình dạng hiện tại. Mọi quyết định đều xuất phát từ số đo trên corpus thật (1283 môn: MIT 256, Stanford 416, Harvard 238, Coursera 373), không từ giả định.

### T1 — Sửa ánh xạ mediated schema

Bốn crawler đều ghi `skills` và `syllabus_sections`, nhưng mỗi nguồn nhét một thứ khác nhau vào, và Silver map thẳng qua:

| Nguồn | `skills` thật là gì | `syllabus_sections` thật là gì |
|---|---|---|
| MIT | phân loại ngành (`Engineering`, `Mathematics`) | lecture list — **cấu trúc thật** |
| Stanford | mã yêu cầu tốt nghiệp (`alluniversity`, `WAY-SI`) | `objectives` — **thật ra là outcomes** |
| Harvard | outcomes thật | bản sao của outcomes |
| Coursera | outcomes thật (`teaches`) | module — **cấu trúc thật** |

Hệ quả đo được: `mit × harvard` báo **90%** cùng có `outcomes`. Sau khi route đúng, con số thật là **0%** — trước đó đang so taxonomy ngành của MIT với chuẩn đầu ra của Harvard.

`extract_mediated_content()` route lại theo nguồn: `outcomes` chỉ chứa chuẩn đầu ra, `sections_json` chỉ chứa cấu trúc thật, taxonomy MIT tách sang `subject_tags`.

Cùng đợt: tách `level` thành `academic_level`/`difficulty` (hai thang khác nhau), thêm `title_norm` gỡ tiền tố mã môn kiểu `"CS 46: "` (Stanford 100%, ba nguồn kia 0%).

### T2 — Bảy feature xuống ba

| Feature bị loại | Số đo |
|---|---|
| `prereqs` | coverage **0%** ở MIT/Stanford/Harvard, 21% Coursera |
| `provider` | mã hóa **danh tính nguồn** — ngược dấu mục tiêu tìm trùng lặp xuyên trường |
| `level` | hai thang không so được; Harvard 100% một giá trị (entropy = 0) |
| `topics` | trùng khít **100%** tên chương mục — cùng dữ liệu đếm hai lần |
| `outcomes` | giữ trong schema nhưng không làm feature: không cặp nguồn nào chia sẻ quá **24%**, MIT 0% |

Co-availability cặp **chéo nguồn** sau khi route đúng:

```
                outcomes  sections
mit x stanford        0%        0%
mit x harvard         0%        0%
mit x coursera        0%       18%
stanford x harvard   21%        0%
stanford x coursera   6%        0%
harvard x coursera   24%        0%
```

### T3 — Corpus IDF đóng băng

IDF là **một phần của hàm chấm điểm**. Tính lại mỗi lần chạy thì thêm vài môn là toàn bộ điểm số cũ dịch chuyển — nhãn vàng đã gán và ngưỡng đã hiệu chuẩn lập tức hết hiệu lực.

Hai sửa đổi: (i) đóng băng ra `data/corpus_idf.json`, dùng chung cho pipeline lẫn evaluation, đổi phải chủ động `--rebuild-idf`; (ii) từ ngoài từ điển (OOV) nhận IDF **cao nhất** ($\log(1+N)+1$, ứng $df=0$) — trước đó mặc định `1.0` là **sàn**, tức coi từ chưa từng thấy như từ có mặt ở mọi tài liệu.

### T4 — Nâng trọng số Syllabus lên cao nhất (0.45)

**Lập luận cũ sai**: "syllabus thưa (chỉ 2.9% cặp chéo nguồn) nên trọng số thấp" đã lẫn lộn **độ phủ** với **độ giàu thông tin**. Vì công thức renormalize, trọng số chỉ được áp lên đúng những cặp *có* feature đó — với 97% cặp còn lại, `w_syllabus` bằng 0.20 hay 0.45 đều không đổi gì:

```
0.35 / 0.45 / 0.20  ->  cặp thiếu syllabus: title 43.8%, desc 56.2%
0.25 / 0.30 / 0.45  ->  cặp thiếu syllabus: title 45.5%, desc 54.5%
```

Nội dung giảng dạy mới là bằng chứng mạnh nhất về trùng lặp: hai môn có thể đặt tên và mô tả rất khác mà vẫn dạy cùng các chương. Nâng `w_syllabus` lên **0.45**, nhưng phải sửa bốn lỗi implementation trước, nếu không chỉ khuếch đại nhiễu:

| | Lỗi | Sửa |
|---|---|---|
| **a** | Nhánh so mô tả chương **chưa từng chạy** — 0/4406 chương có `description` | Bỏ nhánh, chương = đúng tiêu đề của nó |
| **b** | Tiền tố hằng số theo nguồn: `"Lecture 01:"` (MIT), `"Week 3:"` (Coursera) — đúng bệnh của `"CS 46:"` | Strip tiền tố + lọc chương hành chính (`Introduction`, `Final Exam`, `Course Wrap-Up`...) |
| **c** | Cắt 6 chương **đầu**: MIT p50 = 25 chương (max 266) nên chỉ còn tuần 1, phần giống nhau ở mọi môn | Lấy mẫu trải đều toàn danh sách, nâng cap lên 12 |
| **d** | Monge-Elkan là aggregator sai: "6/10 chương trùng" với môn 25 chương ra **0.465** vì trung bình bị kéo tụt hai lần (4 chương lệch + chênh độ dài) | Đổi sang **tỉ lệ phủ**: `min(matched_A, matched_B) / min(|A|, |B|)` → đúng **0.6** |

Chạy thật lộ thêm hai lỗi nữa:

| | Lỗi | Sửa |
|---|---|---|
| **e** | Syllabus 1 chương cho điểm **1.0** tầm thường (mẫu số là môn ngắn hơn). `Introduction to Robotics on AWS` (1 module) khớp 1.0 với môn MIT bất kỳ | `MIN_SECTIONS_COMPARED = 3`, dưới ngưỡng thì `None`. Ảnh hưởng 5% số môn có sections |
| **f** | Levenshtein khớp giả trên filler chung: `"introduction to robotics on aws"` vs `"introduction and optimization problems"` vượt 0.5 trên ký tự dù **không chung từ khóa nào** | So chương chỉ bằng token: `0.5 × Jaccard + 0.5 × Containment`, bỏ edit distance |

Kết quả sau khi sửa — top cặp chéo nguồn có syllabus trở nên hợp lý:

```
0.4622  T=0.58 D=0.31 S=0.50   [coursera] Neural Networks and Deep Learning
                               [mit]      Hands-On Deep Learning
0.4461  T=0.17 D=0.22 S=0.75   [coursera] Matrix Algebra for Engineers
                               [mit]      Calculus Revisited: Multivariable Calculus
```

### Đang treo

- **Nhãn 3 lớp chưa implement.** Đã thống nhất gán nhãn ordinal `0` khác / `1` trùng một phần / `2` trùng lặp, nhưng `evaluation.py` vẫn nhị phân: `ablate()` chỉ nhận `"0"/"1"` và **bỏ im lặng** dòng nhãn `2`; `_average_precision()` cộng nhãn nên `2` thành 2 positive; `_best_f1()` so `l == 1` nên `2` bị tính là negative.
- **Metric ordinal**: chưa có nDCG, Spearman, hai chế độ strict (`label==2`) / loose (`label>=1`), bootstrap CI, train/test split (hiện chọn cả trọng số lẫn ngưỡng trên cùng tập nhãn → overfit).
- **Sampling**: vẫn 10 bucket đều theo score, sẽ ra gần như toàn nhãn 0. Cần 4 tầng (top-K / dải giữa / random / seeded positives) và ghi `stratum` + xác suất chọn.
- **`--calibrate` có giả định sai**: lấy cặp chéo nguồn làm phân bố null, nhưng đó chính là nơi trùng lặp thật nằm.
- **Cặp nội bộ một trường chiếm hết đầu bảng**: `CHEM 141`/`CHEM 143`, `MATH 19ACE`/`20ACE` — môn nối tiếp, không phải trùng lặp. Rubric gán nhãn phải xử lý (nhãn `1`, không phải `2`).
- **Levenshtein ở `sim_title`**: cùng bệnh với (f), chưa đổi.
