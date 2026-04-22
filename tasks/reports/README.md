# Reports

This directory stores structured output from generator, evaluator, and quality-gate runs.

Expected file names:

- `S001-generator.json`
- `S001-evaluator.json`
- `loop-state.json`

The repository is still in the starter phase, so actual run reports are not committed yet. The directory and naming convention are reserved now for future automation.

The development harness now writes:

- `loop-state.json`
- `<story>-planner.json`
- `<story>-generator.json`
- `<story>-quality-gates.json`
- `<story>-evaluator.json`
- `<story>-human-review.json`
