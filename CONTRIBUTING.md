# Contribute a changed product claim

Start with a short source, a plausible rewrite that loses a condition and a correct paraphrase in the same language. Explain what a reviewer needs to see. Add a failing test first and keep a nearby passing control. Use invented material or examples you have permission to redistribute.

## Python evidence workflow

From the project root, use Python 3.10+ in a virtual environment. The offline checks use the standard library.

```sh
python -m unittest discover -s tests
python skills/lslabs-geo-for-ecommerce/scripts/compare.py --example
```

For the same lint and packaging checks as CI, use a clean checkout.

```sh
python -m pip install "ruff==0.17.6" "build>=1.2,<2"
ruff check --ignore-noqa .
python -m build
python -m pip install --no-index --find-links=dist --pre lslabs-geo-for-ecommerce
```

From a different directory, run `gpk --version` and `gpk-compare --example`. For active development use `python -m pip install -e .` at the repository root and repeat those two commands outside the checkout. No Node installation, live product page, model or account is needed. Keep the [study notes](benchmark/README.md) separate from current test results.

## Optional catalog viewer and CSV checks

Use Node.js 22.13+ on the 22 line or Node.js 24+ for the development tools. Run from a clean source tree before generating build outputs.

```sh
npm ci --ignore-scripts --no-audit
npm test
node review.mjs examples/corrected.csv
node scripts/standalone.mjs review-build.html
```

`npm test` runs lint, dependency, duplication and code smell checks before the JavaScript tests. With a Git checkout and the default branch fetched, also run `node scripts/smell-gate.mjs --base origin/main`. The browser itself needs no packages. Open the generated HTML offline. Check both languages, a narrow screen, an invalid input and the corrected case.

Keep catalog rules in `tools/catalog` independent from the Python ledger fixtures. When adding a unit or qualifier, test other meanings and reordered sentences. Document any false positives or missed cases a change might introduce. For a visual fix, include before and after evidence.

Include the version, exact steps, observed output and desired outcome in the issue or pull request. Keep client materials private. Code contributions use the [MIT license](LICENSE). [Privacy and responsible reporting](SECURITY.md) · [Back to the product](README.md).
