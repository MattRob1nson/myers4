# Repository testing requirements

## Mandatory visual evidence

Every merge request / pull request that changes visible game behaviour (HUD, text, menus, player roles or presentation, maps, timing and animation, camera, movement, or other rendered gameplay) **must** add or update a deterministic in-engine visual test for that change and produce a new screenshot from the exact candidate commit. Tests must identify a fixed scenario, initial state, inputs, map, checkpoints, expected result, emulator and dependency versions, fixture version, and screenshot filenames. A screenshot must come from the actual guest framebuffer, not a mock, manually drawn image, reused image, or screenshot from a different commit. No arbitrary sleep alone counts as a gameplay assertion. Include the assertion result, relevant telemetry, and private workflow artifact link in the PR. Failed tests retain available screenshots and diagnostics, but do not count as a pass. Visual assertions and screenshot capture must be reproducible and fail explicitly when evidence is missing. Do not merge visual changes without this evidence.

The Xbox 360 game fixture remains private: never commit or publish its contents, raw archives, or source links. Run cached fixture and gameplay tests only on trusted branches in this private repository. Screenshot artifacts are private test evidence, never release assets. Real Xbox Live behaviour requires physical hardware testing; emulator tests must not claim it.

Until the first guest boot is verified, no visual change may be represented as having passed a gameplay test. The initial infrastructure PR establishes separately named preflight/boot checks and does not imply gameplay coverage.
