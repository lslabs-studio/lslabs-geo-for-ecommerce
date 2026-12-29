# What the checks measure

## Local regression test

```sh
python -m unittest discover -s tests -p test_verify.py -k test_four_versions -v
```

This runs an offline assertion on four versions of one fictional headphone listing. It checks whether the retrieval and passage rules distinguish specific edits. It does not run a model, reproduce the pilot or estimate how often a search product will quote a page.

## Historical pilot

The [study notes](REFERENCE.zh-TW.md) and [results in Traditional Chinese](../WORKFLOW.zh-TW.md) describe an earlier version. The raw study package, frozen implementation and model responses are outside this repository. Figures below are reported results, not a new run or a performance promise for this release.

Twelve manufacturer pages covered air purifiers, power banks and routers, four pages per category. One original plus six rewriting approaches with three generations each gave 228 texts. Repeated generations were averaged within a page. The following rows compare a strong prompt (B1), the method instructions with a revision pass (C), and the earlier full Skill (D).

| Outcome | Strong prompt | Method instructions | Full Skill |
|---|---:|---:|---:|
| Critical conditions retained for facts mentioned | 82.7% | 92.0% | 91.6% |
| Both questions answered correctly, one sentence | 44.6% | 64.0% | 64.0% |
| Both answered correctly, whole draft, first generation only | 71.1% | 77.8% | 79.4% |

**What held up.** When Claude Haiku 5.5 could read only one sentence, both C and D improved on B1. D gained 19.4 percentage points (95% interval +8.2 to +30.4). C and D rounded to the same mean. With the whole draft, the D–B1 interval spanned zero. This pilot did not establish a writing advantage for running the full tool over using the method alone.

**What limits the result.** The D–B1 retention gain of 9.0 points (+1.7 to +17.1) fell short of the prespecified 10-point practical threshold. Changing the denominator to all critical conditions changed the conclusion. Half of D drafts still had at least one defect. The planned primary Sonnet reader stopped at 862 of 1,533 calls. A separate batched agent run changed the response pattern and was kept separate. These few pages and synthetic reading tasks do not establish ranking, citation, traffic or sales effects.

Use the program when you need reviewable source links, repeatable checks and a record of what changed. A pass still needs editorial review.
