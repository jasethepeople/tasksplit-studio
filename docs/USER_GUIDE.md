# User guide

## Create and analyze a project

Open TaskSplit Studio, choose **New project**, enter a name, and paste a brief or create an empty project. Source files remain local. Add Markdown/text/JSON/YAML, DOCX, PDF, or a ZIP snapshot from the source panel. ZIPs are inventoried without execution. The source inventory records inspected, skipped, and unreadable items.

Choose **Analyze locally** for deterministic parsing. It creates proposed requirements, component candidates, and draft specifications; it does not invent certainty. Every requirement points back to a source excerpt and line range where available. Open questions and review classifications are visible. Re-running analysis adds new candidates without replacing edited or approved records.

## Review requirements and components

Open a requirement to edit its description, type, confidence, status, or validation method. Editing requirements creates new drafts for linked specifications. Open a component to review inputs, outputs, interfaces, tests, security notes, limitations, source requirements, and current version. Component/spec edits create a new spec version. Approve a spec only after review; an approved version remains unchanged.

Dependency edges are proposed and do not block work until approved. A cycle is rejected. The graph shows prerequisites, dependents, and a recommended topological order. Approval and manual changes appear in project history.

## Generate and return a task

Select a component with an approved spec, choose a target profile, and generate its prompt. Task prompts contain that component's approved spec, not the original brief. Review and approve the task before downloading it. Paste returned work into **Import result**. Imported content is not executed. Accept a deliverable after review; only an accepted deliverable or a written manual verification record permits completion.

## AI providers

In **AI Providers**, configure an OpenAI-compatible endpoint and optional model. Local endpoints should use loopback URLs such as Ollama's OpenAI-compatible `/v1` API. A remote endpoint requires enabling remote processing in **Settings**. Before sending project text, open the analysis preview and inspect the exact payload and hash; only the explicit **Send to provider** action transmits it. Connection testing sends a fixed diagnostic message, not project content.

## Validation and audit

Record PASS, FAIL, NOT RUN, or INCONCLUSIVE results. A missing test is not a pass. The app does not execute test commands. Use **History** to filter project events, export JSONL, and verify the chain. A valid chain means the locally stored events agree with their hashes; it is not proof that a privileged operator could not rewrite the database.

## Exports and backups

Project ZIP exports include a manifest of file hashes. Original source files are excluded unless selected and separately approved. Approved task prompts, requirements, specs, dependency data, validations, and audit history can be packaged. Backups include the database and source files but omit provider keys. Restore replaces the active SQLite database after validating the archive; save a current backup first.

## Keyboard shortcuts

- `Ctrl/Cmd + K`: command palette and global search
- `?`: keyboard shortcut/help overlay
- `Esc`: close the active dialog/palette

## Data location

By default all data lives under the application's `data/` directory. Set `TASKSPLIT_DATA_DIR` to an absolute path before startup to store it elsewhere. Do not move/delete that directory while the app is running.
