# Contributing

The goal is a lightweight and deterministic schedule-export comparison tool.

1. Open an issue describing the behavior, inputs and expected output. Include only generated/synthetic test tables.
2. Use a branch, make a focused change, and add a regression test when you fix a bug.
3. Run `python3 -m unittest discover -s tests -v`.
4. Explain any report-schema or CLI behavior change in your pull request.

Please report concerns about handling confidential data without posting that data. Project exports and customer information should remain in their owner's authorized environment.

Potential next steps: configurable column mapping for translated headers, explicit decimal-comma support, and a streaming mode for large datasets. These are ideas, not implemented features.
