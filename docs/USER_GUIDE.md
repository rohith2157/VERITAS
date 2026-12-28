# User guide

This guide explains how students, faculty, and auditors use Veritas.

## Roles

| Role | Can do |
| :-- | :-- |
| Visitor | Use the Studio, see classrooms and assignments, and add a submission. |
| Student | All visitor tasks, and read their own submissions, results, and reviews. |
| Faculty | Create classrooms, assignments, and rubrics. Evaluate, review, export, and erase submissions. |
| Auditor | The same functions as faculty. |

Anyone can register as a student. Faculty and auditors need a registration code from the administrator.
A session ends after 12 hours.

### Demo accounts

A server can offer demo accounts for each role. All visitors share them.
Other visitors can read what you add with a demo account, so do not add real student work.

## Check documents in the Studio

The Studio does not need an account. It does not add your documents to a classroom.

1. Open **Studio** and choose a tool.
2. Paste the text, or choose a file.
3. Start the check.
4. Read the marked passages before you read the score.

| Limit | Value |
| :-- | :-- |
| File types | PDF, `.docx`, text, and source code |
| File size | 15 MB |
| Text length | 500,000 characters for each document |
| Source code | 200,000 characters for each file |
| Group comparison | 300 documents, and 6,000,000 characters in total |

Older `.doc` files do not work. Save them as `.docx` first.

## Run a class assignment

### 1. Prepare the assignment

1. Sign in as faculty and open **Classroom**.
2. Create a classroom.
3. Create an assignment with its maximum marks and due date.
4. Add rubric rules. Each rule links a similarity range to a deduction.

A rule includes its lower limit. When two rules fit a score, the rule with the higher lower limit applies.
A rule can also hold the grade at 0 and flag the submission. That grade is provisional until a person reviews it.

### 2. Collect the work

- **One submission:** choose **Add submission**, then paste the text or choose a file.
- **A whole class:** choose **Upload ZIP**. Put one file for each student in the ZIP file.

A ZIP file can hold 200 files and 50 MB, with 10 MB for each file.
Veritas takes the student names from the file names. The result lists each skipped file and the reason.

A student must sign in before they submit, or they cannot read the submission later.

### 3. Evaluate the cohort

Choose **Evaluate cohort**. Veritas compares each submission with all the others in the assignment.
The assignment needs at least two submissions with text.

| Result | Meaning |
| :-- | :-- |
| Similarity | The highest match with one other submission. |
| Closest match | The submission with the highest match. Students cannot see it. |
| Suggested grade | The maximum marks minus the rubric deduction. |
| Awaiting review | The rubric or weak evidence needs a decision by a person. |
| Not evaluated | The submission has no score. This is not the same as 0%. |

Short texts give weak evidence. Veritas then deducts no marks and asks for a review.
If the engine was down, a notice says that a simpler comparison made the scores. Evaluate again when the engine is back.

### 4. Review a finding

1. Open the submission.
2. Choose **Compare in studio** and read both texts.
3. Return to the submission and record a decision.

| Decision | Effect on the marks |
| :-- | :-- |
| Confirm the finding | The rubric result applies. A note is required in the application. |
| Dismiss the finding | The student gets the maximum marks. |
| Ask for more information | The rubric result stays, and the submission stays open. |

The review history keeps all decisions. A new evaluation respects the latest decision.

### 5. Export or erase

- **Export CSV** downloads the results of the assignment.
- **Erase record** removes the text, name, email, file name, and score. You cannot undo this. The erasure proof and the review history stay.

## Check a record in the Ledger

Sign in and open **Ledger** to check a stored submission against its seal.

| Status | Meaning |
| :-- | :-- |
| Matches its seal | The stored record matches its seal. |
| Does not match | Something in the record changed after the seal. Check the original file. |
| Erasure record intact | The content is gone, and the erasure proof is intact. |
| Older seal | An older version made the seal. Evaluate again to renew it. |
| Not sealed | The record has no seal. |

## How to read the scores

- A high similarity can have a good reason, such as a shared template or quotations.
- A low similarity does not prove original work. Veritas does not find most paraphrases.
- The AI-writing score is an estimate without measured accuracy. Do not use it as proof.
- Veritas does not compare work with the web or with publications.
- UGC levels are a reference scale. The regulation does not cover coursework.
