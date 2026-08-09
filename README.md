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
  `Course(id, source, url, title, title_norm, description, outcomes, sections, provider, course_code, year)`
* **Mỗi thuộc tính đều có nơi tiêu thụ**: 11 field, không phải 21 như bản đầu. Gold so `title_norm`/`description`/`sections`; `_identity_keys()` dedup trên `course_code`/`title`/`provider`/`description`/`year`; `id`/`url`/`source` định danh dòng. Những gì crawler cũng lấy về nhưng không ai đọc — và đo ra là **một nguồn mới có** hoặc là **hằng số theo nguồn** (tức chỉ chép lại `source`) — đã bị cắt: xem [T7](#t7--cắt-mediated-schema-21--11-field).
* **Chuẩn hóa ngữ nghĩa field**: mỗi nguồn nhét nội dung khác nhau vào cùng một key thô, nên bảng `SOURCE_VIEWS` định tuyến lại theo nguồn — `outcomes` chỉ chứa chuẩn đầu ra thật, `sections` chỉ chứa cấu trúc môn học thật. Field rỗng là khoảng trống trung thực để engine bỏ qua, tốt hơn là nhồi text sai loại vào.
* **Source Views Mapping**: Thiết lập quy tắc ánh xạ Logic/Datalog giữa từng cấu trúc collection thô về Mediated Schema.
* **Data Unfolding & Materialization**: Chuyển đổi và nhúng toàn bộ dữ liệu thô đã được chuẩn hóa vào collection **Silver** `integrated_data` trong MongoDB. Việc đọc/ghi cả một layer gói trong `storage.py` (`LayerStorage`).

### 3. Tầng 3: Text Preprocessing & Tokenization (Tiền xử lý Văn bản)
Tách theo nơi dữ liệu thực sự cần: mỗi phần chạy đúng tầng sở hữu dữ liệu đó, tránh dồn hết vào bước transform.
* **Làm sạch HTML (Bronze/crawler)**: `TextPreprocessor.sanitize_text()` gỡ thẻ HTML/entity/URL, giữ nguyên chữ hoa-thường và dấu câu. Chạy ngay tại crawler (`build_raw_document` trong `crawlers/base.py`, và tại `coursera.py` cho field `description` lấy từ JSON-LD) vì mỗi nguồn có markup thô khác nhau — xử lý sát nguồn tránh Silver phải biết chi tiết HTML từng site.
* **Tách từ & chuẩn hóa để so khớp (Gold)**: `TextPreprocessor.clean_text()`/`tokenize()` (lowercasing, bỏ ký tự đặc biệt, lọc stopwords) chạy trong `MultiLevelSimilarityEngine.precompute()` — chỉ dùng cho việc tính điểm tương đồng, không đụng vào text gốc hiển thị.
* **Tạo trọng số Corpus IDF (Gold)**: `CorpusIDF` (trong `text_preprocessor.py`) tính **Inverse Document Frequency** trên toàn kho khóa học, đóng băng ra `data/corpus_idf.json` và dùng chung cho cả pipeline lẫn evaluation — xem Tầng 4.

Tầng Silver (`silver_integration.py`) không chạm text-cleaning nào — chỉ map schema (LAV), tách mã môn khỏi title (`split_title_code`), và gộp trùng lặp (`_keep_newest_offering`). `sections` được làm phẳng thành **list tên chương mục** ngay tại đây (không phải JSON-string chứa dict như bản trước): không nguồn nào publish mô tả từng mục (0/4406), và key thừa duy nhất — `time_required` của Coursera — không ai đọc. Nhờ vậy Gold không cần biết shape dict thô của từng nguồn.

### 4. Tầng 4: Multi-Level Similarity Engine (Bộ tính độ tương đồng đa tầng)

Điểm cuối là **trung bình có trọng số trên những feature thực sự so sánh được** của cặp đang xét:

$$FinalScore(A,B) = \frac{\sum_k w_k \cdot Sim_k(A,B)}{\sum_k w_k} \quad \text{với } k \text{ chạy trên các feature có } Sim_k \neq \text{None}$$

`Sim_k = None` nghĩa là **một trong hai bên không có dữ liệu ở field đó** — khác hẳn "so ra 0 điểm". Feature thiếu rơi khỏi cả tử lẫn mẫu, phần trọng số còn lại tự chuẩn hóa về 1.

| # | Feature | Trọng số | Kỹ thuật | Field Silver |
|---|---|---|---|---|
| 1 | **Title** | 0.25 | `max(` Levenshtein normalized, Jaccard token `)` | `title_norm` |
| 2 | **Description** | 0.30 | TF-IDF Cosine, IDF từ corpus đóng băng | `description` |
| 3 | **Syllabus** | **0.45** | Tỉ lệ chương mục trùng trên môn ngắn hơn | `sections` |

`CorpusIDF` đóng băng ra `data/corpus_idf.json` và dùng chung cho `main.py` lẫn `evaluation.py`; đổi phải chủ động `--rebuild-idf`.

**Ba mức đầu ra.** Đề bài hỏi *mức độ* trùng lặp, nên mỗi cặp được **xếp hạng** chứ không chỉ chấm điểm. Ba mức cần **hai** điểm cắt (`n` lớp → `n−1` ranh giới), cả hai đọc từ gold set:

| Điểm | Mức | Nhãn |
|---|---|---|
| `< 0.22` | 0 | khác |
| `0.22 – 0.38` | 1 | trùng một phần |
| `≥ 0.38` | 2 | trùng lặp |

Trên 822.403 cặp: 98,00% mức 0 · 1,92% mức 1 · 0,08% mức 2.

Kết quả sắp xếp giảm dần, lưu vào collection **Gold** `similarity_pairs` kèm `overlap_level` và `overlap_label`, cùng snapshot `data/raw/similarity_report.json`.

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
├── evaluation.py             # Tuning trọng số & ngưỡng: sample-pool / ablate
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

`main.py` mặc định dùng ngưỡng `0.15` — số tạm, chưa có cơ sở. Hai lệnh để thay bằng quyết định có dữ liệu:

```bash
# 1. Sinh 180 cặp đáng gán nhãn -> data/gold_labels.csv
python evaluation.py --sample-pool

# 2. Điền cột `label`: 0 = khác, 1 = trùng một phần, 2 = trùng lặp
#    Rubric + ví dụ: data/LABELING.md. Gán bằng AI: data/LABELING_PROMPT.md. Chạy lại --sample-pool không mất nhãn đã điền.

# 3. Nếu gán bằng AI: ghép các lô output vào gold set (khớp theo course_id)
python evaluation.py --merge-labels data/ai_labels.csv

# 4. Quét toàn bộ không gian trọng số + đọc ngưỡng từ đường PR
python evaluation.py --ablate
```

`--ablate` chạy được từ **30 nhãn** trở lên, không cần điền hết 180 mới xem được kết quả.

**File nhãn cố ý không chứa điểm số.** Chỉ có `title`, `source`, `url` của hai môn — người (hoặc model) gán nhãn mở thẳng trang gốc để đánh giá. Không có cột `sim_*`/`final_score` vì nhìn thấy điểm trước khi gán nhãn sẽ bị neo theo nó, thành ra lấy đầu ra của hệ thống chấm chính hệ thống. Dòng cũng được **trộn ngẫu nhiên** để thứ tự không lộ cặp nào đang được xếp cao. `--ablate` tính lại `sim_*` từ Silver nên không mất gì.

**Lấy mẫu 2 tầng** (`sample_pool`):

| Tầng | n | Vai trò |
|---|---|---|
| `top` | 120 | 120 cặp điểm cao nhất — trải từ ~0.97 xuống ~0.35, đúng vùng đặt ngưỡng. Cho tín hiệu **precision** |
| `seed` | 60 | Cặp **chéo nguồn** chung ≥1 token `title_norm` có `idf ≥ p75`. Cho tín hiệu **recall** — đây là những cặp trùng thật mà công thức hiện tại có thể đang xếp thấp |

Chỉ lấy tầng `top` thì gold set chỉ đo được những gì công thức **đã** xếp cao, mù hoàn toàn với thứ nó bỏ sót.

**Quét trọng số** (`--ablate`): chỉ có 3 trọng số ràng buộc tổng = 1, nên quét thẳng toàn bộ simplex với bước 0.05 → 231 tổ hợp, chạy trong một giây. Không cần danh sách config viết tay — `uniform`, `desc_heavy`, `drop_w_title`... đều là điểm trên lưới này.

**Ngưỡng**: đọc từ đường Precision-Recall của bộ trọng số tốt nhất, báo cáo 3 điểm vận hành kèm **tiêu chí phát biểu rõ ràng** (`precision >= 0.80` / `max F1` / `recall >= 0.80`) thay vì một con số trần trụi.

**Hai điểm cắt ba mức**: quét chung cả cặp `(t₁, t₂)` tối ưu macro-F1, không giải hai bài toán nhị phân rời — chọn độc lập thì không có gì đảm bảo `t₁ < t₂`. In kèm ma trận nhầm lẫn 3×3.

Mọi bảng in **hai lần**: toàn bộ, và chỉ cặp chéo nguồn — đề bài là trùng lặp giữa các nguồn khác nhau, còn cặp nội bộ cùng trường phần lớn là môn nối tiếp và dễ hơn hẳn, để chung sẽ thổi phồng mọi con số.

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

Bảng `SOURCE_VIEWS` route lại theo nguồn: `outcomes` chỉ chứa chuẩn đầu ra, `sections` chỉ chứa cấu trúc thật. Hai biến thể `skills` không phải cả hai — taxonomy ngành của MIT, mã yêu cầu tốt nghiệp của Stanford — bị **bỏ**, không remap: một cột chỉ đúng một nguồn điền được thì không phải thuộc tính so sánh được.

Cùng đợt: thêm `title_norm` gỡ tiền tố mã môn kiểu `"CS 46: "` (Stanford 100%, ba nguồn kia 0%). `level` cũng được tách thành `academic_level`/`difficulty` vì nó trộn hai thang đo — về sau cả hai đều bị cắt ở [T7](#t7--cắt-mediated-schema-21--11-field).

### T2 — Bảy feature xuống ba

| Feature bị loại | Số đo |
|---|---|
| `prereqs` | coverage **0%** ở MIT/Stanford/Harvard, 21% Coursera |
| `provider` | mã hóa **danh tính nguồn** — ngược dấu mục tiêu tìm trùng lặp xuyên trường |
| `level` | hai thang không so được; Harvard 100% một giá trị (entropy = 0) |
| `topics` | trùng khít **100%** tên chương mục — cùng dữ liệu đếm hai lần |
| `outcomes` | giữ trong schema nhưng không làm feature: không cặp nguồn nào chia sẻ quá **24%**, MIT 0% (giữ vì 3/4 nguồn có, bật lại được nếu nguồn mới lấp được khoảng trống) |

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

### T5 — Harness tuning tối giản

`evaluation.py` viết lại quanh đúng hai câu hỏi cần trả lời — *trọng số nào* và *ngưỡng bao nhiêu* — bỏ mọi thứ không đổi được quyết định.

| Bỏ | Thay bằng |
|---|---|
| Danh sách config viết tay | Quét lưới 231 tổ hợp — trả lời "trên toàn không gian" thay vì "trong 8 cái tôi thử" |
| `_average_precision`, `_best_f1` tự chế | `sklearn.metrics` (đã có sẵn trong `requirements.txt`) |
| `--calibrate` | Ngưỡng từ đường PR. Giả định cũ sai: nó lấy cặp chéo nguồn làm phân bố null, mà đó chính là nơi trùng lặp thật nằm |
| Tầng `mid`, `random` | 60 cặp ngẫu nhiên trong 822k gần như chắc chắn là 60 nhãn `0` — tốn công gán, không thêm thông tin |
| nhãn nhị phân | nhãn ordinal `0`/`1`/`2`, nhị phân hóa hai chế độ `strict` (`==2`) và `loose` (`>=1`) |

Chống overfit **bằng cách đọc bảng, không bằng code**: 231 tổ hợp trên 180 nhãn thì argmax chắc chắn overfit, nên output in sẵn lời nhắc đọc **vùng đỉnh** rồi chọn số tròn trong đó. Rẻ hơn cross-validation và vẫn phát biểu được lập luận.

`--ablate` **tính lại** `sim_*` từ Silver theo `course_id` thay vì đọc cột trong CSV — công thức đã đổi hai lần, tune trên số đóng băng lúc lấy mẫu là tune công thức cũ. Có cảnh báo khi lệch.

### T6 — Hiệu chỉnh trên 154 nhãn

| | Trước | Sau |
|---|---|---|
| Trọng số | 0.25 / 0.30 / 0.45 | **giữ nguyên** — nằm trong vùng phẳng của cả hai mục tiêu |
| Ngưỡng | 0.15 (chọn tay) | **0.22 và 0.38** — hai điểm cắt ba mức |

Gold set: 154 cặp (38 trùng lặp · 41 một phần · 75 khác), trong đó 69 cặp chéo nguồn.

**Phát hiện chặn:** chỉ **1/69** cặp chéo nguồn có syllabus cả hai bên, nên `w_syllabus` **không kiểm chứng được** bằng tập nhãn này. Bảng "toàn bộ" báo `syllabus 0.95` thắng, bảng "chéo nguồn" báo `desc 0.95` thắng — ngược nhau vì cơ chế chuẩn hóa: với 68/69 cặp thiếu syllabus, bộ `0.00/0.05/0.95` rút gọn thành đúng `score = desc`. Trọng số 0.45 đến từ lập luận thiết kế, và chỉ tác động 2,9% số cặp.

**Đánh đổi thật** nằm giữa title và description, hai mục tiêu kéo ngược chiều: dồn về title thì AP_strict 0.454 → 0.650, dồn về desc thì AP_loose 0.810 → 0.895. Vùng title 0.10–0.25 phẳng (AP_strict 0.593→0.611), nhỏ hơn nhiễu ở n=69 với 16 dương → **đọc vùng phẳng, chọn số tròn, không lấy argmax**.

**Bằng chứng thứ hai cho việc không đuổi theo argmax:** bộ tối ưu AP_loose (`0.05/0.95/0.00`) chỉ đạt macro-F1 **0.574** trên bài toán ba lớp, trong khi bộ đang dùng đạt **0.770**. AP chỉ đo *thứ tự*, không đo *khoảng cách* — một bộ trọng số có thể xếp đúng thứ tự mà dồn cả ba lớp vào dải hẹp, không cắt ra ba vùng được.

Ma trận nhầm lẫn tại `0.22 / 0.38` (69 cặp chéo nguồn): đúng hoàn toàn 0.797, **lệch 2 bậc chỉ 3/69**. Lớp giữa khó nhất (recall 0.571) — hợp lý, vì đó vốn là vùng xám cả với người gán nhãn.

### T7 — Cắt mediated schema (21 → 11 field)

Đo tỉ lệ điền của từng field trên 1283 môn thật, đối chiếu với nơi field đó **thực sự được đọc** trong code:

| Field bị cắt | Số đo trên corpus thật | Vì sao cắt |
|---|---|---|
| `rating_score`, `enrollment` | chỉ Coursera, 55% | một nguồn có → không so được cặp chéo nguồn |
| `certificate_type`, `workload` | 100% ba nguồn nhưng **thang riêng từng nguồn** (`"1-1 units"` vs `"Self-paced"` vs `"Certificate of Completion"`) | không cùng đơn vị thì không phải một thuộc tính |
| `financial_aid` | 100% — nhưng giá trị là `source in [coursera, mit]` | chép lại `source` dưới tên khác |
| `department_raw` | 100% — từ vựng riêng từng nguồn (`"CS"` / `"computer science"` / `"business"`) | cần bảng ánh xạ ngành mới dùng được; chưa có thì là text chết |
| `academic_level` | MIT/Stanford 98–100%, Harvard/Coursera **0%** | chia cụm đúng theo nguồn |
| `difficulty` | Harvard/Coursera 55–100%, MIT/Stanford **0%** | cụm còn lại — cặp chéo nguồn không bao giờ có cả hai |
| `subject_tags` | MIT 100%, ba nguồn kia **0%** | một nguồn có |
| `term` | MIT/Stanford ~100% — không nơi nào đọc (`year` mới là khóa dedup) | trùng vai với `year` |

Còn lại **11 field, mỗi field có nơi tiêu thụ cụ thể**: `title_norm`/`description`/`sections` là ba feature của Gold; `course_code`/`title`/`provider`/`description`/`year` là khóa của `_identity_keys()`; `id`/`url`/`source` định danh dòng; `outcomes` giữ lại vì 3/4 nguồn có (xem bảng T2).

Kiểm chứng sau khi cắt: **1283 môn** và macro-F1 **0.758** trên tập nhãn — không đổi, đúng như kỳ vọng vì không field nào bị cắt từng đi vào công thức chấm điểm.

Một dây nối duy nhất: `CorpusIDF.build()` trước đây gộp cả `subject_tags` vào kho từ, nay chỉ còn `title_norm + description + outcomes`. `data/corpus_idf.json` vẫn là bản đóng băng cũ và **cố ý không rebuild** — rebuild sẽ rescore toàn bộ và làm ngưỡng đã hiệu chuẩn hết hiệu lực (T3). Lần `--rebuild-idf` tới sẽ dùng kho từ mới, và phải chạy lại `--ablate`.

`academic_level`/`difficulty` là ca đáng chú ý: tách `level` làm hai (T1) là **đúng** — trộn hai thang vào một cột là sai. Nhưng tách xong mới thấy mỗi nửa chỉ một cụm nguồn điền được, nên cột đúng vẫn là cột không so được. Sửa đúng một lỗi không tự động biến field thành hữu dụng.

### Giới hạn đã biết

- **Số liệu hiệu chỉnh là in-sample**: trọng số và ngưỡng đọc trên cùng tập nhãn, chưa tách train/test. Đủ để **biện minh một lựa chọn**, không đủ để công bố như số hiệu năng. Thêm `StratifiedKFold` là ~5 dòng khi cần.
- **Không hiệu chỉnh inverse-propensity**: lấy mẫu phân tầng nên P/R tuyệt đối không ngoại suy ra toàn corpus. AP dùng để **so tương đối giữa các bộ trọng số** — hợp lệ. Cột `sample_prob` vẫn ghi sẵn để sau này làm được.
- **Một người gán nhãn**, không có số đo độ nhất quán (kappa).
- Chưa có: nDCG, Spearman, P@10, bootstrap CI. Mỗi cái 2–5 dòng dùng hàm sklearn/scipy có sẵn, gắn sau không phải sửa cấu trúc.
- **Levenshtein ở `sim_title`** vẫn còn — cùng bệnh với lỗi (f) ở T4, chưa đổi.
