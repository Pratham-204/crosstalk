# Compare Freesound IDs locally

Run `python tests/audit_browser.py --port 4189` from the repository root. Open [the local homepage](http://127.0.0.1:4189/crosstalk/) and choose **Check my CSV** or **Try the example**. The preview serves a copy of `site/` under the same path as GitHub Pages. Stop it with Ctrl+C and restart it after edits.

## Try the example

Choose **Try the example** or open the [direct link](http://127.0.0.1:4189/crosstalk/audit/#example). All sample IDs are invented. Rows 1 and 2 refer to one recording. Both lists contain it. Three rows match two distinct recordings. Clear **Include 1003 in Reference 2** and row 3 loses its match. Download the input and both references if you want CSVs to try. The second reference reflects your current selection.

## Check your own files

1. On the [audit page](http://127.0.0.1:4189/crosstalk/audit/), choose **Use my files**. The homepage shortcut opens the same form. Pick the CSV you want to check and a reference CSV containing recordings to compare it with. Add a second reference if needed. The checker refuses a byte-for-byte copy of your input as a reference.
2. Check the ID column for each file. The page suggests a unique `sound_id` header. You can also map input class and fold columns. They do not affect matches. Review the usable, missing and duplicate counts before choosing **Run check**.
3. Filter by result or reference. Open a row's result to see the reason and, for duplicates, the first row with that ID. Row numbers start at one after the header. A quoted newline stays inside its record. The table shows up to 50 rows per page.
4. Use **Change files or columns** to correct a choice. Run again to see the new result. **Start over** clears the private session. Nothing edits or removes rows from your files.

A match means the input and at least one reference share a recording ID. It says nothing about identical audio, training history, rule compliance or scores. A row that matches both references counts once. Repeated IDs count toward the row total and once toward distinct matches.

A blank, `Not found`, invalid or out-of-range ID leaves that input row unresolved. A reference with missing or invalid IDs makes the check partial. Known matches still count. Every other row stays unresolved. A reference with no usable IDs blocks the check. A complete result describes only the supplied files.

## Compare groups

Map a class or fold column before you run the check. On the results page, open the breakdown and select a group to see its rows. Blank labels have their own group. Each bar shows the share of matching rows. **Remaining** counts rows that would stay if you removed matches. A partial check leaves that count unknown for every group.

## Save results

Open **Download results**. Each download covers the entire comparison, even when the page shows a filtered list. None of these files changes the input.

- **Offline report (HTML)** opens without a connection. It includes coverage, reasons and any mapped groups.
- **Row review (CSV)** keeps the original row order. It lists the result, reason, matching reference keys and first occurrence of each duplicate. Use the row numbers to look up IDs in the original input. Partial checks produce `review.partial.csv`.
- **Summary (JSON)** includes the comparison policy, schema version, coverage, counts and group totals. A partial check sets `complete` to `false` and `remaining` to `null`.

Group names stay private by default. The report and summary number groups in order of first appearance. Select **Include private group names** only if the recipients may see those labels. **Include file fingerprints** adds SHA-256 digests of the supplied files to the JSON summary. A recipient with a copy can check if the files are identical.

## Formats and privacy

Use UTF-8 CSV with a header. The parser accepts a byte order mark, quoted commas, escaped quotes and embedded line breaks. A blank record counts as an unresolved row. Use positive decimal integers up to 9223372036854775807. Surrounding whitespace and leading zeros do not affect matches. The checker compares digits as strings to preserve large IDs.

The checker accepts up to 25 MiB per file, 50 MiB combined, 350,000 data records per file, 128 columns, 65,536 characters per field and 10,000 distinct nonblank values per mapped group column. These are validation limits. Capacity on a physical phone remains unverified.

The host supplies the page and worker code. Once the file controls are ready, a dedicated worker reads and matches the files in browser memory. The page receives column choices, counts, group labels, requested row explanations and the downloads you select. It keeps no audit data in browser storage. Cancel, reset and leaving the page release the private worker. Changing files or starting over clears the report options. Downloads already saved stay on your device.

## Verify

Run `python -m pytest -q tests/test_audit_example.py tests/test_audit_files.py tests/test_audit_reports.py` with the project's development dependencies and Chrome or Chromium. Check that the browser cases ran. The example tests read `fixtures/tiny.rl` in read-only mode. IDs and fold order agree with the fixture. The fifth sample label is rain, where the fixture uses crow.

Both paths use [csv-parse 6.1.0](https://registry.npmjs.org/csv-parse/-/csv-parse-6.1.0.tgz). The package's `dist/esm/sync.js` is saved as [sync.mjs](../site/audit/vendor/csv-parse/sync.mjs) with its [MIT licence](../site/audit/vendor/csv-parse/LICENSE). Its SHA-256 digest is `fe762c1b47dc024a5e4e42e28abf0d379d871be0c712a54a2e4668f3e635a83b`.
