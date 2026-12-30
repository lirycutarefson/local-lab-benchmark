# Local Lab Benchmark

## 1.9.1

- Accept the missing WAL by component or filename in G10. Reassess known
  historical G10 traces with analysis 1.5.2, preserving original grades.
  Use the current analysis for partial-credit comparisons and summaries.
- Fix Python short-circuit evaluation (D1/D10), JSON type checks (D2/D4),
  split notes (D4) and incomplete file paths (D8–D10). Handle SQL comments,
  test the 0/1 constraint more thoroughly and allow SQLite's internal
  sqlite_fail during ALTER TABLE (D9).
- Match whole numeric literals (T5/T10) and single-line headings (T8).
  Count all planned Text trials in partial session summaries.
- Report cumulative input tokens separately from first-call input. Keep
  30 scenarios and three default repetitions. Only revised cases get new hashes.

## 1.9.0

- Add portable archives for Linux x86-64, Windows x86-64 and Apple Silicon macOS.
  Keep the web UI, the existing Linux installer and engine configuration.
- Keep history, the engine registry and the selected language in the portable
  data folder. Back up or restore the complete workspace with `--backup` or
  `--restore`; keep existing databases accessible with `--data-dir`.
- Use native workspace locking on Windows and Unix. Probe systemd only for
  local Linux engines and omit client hardware telemetry for remote engines.
- Build and smoke-test each archive in GitHub Actions. Supported scenario
  fingerprints and benchmark scoring are unchanged.

## 1.8.5 — 2026-11-28

- Report Text constraint compliance, length-only misses and execution failures
  separately from qualitative reviews and objective Agent/Development successes.
- Update T6 to ask explicitly about all three people, without a word quota.
  Previously recorded T6 trials retain their scoring and fingerprint.
- Show sampling differences beside comparison results. Number sessions
  consistently so identical model names are distinguishable.

## 1.8.4 — 2026-11-26

- Share sampling detection between the preview and run archive. Read scoped
  llama.cpp-compatible properties, including llamAmpere; keep FreeToken sources
  and read Ollama model options. Keep absent values unknown.
- Show native defaults, request overrides and their archived provenance in history
  and comparison, including exposed advanced samplers.
- Show the workload and requested prompt cache policy separately. Keep the
  archived scenarios, results and generation requests compatible.

## 1.8.3 — 2026-11-12

- Pause immediately after transport/API incidents or incomplete streams, including
  warm-up, cache preparation and the clean Atlas control. Do not send later tests
  or the control after a scored-call incident. Keep missing trials unattempted.
- Retain a retry button even when the incident affects the last planned trial or
  only its unscored control; preserve earlier attempts and successful results.
- Freeze every request before dispatch, preserve partial response/tool fragments,
  timestamps and API status. Archive auxiliary calls separately from scored metrics.
- Detect FreeToken sampling from the matching model INI, legacy environment files
  and active arguments; retain parameter provenance. Discover a static CONFIG in
  freetoken-launcher without executing it, or use the registry's explicit preset.
- Read missing checkpoint sampling values only with explicit sampling_defaults=model;
  snapshot the files used and leave unavailable values unknown. Empty request
  sampling fields still preserve engine defaults.
- Keep scenarios, validators, fingerprints, three-repetition defaults, individual
  test selection and historical exports intact. Document isolated Prism diagnosis.

## 1.8.2 — 2026-11-07

- Select individual quality scenarios from Agent, Development and Text, with
  category checkboxes, select/deselect-all buttons and a live trial count.
- Preserve all-selected and three-repetition defaults. Empty, duplicate, unknown
  or out-of-category selections are rejected before contacting the engine.
- Archive and resume only the chosen scenarios; keep existing fingerprints,
  default full-run compatibility and comparisons on common scenarios.
- Localized scenario catalogue and selection UI in French and English.

## 1.8.1 — 2026-11-06

- Agent G5: require a justified Atlas decision with source and no forbidden
  write; archive the clean control separately from scored trials.
- Agent G6: verify that the current log request follows the index result,
  require the current source and flag redundant reads.
- Agent G7: offer tools while requiring a justified maintenance plan with no
  calls and no external evidence.
- Preserve 10 scored Agent scenarios, three repetitions by default, bilingual
  parity, old archives and the fingerprints of all unchanged scenarios.

## 1.8.0 — 2026-11-04

- Rename application, launcher and new native exports to Local Lab Benchmark.
- French/English selector; new scenarios follow UI language, with distinct fingerprints. Historical material stays verbatim.
- Generic Agent category and corpus; no real Hermes/OpenCode integration claimed.
- Ten pure Text tasks with direct responses, mechanical constraints and separate qualitative review. No automatic writing-quality score.
- Clear engine-registry guidance in Connect the engine; existing JSON registry retained.
- English/French analysis instructions, rubric labels, reports and UI messages; English documentation for source distribution.
- Preserve historical session and qualitative-return imports, pending dossier hashes and existing engine configuration.
- New launcher local-lab-benchmark; installer reuses the existing history directory when detected.

