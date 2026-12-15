# Try the recording overlap example

Run the example on your computer to see how Crosstalk counts repeated Freesound IDs. The example uses invented data. The public site still hosts the published findings and Explorer.

## Run the preview

1. From the repository root, run `python tests/audit_browser.py`. This serves a temporary copy of the public site and the example on your computer.
2. Open [the example](http://127.0.0.1:4185/crosstalk/audit/) and select **Try the example**. [The direct link](http://127.0.0.1:4185/crosstalk/audit/#example) runs it immediately.
3. Expand **Duplicate** on row 2. Both rows 1 and 2 reference recording 1001. Both lists contain that ID. Each row counts once, so the five input rows give three matching rows and two distinct matched recordings.
4. Clear **Include 1003 in Reference 2**. Row 3 loses its match. Now two rows match one recording, and three rows would remain after excluding matches. Crosstalk leaves the input unchanged.
5. Download the input and reference CSVs using the links in the table headers and reference lists. The second reference download reflects the current selection.
6. Select **Start over** to restore the original lists. Press Ctrl+C in the terminal to stop the server.

A match shows that the lists share a source ID. It says nothing about which audio segments overlap or whether a model trained on them. This preview accepts only the built-in example.

## Verify the result

With the project's development dependencies and Chrome or Chromium installed, run `python -m pytest -q tests/test_audit_example.py`. Check that the browser cases ran. The tests use loopback HTTP and read `fixtures/tiny.rl` in read-only mode. They compare IDs and fold order with the fixture. The fifth example label is rain. The fixture uses crow. Labels do not affect the match.

The comparison runs in a dedicated browser worker. On startup it loads the bundled example and [csv-parse 6.1.0](https://registry.npmjs.org/csv-parse/-/csv-parse-6.1.0.tgz). The browser module is the package's `dist/esm/sync.js`, saved as [sync.mjs](../web/audit/vendor/csv-parse/sync.mjs) alongside the [MIT licence](../web/audit/vendor/csv-parse/LICENSE). The SHA-256 digest is `fe762c1b47dc024a5e4e42e28abf0d379d871be0c712a54a2e4668f3e635a83b`.

The preview keeps the example under `web/audit/`. The GitHub Pages workflow publishes only `site/`.
