# BÁO CÁO ĐỀ XUẤT DỰ ÁN (PROJECT PROPOSAL)

# HỆ THỐNG TÍCH HỢP DỮ LIỆU KHÓA HỌC KHÔNG ĐỒNG NHẤT VÀ ĐÁNH GIÁ ĐỘ TƯƠNG ĐỒNG ĐA TẦNG DỰA TRÊN KIẾN TRÚC LOCAL-AS-VIEW (LAV) VÀ DUCKDB

**Dự án**: Large-Scale Multi-Source Course Integration & Similarity Evaluation System  
**Môi trường thực thi**: Linux Environment, Python 3.8+, DuckDB, MongoDB, SQLite  
**Tập tin thực thi chính**: [run_pipeline.py](file:///home/hunglt26/dev/course_crawler/run_pipeline.py)

---

## MỤC LỤC
1. [CHƯƠNG 1: TỔNG QUAN ĐỀ TÀI VÀ SƠ ĐỒ KIẾN TRÚC TỔNG THỂ](#chương-1-tổng-quan-đề-tài-và-sơ-đồ-kiến-trúc-tổng-thể)
   - 1.1. Tính cấp thiết & Đặt vấn đề
   - 1.2. Ý tưởng giải pháp & Mục tiêu hệ thống
   - 1.3. Sơ đồ kiến trúc tổng thể 4 tầng
2. [CHƯƠNG 2: DIỄN GIẢI CHI TIẾT KIẾN TRÚC HỆ THỐNG (SYSTEM COMPONENTS)](#chương-2-diễn-giải-chi-tiết-kiến-trúc-hệ-thống)
   - 2.1. Tầng 1: Nguồn Dữ liệu Thô (Raw Data Sources Layer)
   - 2.2. Tầng 2: Tích hợp Dữ liệu LAV & Materialization (LAV Integration Layer)
   - 2.3. Tầng 3: Tiền xử lý NLP & Trọng số IDF Kho văn bản (Text Preprocessing & Corpus IDF Layer)
   - 2.4. Tầng 4: Động cơ Đánh giá Độ tương đồng Đa tầng (Multi-Level Similarity Engine Layer)
3. [CHƯƠNG 3: ĐÁNH GIÁ MỨC ĐỘ TRÙNG LẶP VÀ ĐỀ XUẤT PHƯƠNG PHÁP TÍNH SIMILARITY](#chương-3-đánh-giá-mức-độ-trùng-lặp-và-đề-xuất-phương-pháp-tính-similarity)
   - 3.1. Đề xuất 7 Phương pháp Tính toán Độ tương đồng cho từng Thuộc tính
     - 3.1.1. Title Similarity ($Sim_{Title}$)
     - 3.1.2. Description Similarity ($Sim_{Desc}$)
     - 3.1.3. Topics / Syllabus Sections Similarity ($Sim_{Topics}$)
     - 3.1.4. Outcomes Similarity ($Sim_{Outcomes}$)
     - 3.1.5. Prerequisites Similarity ($Sim_{Pre}$)
     - 3.1.6. Provider & Level Metadata Similarities ($Sim_{Provider}$, $Sim_{Level}$)
   - 3.2. Hàm Tổng hợp Điểm Tương đồng (Score Aggregation Function)
   - 3.3. Quy tắc Phân loại Mức độ Trùng lặp (Duplicate Classification & Threshold Rules)
4. [CHƯƠNG 4: QUY TẮC ÁNH XẠ LAV DATALOG VÀ SCHEMA DỮ LIỆU CHUẨN HÓA](#chương-4-quy-tắc-ánh-xạ-lav-datalog-và-schema-dữ-liệu-chuẩn-hóa)
   - 4.1. Định nghĩa Mediated Schema
   - 4.2. Danh sách Quy tắc Ánh xạ Datalog (Formal LAV Datalog Rules)
5. [CHƯƠNG 5: QUY TRÌNH THỰC THI PIPELINE VÀ ĐẦU RA DỮ LIỆU](#chương-5-quy-trình-thực-thi-pipeline-và-đầu-ra-dữ-liệu)
   - 5.1. Luồng thực thi chi tiết (Execution Flow)
   - 5.2. Định dạng Báo cáo JSON & CSDL MongoDB
6. [CHƯƠNG 6: ĐÁNH GIÁ HIỆU NĂNG, THỬ NGHIỆM VÀ KẾ HOẠCH MỞ RỘNG](#chương-6-đánh-giá-hiệu-năng-thử-nghiệm-và-kế-hoạch-mở-rộng)
   - 6.1. Đánh giá Độ phức tạp Thuật toán
   - 6.2. Kế hoạch Phát triển Mở rộng (Roadmap)

---

## CHƯƠNG 1: TỔNG QUAN ĐỀ TÀI VÀ SƠ ĐỒ KIẾN TRÚC TỔNG THỂ

### 1.1. Tính cấp thiết & Đặt vấn đề

Trong kỷ nguyên số hóa giáo dục, số lượng các nền tảng học trực tuyến (MOOCs - Massive Open Online Courses) như **MIT OpenCourseWare (MIT OCW)**, **Coursera**, **edX**, **Stanford Online**, và **Udemy** bùng nổ mạnh mẽ. Người học và nhà quản lý giáo dục phải đối mặt với hai thách thức lớn:

1. **Dữ liệu phân tán và Không đồng nhất (Heterogeneity)**:
   Mỗi nền tảng thiết kế cấu trúc lưu trữ dữ liệu hoàn toàn khác nhau. Coursera phân chia chi tiết các `syllabusSections` theo danh sách các chương mục; edX lưu trữ dưới dạng mảng các chuỗi `topics`; MIT OCW có cấu trúc tài liệu tĩnh dạng văn bản thô; Udemy bổ sung chi tiết các siêu dữ liệu thương mại như rating, enrollment, financial aid. Sự dị biệt này khiến việc truy vấn tập trung hoặc so sánh ngang hàng giữa các khóa học trở nên bất khả thi nếu không có giải pháp tích hợp dữ liệu hệ thống.

2. **Dư thừa & Trùng lặp nội dung (Content Duplication & Redundancy)**:
   Các nhà cung cấp nội dung thường xuất bản cùng một môn học (hoặc môn học có chuẩn kiến thức tương đương) trên nhiều nền tảng khác nhau (ví dụ: các môn học Khoa học Máy tính của MIT hay Stanford xuất hiện trên cả edX lẫn website chính thức). Việc phát hiện các khóa học trùng lặp hoặc có mức độ tương đồng cao là bài toán then chốt để xây dựng hệ thống gợi ý môn học, lộ trình chuyển đổi tín chỉ và kho tri thức giáo dục tích hợp.

### 1.2. Ý tưởng giải pháp & Mục tiêu hệ thống

Đề tài đề xuất giải pháp kiến trúc tổng thể giải quyết triệt để hai bài toán trên dựa trên 3 trụ cột kỹ thuật:

1. **Tích hợp dữ liệu theo Mô hình Local-As-View (LAV)**:
   Sử dụng hình thức luận LAV trong lý thuyết tích hợp cơ sở dữ liệu. Hệ thống định nghĩa một **Mediated Schema $G$** đóng vai trò lược đồ trung gian chuẩn hóa toàn cục. Mỗi nguồn dữ liệu thô $S_i$ được mô hình hóa thành một khung nhìn (Local View $V_i$) thông qua các quy tắc ánh xạ Logic/Datalog.

2. **Cơ sở dữ liệu Quan hệ Hiệu năng cao DuckDB**:
   Sau khi suy diễn ánh xạ LAV, dữ liệu được duỗi (Unfolding) và vật chất hóa (Materialization) trực tiếp vào **DuckDB** (hoặc SQLite fallback). DuckDB cung cấp khả năng xử lý truy vấn dạng cột (Columnar Engine), cho phép nạp và truy xuất dữ liệu cực nhanh với chi phí bộ nhớ tối ưu.

3. **Động cơ Đánh giá Độ tương đồng Đa tầng (Multi-Level Similarity Engine)**:
   Thay vì chỉ so sánh tiêu đề hoặc mô tả đơn thuần, hệ thống phân rã khóa học thành 7 thuộc tính thành phần (Title, Description, Topics/Syllabus, Outcomes, Prerequisites, Provider, Level). Mỗi thành phần áp dụng thuật toán NLP chuyên biệt (Levenshtein Edit Distance, Token Jaccard, TF-IDF Vector Space Model & Cosine Similarity dùng Corpus-wide IDF, Monge-Elkan Module Matching, Soft TF-IDF) và được tổng hợp có trọng số thành một điểm trùng lặp duy nhất $FinalScore \in [0, 1]$.

---

### 1.3. Sơ đồ kiến trúc tổng thể 4 tầng

Dưới đây là sơ đồ luồng dữ liệu và kiến trúc 4 tầng của hệ thống:

```
┌───────────────────────────────────────────────────────────────────────────────────┐
│ TẦNG 1: RAW DATA SOURCES LAYER (MongoDB Collections)                             │
│         [mit_ocw]     [coursera]     [edx]     [stanford]     [udemy]             │
└───────────────────────────────────────────────────────────────────────────────────┘
                                         │
                                         ▼ (Fetch Raw JSON Documents)
┌───────────────────────────────────────────────────────────────────────────────────┐
│ TẦNG 2: LAV INTEGRATION LAYER (DuckDB Materialization Engine)                     │
│         - Mediated Schema: Course(id, title, desc, topics, outcomes, prereqs, ...) │
│         - Datalog Mapping Rules & Schema Transformation                           │
│         - DuckDB Storage Engine (data/course_catalog.duckdb / SQLite Fallback)    │
└───────────────────────────────────────────────────────────────────────────────────┘
                                         │
                                         ▼ (Fetch Mediated Course Records)
┌───────────────────────────────────────────────────────────────────────────────────┐
│ TẦNG 3: TEXT PREPROCESSING & CORPUS IDF LAYER                                     │
│         - HTML Unescape, Tag Strip, Lowercasing, Regex Special Clean              │
│         - Stopwords Removal (Bilingual: English + Vietnamese)                     │
│         - Corpus-wide IDF Weight Calculation: IDF(t) = log((1+N)/(1+DF(t))) + 1   │
└───────────────────────────────────────────────────────────────────────────────────┘
                                         │
                                         ▼ (Preprocessed Corpus & IDF Dictionary)
┌───────────────────────────────────────────────────────────────────────────────────┐
│ TẦNG 4: MULTI-LEVEL SIMILARITY ENGINE                                             │
│   ├── Title Similarity      (Levenshtein Distance + Token Jaccard)                │
│   ├── Description Similarity (TF-IDF Vector Space & Cosine Similarity)             │
│   ├── Topics / Syllabus     (Monge-Elkan Module Best-Match Average / Overlap)     │
│   ├── Outcomes Similarity   (Soft TF-IDF / Skill Jaccard Index)                   │
│   ├── Prereqs Similarity    (Exact Token Match & Overlap Ratio)                   │
│   └── Metadata Similarity   (Provider Similarity + Level Categorization)          │
│                                        │                                          │
│                                        ▼                                          │
│   Score Aggregation: FinalScore = w1*Sim_T + w2*Sim_D + w3*Sim_Top + ...          │
└───────────────────────────────────────────────────────────────────────────────────┘
                                         │
                                         ▼
┌───────────────────────────────────────────────────────────────────────────────────┐
│ ĐẦU RA DỰ ÁN (OUTPUT ARTIFACTS)                                                   │
│   1. File Báo cáo JSON: data/raw/similarity_report.json                           │
│   2. Collection MongoDB: db.course_similarity                                     │
└───────────────────────────────────────────────────────────────────────────────────┘
```

#### Sơ đồ Mermaid Chi tiết Luồng Thực thi:

```mermaid
graph TD
    subgraph T1["Tầng 1: Nguồn Dữ liệu Thô (MongoDB)"]
        MongoDB[("MongoDB Database: course_crawler")]
        C1["Collection: mit_ocw"] --> MongoDB
        C2["Collection: coursera"] --> MongoDB
        C3["Collection: edx"] --> MongoDB
        C4["Collection: stanford"] --> MongoDB
        C5["Collection: udemy"] --> MongoDB
    end

    subgraph T2["Tầng 2: LAV Integration Layer"]
        LAV["LAVDataIntegrator (lav_duckdb_integration.py)"]
        MongoDB -->|Extract Raw Docs| LAV
        LAV Rules["Rules Datalog LAV Rules"] --> LAV
        DuckDB[("DuckDB Storage: course_catalog.duckdb")]
        LAV -->|Materialize Table mediated_courses| DuckDB
    end

    subgraph T3["Tầng 3: Text Preprocessing & Corpus IDF"]
        Pipeline["CourseSimilarityPipeline (run_pipeline.py)"]
        DuckDB -->|Fetch Mediated Courses| Pipeline
        NLP["TextPreprocessor (text_preprocessor.py)"]
        Pipeline -->|Clean & Tokenize| NLP
        IDF["Corpus IDF Builder"]
        NLP -->|Tokens| IDF
    end

    subgraph T4["Tầng 4: Multi-Level Similarity Engine"]
        Engine["MultiLevelSimilarityEngine (multilevel_similarity.py)"]
        IDF -->|Corpus IDFs| Engine
        
        SimT["Title Sim (Levenshtein + Jaccard)"] --> Agg["Aggregate Final Score"]
        SimD["Desc Sim (TF-IDF Cosine)"] --> Agg
        SimTop["Topic / Syllabus (Monge-Elkan)"] --> Agg
        SimOut["Outcomes Sim (Jaccard)"] --> Agg
        SimPre["Prereqs Sim (Exact/Overlap)"] --> Agg
        SimMeta["Provider & Level Sim"] --> Agg
        
        Engine --> Agg
    end

    subgraph Out["Đầu ra Hệ thống"]
        JSON["data/raw/similarity_report.json"]
        SimColl[("MongoDB Collection: course_similarity")]
        Agg -->|Score >= Threshold| JSON
        Agg -->|Insert Top Pairs| SimColl
    end
```

---

## CHƯƠNG 2: DIỄN GIẢI CHI TIẾT KIẾN TRÚC HỆ THỐNG

### 2.1. Tầng 1: Nguồn Dữ liệu Thô (Raw Data Sources Layer)

Tầng 1 đóng vai trò lưu trữ toàn bộ dữ liệu cào (crawled data) từ các nguồn học liệu mở và thương mại quốc tế. Dữ liệu được lưu giữ dưới dạng các JSON Document nguyên bản trong các collection riêng biệt thuộc CSDL MongoDB `course_crawler` (cấu hình trong [config.py](file:///home/hunglt26/dev/course_crawler/config.py) và điều phối bởi [database.py](file:///home/hunglt26/dev/course_crawler/database.py)):

- `mit_ocw`: Chứa thông tin bài giảng từ MIT OpenCourseWare (thiếu thông tin thương mại như rating/financial aid, nhưng phong phú về syllabus và prerequisite).
- `coursera`: Chứa cấu trúc khóa học chi tiết dạng cây, bao gồm mảng `syllabusSections` chứa tên bài và mô tả chi tiết từng tuần học.
- `edx`: Chứa mảng các `topics` môn học và chuẩn đầu ra dạng kỹ năng.
- `stanford`: Chứa các môn học cấp đại học từ Stanford Online.
- `udemy`: Chứa thông tin đa dạng về đánh giá người dùng (`rating_score`), học viên ghi danh (`enrollment`), và chính sách học phí/trợ phí.

### 2.2. Tầng 2: Tích hợp Dữ liệu LAV & Materialization (LAV Integration Layer)

Tầng 2 xử lý bài toán không đồng nhất dữ liệu thông qua phương pháp **Local-As-View (LAV)** triển khai tại tập tin [lav_duckdb_integration.py](file:///home/hunglt26/dev/course_crawler/lav_duckdb_integration.py).

#### Nguyên lý Local-As-View (LAV):
Khác với phương pháp Global-As-View (GAV - nơi Mediated Schema được định nghĩa như một khung nhìn trên các nguồn), kiến trúc **LAV** định nghĩaMediated Schema $G$ trước như một thực thể chuẩn hóa cố định. Sau đó, mỗi nguồn dữ liệu thô $S_i$ được biểu diễn như một khung nhìn (Local View $V_i$) biểu diễn theo $G$:

$$V_i(\bar{X}) \longrightarrow G(\bar{X}, \bar{Y})$$

Trong đó $\bar{X}$ là các thuộc tính quan sát được từ nguồn $S_i$, và $\bar{Y}$ đại diện cho các thuộc tính bị khuyết hoặc cần bổ sung giá trị mặc định (`null`, `false`).

#### Quá trình Data Unfolding & Materialization:
Lớp `LAVDataIntegrator` thực hiện:
1. Đọc các tài liệu JSON thô từ 5 MongoDB collection.
2. Trích xuất, chuẩn hóa các trường thông tin không đồng nhất về cấu trúc chung của bảng `mediated_courses`.
3. Lưu trữ trực tiếp dữ liệu chuẩn hóa vào cơ sở dữ liệu quan hệ **DuckDB** (`data/course_catalog.duckdb`). DuckDB cho phép thực thi các câu lệnh SQL hiệu năng cao. Nếu môi trường chưa cài gói `duckdb`, lớp tích hợp tự động kích hoạt cơ chế fallback lưu sang **SQLite** (`data/course_catalog.sqlite`).

### 2.3. Tầng 3: Tiền xử lý NLP & Trọng số IDF Kho văn bản (Text Preprocessing & Corpus IDF Layer)

Tầng 3 được thực thi bởi module [text_preprocessor.py](file:///home/hunglt26/dev/course_crawler/text_preprocessor.py) và lớp `CourseSimilarityPipeline` trong [run_pipeline.py](file:///home/hunglt26/dev/course_crawler/run_pipeline.py).

#### 1. Chuỗi Tiền Xử Lý Văn Bản (NLP Pipeline):
Mọi văn bản đầu vào (Title, Description, Topics, Outcomes, Prerequisites) đều trải qua 6 bước làm sạch:
- **HTML Unescape**: Giải mã các thực thể HTML (ví dụ: `&amp;` $\rightarrow$ `&`, `&lt;` $\rightarrow$ `<`).
- **HTML Tag Removal**: Loại bỏ toàn bộ các thẻ HTML bằng Regular Expression `r"<[^>]+>"`.
- **URL Filtering**: Loại bỏ liên kết web bằng `r"https?://\S+|www\.\S+"`.
- **Lowercase Normalization**: Chuyển toàn bộ văn bản về chữ thường.
- **Regex Cleaning**: Loại bỏ các ký tự đặc biệt, chỉ giữ lại ký tự chữ, số và khoảng trắng unicode (`r"[^\w\s]"`).
- **Stopwords Filtering**: Tách từ (Tokenization) và lọc bỏ các từ dừng thuộc danh sách **Song ngữ Anh - Việt** (`ENGLISH_STOPWORDS` + `VIETNAMESE_STOPWORDS`), đồng thời loại bỏ các token rác có độ dài $\le 1$.

#### 2. Tính toán Trọng số IDF Toàn Kho Dữ liệu (Corpus-Wide IDF Calculation):
Nhằm đánh giá đúng mức độ quan trọng của các thuật ngữ chuyên ngành (ví dụ: "neural", "calculus", "thermodynamics") so với các từ phổ biến ("introduction", "basic", "fundamental"), hệ thống duyệt qua toàn bộ kho dữ liệu $N$ khóa học đã được chuyển đổi LAV để tính toán bảng trọng số **Inverse Document Frequency (IDF)** cho toàn bộ từ vựng $V$:

$$IDF(t) = \ln \left( \frac{1.0 + N}{1.0 + DF(t)} \right) + 1.0$$

Trong đó:
- $N$: Tổng số khóa học thu thập trong Mediated Schema.
- $DF(t)$: Số lượng khóa học chứa từ $t$ trong tổng hợp nội dung Title, Description, Topics và Outcomes.

### 2.4. Tầng 4: Động cơ Đánh giá Độ tương đồng Đa tầng (Multi-Level Similarity Engine Layer)

Được đóng gói hoàn chỉnh trong module [multilevel_similarity.py](file:///home/hunglt26/dev/course_crawler/multilevel_similarity.py). Tầng 4 nhận dữ liệu 2 khóa học $C_1, C_2$ và bảng `corpus_idfs` để tính toán chi tiết 7 chỉ số tương đồng thành phần, sau đó thực hiện tổng hợp điểm có trọng số.

---

## CHƯƠNG 3: ĐÁNH GIÁ MỨC ĐỘ TRÙNG LẶP VÀ ĐỀ XUẤT PHƯƠNG PHÁP TÍNH SIMILARITY

### 3.1. Đề xuất 7 Phương pháp Tính toán Độ tương đồng cho từng Thuộc tính

#### 3.1.1. Title Similarity ($Sim_{Title}$)
Tên môn học thường ngắn nhưng mang thông tin định danh cốt lõi. Hệ thống kết hợp giữa **Khoảng cách Chỉnh sửa Levenshtein (Normalized Levenshtein Edit Distance)** và **Chỉ số Jaccard trên tập Token (Token Set Jaccard)** để xử lý trường hợp đảo thứ tự từ (word reordering):

1. **Khoảng cách Levenshtein**:
   Gọi $d_{Lev}(t_1, t_2)$ là số phép chèn, xóa, thay thế ký tự tối thiểu để chuyển chuỗi tên đã làm sạch $t_1$ thành $t_2$. Độ tương đồng Levenshtein được chuẩn hóa:
   $$Sim_{Lev}(t_1, t_2) = \max \left(0.0, 1.0 - \frac{d_{Lev}(t_1, t_2)}{\max(|t_1|, |t_2|)} \right)$$

2. **Jaccard trên Tập Token**:
   Gọi $T_1, T_2$ lần lượt là tập các token của tiêu đề $t_1, t_2$:
   $$Sim_{Jaccard}(T_1, T_2) = \frac{|T_1 \cap T_2|}{\max(1, |T_1 \cup T_2|)}$$

3. **Kết hợp**:
   $$Sim_{Title}(t_1, t_2) = \max \left( Sim_{Lev}(t_1, t_2), Sim_{Jaccard}(T_1, T_2) \right)$$

#### 3.1.2. Description Similarity ($Sim_{Desc}$)
Mô tả môn học là đoạn văn bản dài chứa thông tin chi tiết về chủ đề bài giảng. Hệ thống áp dụng **Mô hình Không gian Vectơ TF-IDF (TF-IDF Vector Space Model)** kết hợp **Độ đo Cosine (Cosine Similarity)** sử dụng bảng trọng số Corpus IDF từ Tầng 3:

Với từ $w$ trong tập từ vựng chung $V = U_1 \cup U_2$ của hai văn bản mô tả $D_1, D_2$:
$$\text{TF}(w, D_i) = \frac{\text{Count}(w, D_i)}{|D_i|}$$
$$\text{Vector}_i[w] = \text{TF}(w, D_i) \times IDF(w)$$

Độ tương đồng Cosine giữa hai vectơ mô tả $\vec{V}_1, \vec{V}_2$:
$$Sim_{Desc}(D_1, D_2) = \frac{\vec{V}_1 \cdot \vec{V}_2}{\|\vec{V}_1\|_2 \times \|\vec{V}_2\|_2} = \frac{\sum_{w \in V} \text{Vector}_1[w] \times \text{Vector}_2[w]}{\sqrt{\sum_{w \in V} \text{Vector}_1[w]^2} \times \sqrt{\sum_{w \in V} \text{Vector}_2[w]^2}}$$

#### 3.1.3. Topics / Syllabus Sections Similarity ($Sim_{Topics}$)
Cấu trúc chương trình học có thể lưu dưới dạng danh sách từ khóa `topics` hoặc mảng JSON cấu trúc `sections_json` (chứa tên chương và mô tả chương).

1. **Trường hợp so sánh mảng `sections_json` (Thuật toán Monge-Elkan Best-Match Average)**:
   Với hai danh sách chương $S_1 = \{m_1, m_2, \dots, m_p\}$ và $S_2 = \{n_1, n_2, \dots, n_q\}$:
   Độ tương đồng giữa cặp chương $m_i$ và $n_j$ được tính:
   $$\text{Sim}_{Module}(m_i, n_j) = 0.4 \times Sim_{Title}(\text{name}_i, \text{name}_j) + 0.6 \times Sim_{Desc}(\text{desc}_i, \text{desc}_j)$$
   
   Áp dụng Monge-Elkan hai chiều:
   $$\text{Score}_{1 \rightarrow 2} = \frac{1}{|S_1|} \sum_{m_i \in S_1} \max_{n_j \in S_2} \text{Sim}_{Module}(m_i, n_j)$$
   $$\text{Score}_{2 \rightarrow 1} = \frac{1}{|S_2|} \sum_{n_j \in S_2} \max_{m_i \in S_1} \text{Sim}_{Module}(m_i, n_j)$$
   $$Sim_{Topics} = 0.5 \times \text{Score}_{1 \rightarrow 2} + 0.5 \times \text{Score}_{2 \rightarrow 1}$$

2. **Trường hợp so sánh chuỗi `topics` thô**:
   Kết hợp giữa **Jaccard Index** và **Overlap Ratio** (để xử lý trường hợp một khóa học liệt kê danh sách chủ đề con của khóa học kia):
   $$\text{Overlap}(TP_1, TP_2) = \frac{|TP_1 \cap TP_2|}{\min(|TP_1|, |TP_2|)}$$
   $$Sim_{Topics} = 0.5 \times Sim_{Jaccard}(TP_1, TP_2) + 0.5 \times \text{Overlap}(TP_1, TP_2)$$

#### 3.1.4. Outcomes Similarity ($Sim_{Outcomes}$)
Chuẩn đầu ra môn học thể hiện các kỹ năng thu được sau khóa học ($O_1, O_2$). Áp dụng chỉ số Jaccard trên tập token kỹ năng đã qua tiền xử lý:
$$Sim_{Outcomes}(O_1, O_2) = \frac{|O_1 \cap O_2|}{\max(1, |O_1 \cup O_2|)}$$

#### 3.1.5. Prerequisites Similarity ($Sim_{Pre}$)
So sánh điều kiện tiên quyết môn học ($P_1, P_2$).
- Nếu cả hai khóa học đều xác định không yêu cầu điều kiện tiên quyết (`"none"`): $Sim_{Pre} = 1.0$.
- Ngược lại, tính toán độ giao thoa token Jaccard:
  $$Sim_{Pre}(P_1, P_2) = \frac{|P_1 \cap P_2|}{\max(1, |P_1 \cup P_2|)}$$

#### 3.1.6. Provider & Level Metadata Similarities ($Sim_{Provider}$, $Sim_{Level}$)
1. **Provider Similarity ($Sim_{Provider}$)**:
   - Cùng nhà cung cấp (ví dụ cùng `MIT`): $1.0$.
   - Cùng nhóm đại học hàng đầu (ví dụ `MIT`, `Stanford`, `Harvard`, `IBM`, `Michigan`): $0.7$.
   - Khác nhà cung cấp: $0.2$.
   - Trường hợp khuyết thông tin: $0.5$.

2. **Level Similarity ($Sim_{Level}$)**:
   - Cùng cấp độ (`Beginner` == `Beginner`): $1.0$.
   - Thuộc cùng nhóm cấp độ nhập môn (`introductory`, `beginner`, `intro`, `all levels`): $0.8$.
   - Khác cấp độ: $0.3$.
   - Trường hợp khuyết thông tin: $0.5$.

---

### 3.2. Hàm Tổng hợp Điểm Tương đồng (Score Aggregation Function)

Điểm trùng lặp tổng hợp cuối cùng ($FinalScore$) giữa hai khóa học $C_1, C_2$ là hàm tuyến tính có trọng số của 7 chỉ số tương đồng thành phần:

$$FinalScore(C_1, C_2) = \sum_{k=1}^7 w_k \times Sim_k$$

Bảng ma trận trọng số tối ưu được thiết lập trong [multilevel_similarity.py](file:///home/hunglt26/dev/course_crawler/multilevel_similarity.py#L11-L19):

| Ký hiệu | Thuộc tính Thành phần | Trọng số ($w_k$) | Ràng buộc | Lý do Kỹ thuật |
| :--- | :--- | :---: | :---: | :--- |
| $w_{title}$ | Title Similarity | **0.15** | $0 \le w_k \le 1$ | Định danh khóa học ngắn gọn |
| $w_{desc}$ | Description Similarity | **0.25** | $\sum w_k = 1.0$ | Nội dung kiến thức cốt lõi chi tiết nhất |
| $w_{topics}$ | Topics / Syllabus Sections | **0.20** | $\sum w_k = 1.0$ | Cấu trúc phân chia chương mục học liệu |
| $w_{outcomes}$| Learning Outcomes | **0.20** | $\sum w_k = 1.0$ | Chuẩn đầu ra và kỹ năng đạt được |
| $w_{prereqs}$ | Prerequisites | **0.10** | $\sum w_k = 1.0$ | Kiến thức nền tảng yêu cầu trước |
| $w_{provider}$| Course Provider | **0.05** | $\sum w_k = 1.0$ | Yếu tố tổ chức phát hành môn học |
| $w_{level}$ | Course Level | **0.05** | $\sum w_k = 1.0$ | Mức độ tiếp cận đối tượng học viên |

---

### 3.3. Quy tắc Phân loại Mức độ Trùng lặp (Duplicate Classification & Threshold Rules)

Căn cứ vào giá trị $FinalScore$, hệ thống phân loại mức độ trùng lặp thành 3 ngưỡng phản ánh đúng bản chất bài toán tích hợp:

```
                          FinalScore Range
 0.0                      0.50             0.75                     1.0
 ├─────────────────────────┼────────────────┼────────────────────────┤
 │   KHÔNG TRÙNG LẶP       │  TRÙNG LẶP     │  TRÙNG LẶP TOÀN PHẦN   │
 │   (Distinct / Unique)   │  MỘT PHẦN      │  (High Duplicate /     │
 │                         │ (Partial Match)│   Identical Courses)   │
 └─────────────────────────┴────────────────┴────────────────────────┘
```

1. **Ngưỡng Trùng lặp Toàn phần (High Duplicate Match: $FinalScore \ge 0.75$)**:
   Hai khóa học được xác định là phiên bản phát hành lại hoặc môn học tương đương 1:1 trên các nền tảng khác nhau (ví dụ: *Algorithms Part I* trên Coursera và edX). Cần thực hiện gộp bản ghi (Record Linkage) trong Mediated Catalog.

2. **Ngưỡng Trùng lặp Một phần (Partial Match: $0.50 \le FinalScore < 0.75$)**:
   Hai khóa học có nội dung chủ đề giao thoa lớn nhưng khác biệt về phạm vi hoặc thời lượng (ví dụ: *Introduction to Python* vs *Python for Data Science*). Thích hợp cho bài toán gợi ý khóa học liên quan (Course Recommendation).

3. **Ngưỡng Khác biệt (Distinct / Low Match: $FinalScore < 0.50$)**:
   Các khóa học độc lập, không có sự dư thừa dữ liệu.

---

## CHƯƠNG 4: QUY TẮC ÁNH XẠ LAV DATALOG VÀ SCHEMA DỮ LIỆU CHUẨN HÓA

### 4.1. Định nghĩa Mediated Schema

Mediated Schema $G$ được khởi tạo trong DuckDB/SQLite với tên bảng `mediated_courses` bao gồm các trường thuộc tính chuẩn hóa ([lav_duckdb_integration.py](file:///home/hunglt26/dev/course_crawler/lav_duckdb_integration.py#L64-L82)):

```sql
CREATE TABLE mediated_courses (
    id VARCHAR PRIMARY KEY,
    title TEXT,
    desc TEXT,
    topics TEXT,
    outcomes TEXT,
    prereqs TEXT,
    syllabus TEXT,
    sections_json TEXT,
    provider VARCHAR,
    level VARCHAR,
    workload VARCHAR,
    rating_score REAL,
    enrollment INTEGER,
    certificate_type VARCHAR,
    financial_aid BOOLEAN,
    url TEXT,
    source VARCHAR
);
```

---

### 4.2. Danh sách Quy tắc Ánh xạ Datalog (Formal LAV Datalog Rules)

Hình thức luận Datalog thiết lập mối quan hệ giữa Mediated Schema $G$ và các khung nhìn nguồn (Source Views $V_i$):

```prolog
% Formal Local-As-View (LAV) Rules for Course Catalog Integration

% Mediated Schema G:
% Course(id, title, desc, topics, outcomes, prereqs, syllabus, sections_json, provider, level, workload, rating, enrollment, cert_type, aid, url, source)

% 1. Coursera Local View mapping rule:
Coursera_View(id, T, D, Top, Out, Pre, Syl, Sec, P, L, W, R, E, Cert, Aid, URL) :-
    Course(id, T, D, Top, Out, Pre, Syl, Sec, P, L, W, R, E, Cert, Aid, URL, 'coursera').

% 2. EdX Local View mapping rule:
EdX_View(id, T, D, Top, Out, Pre, Syl, Sec, P, L, W, R, E, Cert, Aid, URL) :-
    Course(id, T, D, Top, Out, Pre, Syl, Sec, P, L, W, R, E, Cert, Aid, URL, 'edx').

% 3. MIT OCW Local View mapping rule:
MIT_View(id, T, D, Top, Out, Pre, Syl, Sec, 'MIT OpenCourseWare', L, W, null, null, Cert, true, URL) :-
    Course(id, T, D, Top, Out, Pre, Syl, Sec, 'MIT OpenCourseWare', L, W, null, null, Cert, true, URL, 'mit').

% 4. Stanford Local View mapping rule:
Stanford_View(id, T, D, Top, Out, Pre, Syl, Sec, 'Stanford University', L, W, null, null, Cert, false, URL) :-
    Course(id, T, D, Top, Out, Pre, Syl, Sec, 'Stanford University', L, W, null, null, Cert, false, URL, 'stanford').

% 5. Udemy Local View mapping rule:
Udemy_View(id, T, D, Top, Out, Pre, Syl, Sec, 'Udemy', L, W, R, E, Cert, false, URL) :-
    Course(id, T, D, Top, Out, Pre, Syl, Sec, 'Udemy', L, W, R, E, Cert, false, URL, 'udemy').
```

---

## CHƯƠNG 5: QUY TRÌNH THỰC THI PIPELINE VÀ ĐẦU RA DỮ LIỆU

### 5.1. Luồng thực thi chi tiết (Execution Flow)

Pipeline chính được điều phối tại tập tin [run_pipeline.py](file:///home/hunglt26/dev/course_crawler/run_pipeline.py) qua lớp `CourseSimilarityPipeline`:

1. **Bước 1 (LAV Transformation & Materialization)**: Kích hoạt `LAVDataIntegrator.transform_and_materialize()`, chuyển toàn bộ JSON document từ MongoDB sang DuckDB table `mediated_courses`.
2. **Bước 2 (Corpus IDF Construction)**: Truy xuất danh sách khóa học từ DuckDB, chạy `build_corpus_idfs()` để tạo từ điển IDF toàn kho văn bản.
3. **Bước 3 (Pairwise Multi-Level Evaluation)**: Thực hiện tính toán ma trận tương đồng từng cặp khóa học $(C_i, C_j)$ với $i < j$.
4. **Bước 4 (Filtering & Ranking)**: Lọc các cặp có $FinalScore \ge score\_threshold$ (mặc định 0.15 hoặc 0.10) và sắp xếp giảm dần.
5. **Bước 5 (Export Results)**: Ghi báo cáo ra tập tin JSON và lưu vào CSDL MongoDB.

---

### 5.2. Định dạng Báo cáo JSON & CSDL MongoDB

#### 1. File Báo cáo JSON (`data/raw/similarity_report.json`):
```json
{
  "total_courses_integrated": 150,
  "total_similar_pairs_found": 12,
  "top_similarity_pairs": [
    {
      "course_id_1": "coursera_cs101",
      "course_title_1": "Introduction to Computer Science and Programming",
      "source_1": "coursera",
      "course_id_2": "mit_6001",
      "course_title_2": "Introduction to Computer Science and Programming in Python",
      "source_2": "mit",
      "sim_title": 0.8421,
      "sim_desc": 0.7650,
      "sim_topics": 0.8000,
      "sim_outcomes": 0.7500,
      "sim_prereqs": 1.0000,
      "sim_provider": 0.7000,
      "sim_level": 1.0000,
      "final_score": 0.8125
    }
  ]
}
```

#### 2. MongoDB Collection `course_similarity`:
Mỗi cặp có điểm tương đồng cao được lưu trữ dưới dạng document trong MongoDB collection `course_similarity` để phục vụ các dịch vụ API hoặc giao diện tìm kiếm người dùng.

---

## CHƯƠNG 6: ĐÁNH GIÁ HIỆU NĂNG, THỬ NGHIỆM VÀ KẾ HOẠCH MỞ RỘNG

### 6.1. Đánh giá Độ phức tạp Thuật toán

- **Độ phức tạp Không gian (Space Complexity)**:
  - DuckDB Columnar Storage: $O(N \times K)$ với $N$ là số lượng khóa học, $K$ là số thuộc tính. DuckDB nén nén dữ liệu dạng cột giúp tiết kiệm 60-80% dung lượng đĩa so với JSON thô.
  - Từ điển IDF: $O(|V|)$ với $|V|$ là kích thước từ vựng kho văn bản.

- **Độ phức tạp Thời gian (Time Complexity)**:
  - Quá trình tính toán cặp tương đồng (Pairwise Evaluation): Với $N$ khóa học, số cặp cần so sánh là $\frac{N(N-1)}{2} \in O(N^2)$.
  - Với mỗi cặp, chi phí tính toán TF-IDF Cosine và Monge-Elkan là $O(L_1 \times L_2)$ (với $L_1, L_2$ là số lượng từ/chương học).

---

### 6.2. Kế hoạch Phát triển Mở rộng (Roadmap)

1. **Tối ưu Kỹ thuật Blocking / Lọc thô (Locality-Sensitive Hashing / Inverted Index Blocking)**:
   Khi số lượng khóa học tăng lên $N > 100,000$, chi phí $O(N^2)$ trở nên đắt đỏ. Kế hoạch đề xuất tích hợp kỹ thuật **MinHash LSH** hoặc **Lọc nhóm theo từ khóa chủ đề (Category Blocking)** để giảm số lượng cặp cần so sánh từ $O(N^2)$ xuống $O(N \log N)$.

2. **Tích hợp Nhúng Vectơ Sâu (Dense Vector Embeddings & Transformer Models)**:
   Bổ sung mô hình ngôn ngữ tiền huấn luyện (Pre-trained Language Models như `all-MiniLM-L6-v2` hoặc `SciBERT`) để trích xuất vectơ ngữ nghĩa (Dense Embeddings) cho Description và Outcomes, giải quyết triệt me hiện tượng đồng nghĩa (Synonyms) mà TF-IDF truyền thống chưa bao phủ hết.

3. **Tích hợp Vector Database (Milvus / Qdrant)**:
   Lưu trữ các vectơ nhúng vào CSDL Vector chuyên dụng để thực thi truy vấn tìm kiếm hàng xóm gần nhất (ANN Search) với thời gian phản hồi dưới vài miligiây.

---
**Tài liệu tham khảo & Mã nguồn hệ thống**:
- Cấu hình hệ thống: [config.py](file:///home/hunglt26/dev/course_crawler/config.py)
- Kết nối MongoDB: [database.py](file:///home/hunglt26/dev/course_crawler/database.py)
- Ánh xạ LAV & DuckDB: [lav_duckdb_integration.py](file:///home/hunglt26/dev/course_crawler/lav_duckdb_integration.py)
- Tiền xử lý NLP: [text_preprocessor.py](file:///home/hunglt26/dev/course_crawler/text_preprocessor.py)
- Động cơ Đánh giá Độ tương đồng: [multilevel_similarity.py](file:///home/hunglt26/dev/course_crawler/multilevel_similarity.py)
- Điều phối Pipeline: [run_pipeline.py](file:///home/hunglt26/dev/course_crawler/run_pipeline.py)
