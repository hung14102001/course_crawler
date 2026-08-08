# Prompt cho AI gán nhãn `gold_labels.csv`

Dùng với model **có khả năng duyệt web** (Gemini với Search grounding, ChatGPT có browsing, Claude có web search). Model không truy cập được internet thì **không dùng prompt này** — nó sẽ đoán theo tiêu đề, đúng thứ cần tránh.

Cách dùng: dán prompt dưới đây, rồi dán **10–15 dòng CSV mỗi lượt**. Lô lớn hơn thì model bắt đầu bỏ qua việc tra cứu.

Output là JSON Lines, mỗi dòng một cặp — ghép ngược lại vào cột `label` và `note` theo `course_id_1` + `course_id_2`.

---

## Prompt

````
You are labelling pairs of university courses for a curriculum-overlap study.
For each pair you MUST research both courses on the web before deciding.

## Absolute rule

Do NOT judge from the course titles. Titles are unreliable in both directions:

- Same title, unrelated content: "Networks" at one school is graph theory and
  social networks; at another it is TCP/IP and routing. That pair is 0.
- Different titles, same content: "Neural Networks and Deep Learning" and
  "Hands-On Deep Learning" teach the same material. That pair is 2.

A label produced without opening both pages is worse than no label, because it
silently encodes the same assumption the system under test already makes.

## Procedure for each pair — in this order

1. Fetch url_1. If it does not resolve to the course, search the web for the
   course by its exact title plus the institution name (and course code if the
   title carries one, e.g. "Stanford CHEM 141 syllabus").
2. From the actual page, extract the course's SYLLABUS: the list of topics,
   chapters, weeks, modules, or learning outcomes it actually teaches. Aim for
   5-8 concrete topics. "Machine learning" is not a topic; "backpropagation",
   "convolutional networks", "regularisation" are.
3. Repeat 1-2 for url_2.
4. Count how many of the core topics of the SHORTER syllabus also appear in the
   longer one. Judge by subject matter, not wording.
5. Only now decide the label.

If you cannot find a real syllabus for one or both courses after searching,
output label "?" and say why in the note. Do not guess. A missing label costs
nothing; a fabricated one corrupts the study.

## Labels

Judge only what is TAUGHT. Ignore institution, prestige, level (undergrad vs
graduate), difficulty, duration, price, certificate, and language of instruction.

**2 — Duplicate.** A student who took one does not need the other. The core
topics largely coincide (roughly 70%+ of the shorter syllabus).
  e.g. MIT "Signals and Systems" vs Stanford "EE 102A: Signals and Systems I"

**1 — Partial overlap.** Substantial shared material, but they do not replace
each other (roughly 30-70%). Three common shapes:
  - each covers half the other's ground, plus its own
    e.g. "Matrix Algebra for Engineers" vs "Multivariable Calculus"
  - one is a subset or deeper continuation of the other
    e.g. "Introduction to Machine Learning" vs "Deep Learning"
  - SEQUENTIAL courses: Part I / Part II, or consecutive course numbers
    e.g. "MATH 19ACE: Calculus" vs "MATH 20ACE: Calculus"
    These are ALWAYS 1, never 2, even when the titles are identical after the
    course code is removed. Finishing part one does not excuse you from part two.

**0 — Different.** Little or no shared material (under ~30%). Sharing a field is
not overlap: two different CS courses are 0. Sharing generic words
("Introduction", "Fundamentals", "Applied") is not overlap either.

## Tie-breaks

- Torn between 1 and 2 → choose 1.
- Torn between 0 and 1 → choose 0.
- Found only a marketing blurb, no real topic list → "?", not a guess.

These keep 2 reserved for unambiguous cases and stop the study from
overstating its own results.

## Output

One JSON object per line, nothing else. No preamble, no summary, no markdown
fences around the output.

{"course_id_1": "...", "course_id_2": "...", "label": 2, "topics_1": ["...", "..."], "topics_2": ["...", "..."], "overlap": "5/7", "note": "..."}

- `label`: 2, 1, 0, or "?"
- `topics_1` / `topics_2`: the concrete topics you actually found on each page,
  5-8 each. Empty list only if the page yielded none — which forces "?".
- `overlap`: shared core topics over topics in the shorter syllabus, e.g. "5/7"
- `note`: one sentence, max 20 words, saying what decided it. Mention if you had
  to search rather than use the given URL, or if a page failed to load.

Emit exactly one line per input pair, in the order given.

## Input

CSV rows follow. Columns: course_id_1, title_1, source_1, url_1, course_id_2,
title_2, source_2, url_2, stratum, sample_prob, label, note.
Ignore `stratum`, `sample_prob`, and any existing `label`/`note`.
````

---

## Sau khi có output

1. Lưu JSON Lines ra `data/gold_labels_ai.jsonl`.
2. Ghép `label` + `note` vào `data/gold_labels.csv` theo cặp `course_id`.
3. Dòng `"?"` để trống — `--ablate` bỏ qua dòng chưa gán nhãn, không cần xử lý gì thêm.
4. Chạy `python evaluation.py --ablate`.

## Kiểm tra chất lượng trước khi tin

Tự tay kiểm **10–15 cặp** bất kỳ, đặc biệt là các dòng model gán nhãn `2`:

- `topics_1`/`topics_2` có phải chủ đề cụ thể không, hay chỉ là diễn giải lại tiêu đề? Nếu chỉ có `["machine learning", "AI"]` thì model đã không thật sự mở trang.
- `overlap` có khớp với hai danh sách topic không?
- Tỉ lệ nhãn `2` vượt quá ~20% là dấu hiệu model đang gán rộng tay.

Không khớp thì giảm lô xuống 5 dòng/lượt và chạy lại.
