# Contribute a changed product claim

A small counterexample with a known answer is a valuable contribution. Start with the [batch example](examples/headphones.csv). Write a short source with one condition and a plausible rewrite that loses it. Include a correct paraphrase in the same language. Choose a conflict, a review request or an unflagged result and explain why. When adding a unit or qualifier, cover other meanings and reordered sentences. Keep the Python ledger fixtures independent from browser cases.

## Reproduce locally

Use Node.js 22+ and Python 3.10+ from the extracted project root. No dependency installation is needed for these commands.

```sh
node --test "tests/*.test.mjs"
python -B -X utf8 -m unittest discover -s tests
node review.mjs examples/corrected.csv
node scripts/standalone.mjs review-build.html
```

Use new output paths. Open the generated HTML offline. Check both languages, a narrow screen, an invalid input and the corrected case. A visual fix should include before and after evidence. Use only invented data or material you have permission to redistribute.

## Submit the smallest useful change

Open a case with the current version, exact steps, observed output, desired outcome and a nearby passing control. Keep client materials private. Add a test first, then change the relevant rule. Document any intentional limitation. A pull request should explain which false positives or missed cases it might introduce.

Code contributions use the [MIT license](LICENSE). [Privacy and responsible reporting](SECURITY.md) · [Back to the product](README.md).
