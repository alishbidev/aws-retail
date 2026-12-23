# Project documents

**Audience:** anyone with a question about how this project works. The **Project documents** page answers from the README and the guides in `docs/`, shows the text it relied on, and says so when they don't cover a question.

For sales figures, use [Ask your sales data](ASK_YOUR_DATA.md) instead.

## Use it

Start the app as described in [Ask your sales data](ASK_YOUR_DATA.md#run-it) and open **Project documents**. Each source links to the section on GitHub. The page reads the files on your PC, so changes you have not uploaded yet show in answers but not behind the links.

## How an answer is made

1. **Search.** `docs_search.py` splits the documents at their headings and picks the 14 sections that best match the words of the question. Two sections on what the data cannot show are always added.
2. **Answer.** The AI gets those sections and must reply with quotes and a short answer, or say the question is not covered.
3. **Check.** Code confirms that every quote is in the section it names, and that every number in the answer is in a quoted section. If not, the AI gets one more try. After a second failure the page shows the closest sections and no answer.

The question and the selected sections go to the AI model in your Databricks workspace. No sales data does. Each request is logged to `data/ai_audit/requests.jsonl` (gitignored).

The [small demo with made-up stores](QUICKSTART.md) is left out on purpose; see the first miss below. So is the results section of this page, because it describes the test questions.

## Measured results (2026-12-23)

Three sets of questions, each written before the change it tested and run once. Sixteen cannot be answered from the documents, and there the right result is to say so. For one other question, either result counted as right.

| First run on new questions | Right | Can be answered | Cannot be answered |
| --- | ---: | ---: | ---: |
| `docs_test_run1` | 28 / 30 | 20 / 22 | 8 / 8 |
| `docs_test2_run1`, after fixing the misses above | 12 / 14 | 8 / 10 | 4 / 4 |
| `docs_test3_run1`, after fixing the next misses | 11 / 12 | 7 / 8 | 4 / 4 |
| **Together** | **51 / 56 (91%)** | **35 / 40** | **16 / 16** |

The five misses:

- **One confident wrong answer.** Asked whether the data says which store a sale came from, it said yes and named stores from the small demo. The quotes were real, so the check passed. The demo is now left out of the search.
- **Three needless "not covered".** All asked whether the data can show something, such as profit or a campaign's effect. The documents say it cannot, in other words. This still happens.
- **One answer withheld**, because its quote joined two parts with "...". Such quotes are now checked part by part.

Every answer was also read by hand, by the AI assistant that wrote this code. One that passed the scorer was worded backwards: why a return rate can be above 100%. **The scorer looks for expected facts and sources, not for good wording.**

The same 56 questions were asked again after the fixes. This shows that the fixes work, not how the page does on new questions:

| Repeat | Right | What was missed |
| --- | ---: | --- |
| `run2` | 51 / 56 | Three needless "not covered", one time the AI model was busy, and one correct answer withheld because it quoted a document's title. The check now accepts titles. |
| `run3` | **53 / 56** | The same three needless "not covered" |
| `run4`, third set only | 11 / 12 | One of those three. Made to test the [recording of runs](COMPARE_TEST_RUNS.md). |
| Last of each set (`test_run4`, `test2_run4`, `test3_run5`), after the usage and cost guide was added | 51 / 56 | The same three, plus two the AI got right before from exactly the same text: one more needless "not covered", and one answer without the expected explanation. Expect a few answers to vary between runs. |

Reading the last run by hand found one more wrong detail: an answer called 48% the weakest result of the Unusual days page, which it is not. It had followed a misleading line in the README, now reworded. **No check catches this kind of mistake**, because the claim contains no number.

```powershell
.venv\Scripts\python -m retail_ai.evaluate_docs --split test --out evals/results/my_run.json
```

Questions: [`evals/docs_cases.json`](../evals/docs_cases.json). The lists of accepted sources were completed once after the practice run, before the first test run.

## Limits

- **A real quote does not prove the answer.** The AI can quote correctly and still draw the wrong conclusion. Read the quote.
- **A real number can be attached to the wrong thing.** Asked how good the Unusual days page is at finding missing orders, it said days with two thirds missing are caught 100% of the time. The table says 94%; 100% belongs to the row for 90% missing. For figures, open the source.
- **"Not covered" can be wrong.** Look at the closest sections it lists.
- **56 questions is a small test**, and the same author wrote the questions, the documents and the code.
- The search matches words, not meaning. A question that uses very different words may miss the right section.
- It is only as right as the documents. Each question stands alone, without memory of the last one.
- It does not read the `learning/` folder or the code.
