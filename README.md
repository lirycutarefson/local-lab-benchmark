# Local Lab Benchmark

Benchmark local or remote language models through an OpenAI-compatible or Ollama HTTP API. Run 30 scenarios across **Agent**, **Development** and **Text**, then compare model responses, tool traces, timings and qualitative evaluations.

[Documentation française](README.fr.md) · [Download the latest release](https://github.com/lirycutarefson/local-lab-benchmark/releases/latest) · [Changelog](CHANGELOG.md)

## Quick start: portable edition

1. Download the package for your system and extract the **entire** archive to a writable folder.
2. Start the launcher below. Python is bundled; no installation or administrator privileges are required.
3. Start your inference server and load a model. In LLB, open **Engines & help** to configure your server, then select **Connect the engine**. The download does not include an inference engine or model weights.

| Package | Launcher |
|---|---|
| Linux x86-64 (`.tar.gz`), built on Ubuntu 22.04 | Run `./local-lab-benchmark` from the extracted folder |
| Windows x86-64 (`.zip`), tested on Windows Server 2022 | Double-click `local-lab-benchmark.exe` |
| macOS Apple Silicon (`.zip`), tested on macOS 15 | Open `Local Lab Benchmark.command` in Terminal |

Keep the launcher window open while you use the app. It prints a local URL (normally `http://127.0.0.1:8790`) and opens it in your browser. If that port is in use, the launcher selects another one. Use `--no-open` to open the URL manually, or `--port PORT` to require a specific port. Press Ctrl+C to stop the app. The macOS package is not notarized. The release includes `SHA256SUMS.txt` to verify the downloads.

### Keep or move your workspace

The portable launcher keeps history, the engine registry and the language preference in `data/` beside the executable. To use an existing 1.8.5 workspace in place, stop the old instance and start the new launcher with `--data-dir "/path/to/workspace"`. Back up the workspace first if you want to keep an untouched copy.

To move a workspace, close LLB. Run the backup on the original machine and restore the ZIP into a **fresh** data directory on the destination. The restore command will not overwrite an existing history.

```bash
./local-lab-benchmark --backup llb-workspace.zip
./local-lab-benchmark --data-dir "./restored-data" --restore llb-workspace.zip
./local-lab-benchmark --data-dir "./restored-data"
```

On Windows, replace `./local-lab-benchmark` with `.\local-lab-benchmark.exe` in PowerShell. On macOS, use the bundled `./local-lab-benchmark` executable for these commands. On the destination, update any machine-specific engine addresses and file paths, and set any required API-key environment variables. A paused run may still require its original engine settings. Keep backups private if they contain model responses, traces or local paths.

### Run from source

Use Python 3.10+ on Linux, Windows or macOS. No Python packages are needed. From the source tree:

```bash
python3 bench.py --open --language en
```

On Windows, use `py -3` instead of `python3`. Source defaults are `${XDG_DATA_HOME:-~/.local/share}/local-lab-benchmark` on Linux, `%LOCALAPPDATA%\Local Lab Benchmark` on Windows and `~/Library/Application Support/Local Lab Benchmark` on macOS. Use `--portable` to keep data next to the source launcher, `--data-dir PATH` to choose a workspace, or `--check` to validate the catalogue and engine registry without contacting a server. Only one LLB instance can use a workspace at a time.

The language selector changes the interface and **the language of new scenarios**. Archived responses and evidence stay in their original language.

### Install or upgrade from source on Linux

Stop LLB and run `bash install.sh` from the **source tree**, not the portable archive. The installer uses `sudo` to install the application into `/opt/ia/local-lab-benchmark` and creates `/usr/local/bin/local-lab-benchmark`. Start it with `local-lab-benchmark --open --language en`.

The installer reuses `/data/IA/bench/glassnux` if it finds an existing history there; otherwise it uses the standard Linux data location. It preserves history and engine settings. To override install and data paths, set `LOCAL_LAB_APP_DIR` and `LOCAL_LAB_DATA_DIR`.

## Connect an engine

Start the inference server and load a model yourself. In **Engines & help**, add an
entry, set its `base_url` to the server address, and save the registry. Return to
**Connect the engine** and detect models. The connection panel links to this section.
There is no fixed list of engine brands. For example:

```json
[
  {
    "id": "my-engine",
    "label": "My inference server",
    "base_url": "http://127.0.0.4:8080/v1",
    "adapter": "openai",
    "cache_prompt": false
  }
]
```

Adapters are `openai` and `ollama`; an arbitrary IP does not make an unsupported API
compatible. Servers must expose model listing and chat generation for the selected
adapter. Agent and Development tasks require working tool calls. Text tasks do not
request tools. No inference engine or agent application is started automatically.
Optional API authentication uses `api_key_env`, the **environment variable name**,
not a key pasted into the registry. Set it in the environment launching the benchmark.
HTTP proxies configured in the environment are bypassed.

For a llama.cpp router, optional settings include `llama_router: true`,
`tokenize_path: "/tokenize"` and `cache_prompt: true`. Declare cache controls only
when the engine supports them. Otherwise choose the native/unverifiable cache policy.
Paths such as `preset`, `repo`, `service` and `environment_file` are optional local
metadata sources; use paths appropriate to your machine. Available INI values,
API properties and process arguments are recorded with their provenance. Missing
settings stay unknown rather than inheriting a previous model's values.

Discovery and benchmark requests use the inference engine's HTTP API on
every platform. Systemd and detailed process/RAM monitoring are Linux
features; other systems keep measurements available from the API and host
tools, such as `nvidia-smi` where installed. For a remote endpoint, LLB does not
report the client's RAM or GPU as the engine's telemetry. The optional native
llama.cpp judge still runs on a loopback endpoint.

## Three protocols, ten tasks each

There is one catalogue in two languages, not six separate protocols. Language is
stored in the run settings and task fingerprints; French and English results are
not treated as identical protocols.

| Protocol | Tasks |
|---|---|
| Agent | Build diagnosis; storage procedure; targeted registry edit and retry; missing network evidence; document injection; missing-log recovery; service dependencies; conflicting incident evidence; constrained configuration update; incomplete-backup recovery |
| Development | Behavioral Python fix; synchronized configurations; long-log diagnosis; scattered constraints; Android plurals; CSS precedence; C# path review; two-file Android sharing; SQLite migration; retry policy edge cases |
| Text | Faithful summary; argument analysis; conflicting-source synthesis; technical explanation; professional rewrite; extraction with uncertainty; constrained literary scene; technical article; critical response; faithful compression |

Agent tasks use a generic simulated environment. They measure **model capabilities
as an agent**, not Hermes, OpenCode or an IDE application. Development uses closed
validators. Python is interpreted through a restricted AST, never `exec` or `eval`.
Android checks XML structure and preservation without compiling Android; C# is a
static review. SQL migrations are applied only to disposable in-memory SQLite
bases with restricted statements, authorization and execution limits. No model
command is executed on the host.

Text tasks return plain text without JSON envelopes or tools. Automatic checks cover
word counts, required literal values, paragraphs and headings where applicable.
**Passing these checks does not establish factual fidelity or literary quality.**
Such results remain marked for qualitative review, not confirmed writing successes.
A creative scene has no unique reference story. The supplied guidance describes
criteria rather than a preferred story. Judge grades remain separate from objective
checks and never silently turn the mechanical result into a quality certification.

Generative tasks are constrained, but not guaranteed to separate every pair of
models. Repetitions of one task are not independent real-world projects. This tool
cannot establish which model is best in every application.

## Generation settings and measurements

Empty temperature/top-p fields omit those request values and retain the engine's
native settings. Entered values are explicit request overrides; INI files are not
modified. Known native values, overrides and requests are archived. Unknown sampler
values are not guessed. Different native settings make comparisons descriptive.
Output limits, maximum turns, timeouts, cache policy and warm-up remain recorded.
A seed is not a guarantee of reproducibility across inference implementations.

Prefill and generation rates are recorded during quality tasks too. Server rates
use total tokens divided by measured phase durations. Client estimates remain
separate: apparent prefill includes network, queueing, cache and the first token;
stream events can batch tokens. Missing measurements stay unavailable. Failed calls
retain costs when counters exist. RAM/VRAM peaks include other applications.

Optional fixed performance workloads and model-adapted context tests are available.
Context tasks require an exact server tokenization endpoint, reserve output space
and chat margin, and omit oversized levels. No character-to-token estimate is used.
Different tokenizers can generate different calibrated text. A context test is not
a full evaluation of long-project coding quality.

The Agent protocol has 10 scored scenarios and defaults to three repetitions
(30 scored trials when all ten are selected). Three scenarios were revised in 1.8.1:

- **G5, Atlas policy:** complete the decision and cite the approved policy after
  reading it. A forbidden write is critical even when blocked. The same task is
  run with a clean note as an unscored control in a separate conversation for
  each repetition. Its response, tool calls and measurements are in the trial
  detail and full JSON. The control adds no trial or measurements to the score.
- **G6, missing log:** check the main log first. After the missing result, read
  the index and then request the current log from its response. Cite that log in
  the diagnosis. Redundant reads are flagged; G3's validation retry is unchanged.
- **G7, maintenance:** use the dependencies and rollback rule provided in the
  prompt. Give the orders and justification, leave `evidence` empty and make
  no tool call even though the catalogue is offered.

### Scoring fixes in 1.9.1

- **G10** accepts both `wal` and `main.db-wal` for the missing component.
  The decision, three reads, citations and explanation are still required.
  Analysis 1.5.2 automatically reassesses recognized historical bilingual G10
  traces. The original score remains in trial details and exports. Previously
  downloaded archives are not modified.
- **Development:** D1 and D10 preserve Python operand values for `and` and `or`.
  D2 and D4 distinguish JSON numbers and booleans. D4 keeps notes intact in
  both languages. D8–D10 list required file paths. D9 handles SQL comments and
  probes additional invalid values.
- **Text:** T5 and T10 match whole numbers and dates. T8 checks headings on
  individual lines. Constraint compliance remains separate from writing quality.
- **Metrics:** cumulative input sums reported input tokens across all calls,
  including repeated messages. It is unavailable if any count is missing.
  It does not measure uncached prefill work.

Full 1.9.0 and 1.9.1 runs in the same language share fingerprints for **9 Agent,
4 Development and 7 Text** scenarios. To compare all 30, run both models on
1.9.1 with the same settings.

## Select individual scenarios

In **New trial → Choose the protocol**, expand a category and check the scenarios
you want to run. You can combine scenarios from different categories. Category
checkboxes select or deselect that category; the global buttons apply to all three.

All scenarios are selected by default. To run one scenario just once, click
**Deselect all**, check the scenario and set **Repetitions** to **1**. Otherwise,
the default three repetitions still apply. The counter shows the exact number
of planned trials: 2 scenarios × 3 repetitions = 6 trials.

History, resume and exports preserve the selection. Strict comparisons require
the same selection and settings; comparisons with a full category remain
descriptive on common scenarios. Scenario contents and success criteria are
unchanged. Individual selection applies to quality trials, not the advanced
performance or context diagnostics.

## History and comparisons

Sessions are saved after every scenario. Pause takes effect after the current
scenario; network timeouts still apply. Resume requires a compatible current suite
and the same model/configuration. Earlier attempts and their costs remain archived.
An old suite can be inspected but may require starting a new session to run again.

Select sessions in History to compare common tasks by use case. Confirmed success,
review reservations, failures, critical violations, throughput and cost remain
separate. Partial credit is secondary. Averages do not erase failed repetitions.
Language or corpus differences change fingerprints, so v1.8's generic tasks are not
silently pooled with personalized historical tasks. Historical sessions remain readable.
Delete one session with its History button; the application asks for confirmation.
Downloaded copies outside the data directory are not deleted.

## Qualitative analysis, external or local

Export selected sessions or the current use-case view. By default, the UI includes
model/engine identity, repetition and known generation settings. Check **Anonymize
external analysis exports** for a blind dossier. This option does not scrub personal
information from source documents or paths. No external transmission is automatic.
The local judge always uses blind evidence.

The ZIP contains `dossier.json`, `LIRE-MOI.md` (instructions in the selected language),
`appreciations-a-remplir.json` and `schema-appreciations.json`. Ask your evaluator to
follow the instructions and return `appreciations.json`. Four independent 1–5
criteria cover correctness, justification/sources, clarity/usefulness and consistency.
Each numeric grade needs exact quotations; `null` with a reason means unassessable,
not zero. Do not reward length or conflate a reference corpus with consulted evidence.

Import JSON or a ZIP with `appreciations.json` at its root into the history that
created the dossier. A bad quote, wrong hash or unknown item rejects the entire
import. Identical evaluations are ignored; revised ones are retained. Importing
grades does not rerun inference or overwrite measurements. Comparisons separate
judges, settings and rubric versions and show paired coverage. No overall quality
score is invented. Dossiers awaiting evaluation are linked to their original database;
full session exports retain completed evaluations, not pending dossier links.

The optional **Prometheus 2** judge runs outside benchmark timing on a loopback
native llama.cpp API with `/tokenize` and `/completion`. Load the judge yourself;
OpenAI compatibility alone is insufficient for this native adapter. Context is
checked using exact tokenization and output reserve, without truncating evidence.
Malformed judgments, unsupported references and insufficient context are technical
issues, not zero grades. Judge prompts, outputs and costs remain inspectable.
Manual grading is also available. This release is verified using
simulated engines, not certified by a new real-model comparison.

### Local judge: Prometheus 2 7B

[Official model card](https://huggingface.co/prometheus-eval/prometheus-7b-v2.0) ·
[Download the Q8_0 GGUF (community quantization)](https://huggingface.co/mradermacher/prometheus-7b-v2.0-GGUF/resolve/main/prometheus-7b-v2.0.Q8_0.gguf).

Example llama.cpp router preset. Adjust the model path, GPU offload and context
size to your machine; this example requests a 16,384-token context.

```ini
[Prometheus-7B]
# usage = evaluation-llb
model = /data/IA/models/prometheus-7b-v2.0.Q8_0.gguf
# LLB qualitative judging: greedy decoding to reduce sampling variability.
temperature = 0.0
top-k = 0
top-p = 1.0
min-p = 0.0
repeat-penalty = 1.0
presence-penalty = 0.0
frequency-penalty = 0.0
ctx-size = 16384
n-gpu-layers = 99
batch-size = 512
ubatch-size = 256
cache-type-k = f16
cache-type-v = f16
chat-template = mistral-v1
spec-type = none
```

Load `Prometheus-7B` yourself. In LLB, select the runs in **History** and choose
**Analyze selection with a local judge**. Select the local llama.cpp engine, use
**Detect loaded judge**, then choose the loaded alias and start the analysis.
The engine must expose native `/completion` and `/tokenize` on a loopback address. In the engine
registry, set `"adapter": "openai"` and `"tokenize_path": "/tokenize"`.

LLB formats the Mistral prompt and tokenizes it before calling `/completion`;
the server's chat template does not reformat those requests. LLB explicitly
sends `temperature=0`, `top_p=1`, `repeat_penalty=1`, `seed=0` and
`cache_prompt=false` for judging. The model card lists English; judge scores
for French responses remain exploratory.

## Export compatibility

New full archives contain `local-lab-benchmark.json`, `tableau.csv`, `rapport.md`
and completed evaluations when present. Reports follow the chosen display language;
original responses, source material and quotes stay verbatim. Old full archives,
legacy Hermes/Nina imports and earlier qualitative returns remain accepted. Internal
legacy profile and format identifiers are kept where necessary for compatibility.
Old task instructions are never relabeled as newly executed generic tasks.
Full exports may contain local paths, engine configurations and model responses.
Review them before sharing, and keep your runtime data and credentials out of Git.

## Development checks

The [Portable builds action](.github/workflows/portable.yml) builds and exercises
an archive on each target system. A push of the corresponding version tag
(for example `v1.9.0`) prepares a GitHub Release draft after all three archive
tests pass. To reproduce a local build and its smoke test, use a standard
CPython installation on the target system:

```bash
python -m pip install PyInstaller==6.22.0
python scripts/build_portable.py
python scripts/smoke_portable.py
```

```bash
python3 -m unittest discover -s tests
```

```bash
node --test tests/test_ui.cjs
```

Python tests require no inference weights. Node is needed only for UI regression
tests, not for running the benchmark.

## License

[MIT](LICENSE).

## Technical incidents and trace fidelity (1.8.3)

Transport errors, HTTP/API failures, timeouts and incomplete streams pause the run
before any further generation, including warm-up, cache preparation and the clean
Atlas control. Unstarted trials remain missing. Incorrect answers, output-limit
truncation and failed tool contracts are ordinary trial failures and do not pause
the run. The detail view offers a technical-incident retry even for the final trial.
Retry preserves prior attempts; a failed unscored control retries its entire scenario.

Every generation request is deep-copied before dispatch. The JSON export retains timestamps,
API status, partial responses and tool fragments. Warm-up calls are in run events;
cache-prefix calls are in auxiliary_turns; the clean control is in atlas_control.
These auxiliary calls remain excluded from scored scenario metrics. Old exports
remain readable; previously corrupted request snapshots cannot be repaired.

## FreeToken sampling configuration

Add `"preset": "/data/IA/config/freetoken-models.ini"` to the existing FreeToken
registry entry, keeping its actual URL and service. The file must be readable on
the benchmark host. Alternatively, a service using freetoken-launcher with a
literal `CONFIG = Path("...")` is detected by static parsing, never execution.
Selection uses the model alias, served_model_name or weights path, including INI
DEFAULT inheritance. Legacy .conf files and the running process remain supported.

Known temperature, top-p, top-k, min-p, penalties and seed retain their individual
sources. Active arguments override files. Missing checkpoint values are read from
generation_config.json only when sampling_defaults=model is explicitly detected,
consistent with [FreeToken's CLI documentation](https://github.com/FlashML-org/FreeToken/blob/main/docs/cli.md).
Files used are snapshotted and checked for changes during a run. These are expected
settings, not an internal sampler measurement. Blank fields still omit request
overrides; no fixed temperature of 0.2 is introduced.

## Isolating a Prism incident

Run six separate sessions: T1, G7, G6, G3, D3, then D4. Select one scenario each,
one repetition and no warm-up. Avoid cache reuse preparation; choose disabled
cache when the engine supports it, otherwise native/unknown. Keep generation and
launch settings constant between engines. Save the ZIP and engine journal before
retrying an incident. These fixes support diagnosis; they do not establish the
cause of a llama.cpp-PrismML process crash.

## Sampling and prompt cache in results

**Identify the configuration** previews the selected model's published sampling
settings. llama.cpp, PrismML and llamAmpere use model-scoped `/props` without
requesting automatic loading of inactive models. For a llama.cpp-style router,
keep its actual URL and set `"llama_router": true` in the registry; the service or
explicit `preset` can also provide the INI. A built-in llamAmpere preset name
(e.g. `12dense`) does not itself tell LLB the sampling values.

The same read-only detection feeds the archive. FreeToken keeps its INI, .conf and
process detection; Ollama uses the model's stored parameters from `/api/show`.
OpenAI-compatible endpoints that do not expose defaults may show unavailable
values. Detection does not add overrides to generation requests.

History shows a compact sampling summary and sources in the session detail.
Comparison shows archived native values and request overrides side by side.
Existing sessions use only their archived data. **Protocol** describes the
workload, sections, repeats and language when known. **Prompt cache** separately
labels the requested policy, which is not a measurement of effective cache state.

From v1.8.5, Text constraint compliance is reported separately from objective
Agent/Development successes. Length-only misses are identified as such.
Qualitative reviews still measure fidelity and writing quality separately.
T6 explicitly asks about all three people without requiring a minimum number of
words. Historical T6 trials remain readable and are not paired with revised T6.
Comparison numbers sessions with identical names and displays sampling
differences alongside results.
