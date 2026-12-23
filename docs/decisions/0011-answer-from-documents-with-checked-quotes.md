# 0011: Answer from the documents, with quotes that code checks

**Status:** accepted, 2026-12-23

## Context
The project has about 15,000 words of documentation. The delivery plan asks for a documentation search with sources. A made-up answer about how figures are defined would damage trust in the figures themselves.

## Decision
- **Quotes, not just links.** The AI must copy the text it relies on, before it writes the answer. Code rejects a quote that is not in the section, and any number that is not in a quoted section.
- **Word matching instead of a vector database.** There are about 130 short sections. In the tests, the search always found a document that holds the answer, so an index service would add cost and upkeep without a proven gain.
- **"Not covered" is a normal answer**, with the closest sections listed.
- **Documents that could mislead are left out.** The small demo has made-up stores, and quoting it correctly gave a wrong answer about the real shop.

## Consequences and limits
- The check proves that a quote exists, not that the conclusion follows from it.
- Questions that use other words than the documents can miss. If that becomes common, compare a search by meaning on the same questions.
- A renamed heading can bring an excluded section back; a test fails if that happens.
