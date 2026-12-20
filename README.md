# Project Skill Builder

[简体中文](README_ZH.md) · [Usage](docs/usage.md) · [Validation](docs/validation.md)

A Codex skill that clarifies a project's recurring task, researches public skills, compares their fit, and creates a self-contained skill for that project.

![Requirements, research, composition, validation and manual refresh](docs/images/workflow.svg)

The agent clarifies requirements, researches public skills, and composes the project bundle. Python scripts validate bundles, hash selected project files, and protect manual edits during refresh. Use it in software projects with Codex, Python 3.9+, and a browsing or repository tool for public research.

![project-skill-builder](docs/images/cartoon-infographic.png)

## Install

Download or clone this repository. From its root, install into an **existing project**:

```sh
python tools/install.py --project "path/to/your-project"
```

The installer creates `.agents/skills/project-skill-builder/` in that project and refuses to overwrite an existing installation. Alternatively, copy `skills/project-skill-builder/` there yourself. Reopen the project in Codex if it does not appear immediately.

## Use

Explicitly invoke the skill in Codex:

```text
$project-skill-builder
Build a project skill for our recurring CSV maintenance tasks.
Read the README and tests, clarify any missing policy, research relevant
public skills, compare their tradeoffs, and create a self-contained bundle.
```

It considers at most 10 initial candidates and deeply reads 3–5 when enough fit. It may select one, several, or none. Project constraints determine the decision. Copied or adapted resources need verified permission and attribution.

The result includes a coherent SKILL.md, project constraints, candidate decisions, source/version/license records, acceptance cases, hashes and a separate user-overrides file. Install that generated bundle into your project's `.agents/skills/<bundle-name>/` when ready to use it.

For refresh, explicitly ask to update the existing bundle. The agent generates a proposal separately, previews changes, and applies an authorized update. Conflicting manual edits stop replacement; user overrides and user-added files are preserved. [Commands and file contract →](docs/usage.md)

## Verify

```sh
python -m unittest discover -s tests -v
python skills/project-skill-builder/scripts/validate_bundle.py validate skills/project-skill-builder --skill-only
```

The examples and local candidates are synthetic. `examples/csv-tool` intentionally starts with incomplete input validation so behavior checks can expose failures. Its nominal tests pass, while `python evals/grade_csv.py examples/csv-tool` is expected to report failures. See the [executed validation report](docs/validation.md) for test results, public source checks and the small behavior comparison.

Static checks verify structure and recorded evidence, not the truth of a remote license or whether a task actually ran. The agent must record unavailable research and unexecuted behavior honestly. A small comparison cannot establish general performance gains.

## License

[MIT](LICENSE), © 2026 [cloudwallker](https://github.com/cloudwallker). External candidates retain their own licenses; this repository's license does not relicense them.

Reuse a file selection across snapshots. Save relative names as a UTF-8 JSON array in `files.json`.

```console
python skills/project-skill-builder/scripts/project_snapshot.py snapshot --root . --files-from files.json --output snapshot.json
```

Choose a separate output file. The snapshot command rejects a destination that points to a selected source file or the selection manifest. The compare command also reads UTF-8 snapshots with a byte order mark.

Use `compare --detect-renames` to pair removed and added paths when the SHA-256 digest occurs exactly once in each snapshot. Duplicates stay in the added and removed lists. Without the flag, the original three lists are preserved.

## Command-line usage

Use `project_snapshot.py compare --before old.json --after new.json --fail-on-change` in CI. The JSON diff is preserved. Exit codes are 0 for a match, 2 for drift and 1 for a file or schema error.

Snapshot selections now hash each relative path once, treating backslashes as slashes while preserving case. Add `--reject-duplicates` to `snapshot` to flag repeated paths in either input format. It exits with code 1 and leaves the existing output intact.

## Find duplicate content in a snapshot

Use `python skills/project-skill-builder/scripts/project_snapshot.py duplicates --input snapshot.json` to find identical files in a saved selection. It reports path groups and the number of extra copies from recorded hashes alone. No project files are read or removed.
