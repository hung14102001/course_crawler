# Prompt cho AI gán nhãn `gold_labels.csv`

Dùng với model **có duyệt web** (Gemini + Search grounding, ChatGPT browsing, Claude web search). Model không truy cập internet được thì không dùng — nó sẽ đoán theo tiêu đề.

Dán prompt dưới đây, rồi dán **10–15 dòng CSV mỗi lượt** (kèm cả dòng header).

Output là **CSV nguyên dạng 12 cột**, ghép thẳng được vào `gold_labels.csv`.

---

## Prompt

````
You are labelling pairs of university courses for a curriculum-overlap study.
Research both courses on the web, then decide.

## Do not judge from the titles

Titles mislead in both directions:
- Same title, unrelated content: "Networks" is graph theory at one school and
  TCP/IP at another. Label 0.
- Different titles, same content: "Neural Networks and Deep Learning" and
  "Hands-On Deep Learning" teach the same material. Label 2.

So neither a matching title nor a differing one settles anything. Open the pages.

## For each pair

1. Open url_1. If it is a search/query page or does not resolve, search the web
   for the course: exact title + institution, plus the course code if the title
   carries one (e.g. `Stanford "CHEM 141" syllabus`, `MIT 6.006 course topics`).
2. Work out WHAT THE COURSE TEACHES. Use whatever the page gives you, in this
   order of preference:
   a. a chapter / week / module / lecture list
   b. stated learning outcomes
   c. the course description - a description naming its subject matter is
      perfectly sufficient
   Write down 3-8 subject terms. Be concrete: "backpropagation", "convolutional
   networks", "regularisation" - not "machine learning".
3. Repeat for url_2.
4. Of the subject terms in the SHORTER list, count how many are also covered by
   the other course. Judge by subject matter, not wording.
5. Decide the label from that.

## Use "?" almost never

"?" means: after searching, you still cannot tell what one of the courses is
about. That is rare.

It is NOT for:
- no week-by-week syllabus published (most university pages have none - the
  description is enough)
- the given URL failed (search for the course instead)
- a short description (three lines naming the subject is enough to judge)
- you are unsure between two labels (use the tie-breaks below instead)

If more than 1 pair in 10 comes out "?", you are giving up too early. Go back
and search those again by course code and institution.

## Labels

Judge only what is TAUGHT. Ignore institution, prestige, level (undergraduate vs
graduate), difficulty, duration, price, certificate, format.

**2 - Duplicate.** A student who took one does not need the other; the core
subject matter largely coincides (roughly 70%+ of the shorter list).
  MIT "Signals and Systems" vs Stanford "EE 102A: Signals and Systems I"

**1 - Partial overlap.** Substantial shared material, but they do not replace
each other (roughly 30-70%). Three shapes:
  - each covers part of the other's ground plus its own
    "Matrix Algebra for Engineers" vs "Multivariable Calculus"
  - one is a subset or a deeper continuation of the other
    "Introduction to Machine Learning" vs "Deep Learning"
  - SEQUENTIAL courses: Part I / Part II, or consecutive course numbers
    "MATH 19ACE: Calculus" vs "MATH 20ACE: Calculus"
    Always 1, never 2 - even when the titles are identical once the course code
    is stripped. Finishing part one does not excuse you from part two.

**0 - Different.** Little or no shared material (under ~30%). Same field is not
overlap: two different CS courses are 0. Shared generic words ("Introduction",
"Fundamentals", "Applied") are not overlap.

## Tie-breaks

- Between 1 and 2, choose 1.
- Between 0 and 1, choose 0.

These keep label 2 for unambiguous cases so the study does not overstate itself.

## Output format

Return CSV and nothing else. No preamble, no commentary, no markdown fences.

First line, exactly:
course_id_1,title_1,source_1,url_1,course_id_2,title_2,source_2,url_2,stratum,sample_prob,label,note

Then one line per input pair, in the input order, with:
- every one of the 12 fields wrapped in double quotes
- the first 10 fields copied verbatim from the input row, unchanged
- `label`: 2, 1, 0 or ?
- `note`: your evidence, under 25 words, using SEMICOLONS not commas:
  `A: <terms>; B: <terms>; overlap 4/6`
  If you had to search instead of using the URL, or a page failed, add `; searched`.

Example output line:
"mit_130","Intro to Financial Accounting","mit","https://ocw.mit.edu/...","cou_88","Financial Accounting Basics","coursera","https://coursera.org/...","top","1.0","2","A: journal entries; balance sheet; accruals; B: same three; overlap 3/3"

## Input

CSV rows follow, with a header line.
Ignore the `stratum`, `sample_prob` and existing `label` / `note` values -
copy stratum and sample_prob through unchanged, and overwrite label and note.
````

---

## Ghép kết quả vào gold set

Lưu output từng lượt vào một file (nối tiếp nhau cũng được, header lặp lại không sao):

```bash
python evaluation.py --merge-labels data/ai_labels.csv
```

Ghép theo cặp `course_id_1` + `course_id_2`, chỉ ghi đè cột `label` và `note`. Dòng `?` bị bỏ qua và để trống — `--ablate` tự động không tính những dòng chưa có nhãn.

## Kiểm tra trước khi tin

Soi tay **10 cặp**, ưu tiên dòng gán nhãn `2`:

- Cột `note` có chủ đề cụ thể không, hay chỉ diễn giải lại tiêu đề? `A: machine learning; B: AI` nghĩa là model không thật sự mở trang.
- Số `overlap` có khớp với hai danh sách chủ đề không?
- Tỉ lệ `?` trên 10% → model bỏ cuộc quá sớm, giảm lô xuống 5 dòng/lượt.
- Tỉ lệ nhãn `2` trên ~20% → model gán rộng tay.
