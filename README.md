# Talos's Hoard

The read-only `talos_link_health` tool checks the authenticated HTTP agent connection without arguments or starting collectors.

Your computer's memory and health in one local process: screen history, clipboard, activity, audio and meetings, service monitoring and disk space.

## What it is

Talos's Hoard records what happens on your PC and answers questions about it: what was on screen, what you copied, what you worked on, what was said in a meeting, which service went down and why, and what is eating your disk. It runs locally, keeps its data on your machine and exposes everything to an assistant through MCP.

It is organised as six independent modules. Every module is **off on first start**: opening the app or discovering its MCP tools starts no collector, watcher, model or scanner. An explicit switch enables a module; disabling it stops its workers before closing its database. Your choices persist. Clipboard can run while screen capture, activity and audio stay off.

The Functions page links directly to recent investigations and audio sessions from active modules.

## Modules and what they do

| Module | What it covers |
| --- | --- |
| Screen | Screenshots, OCR, visual and full-text search, similar frames, timeline, application activity, exclusions, private mode, import and folder watching, pinned frames, exports and retention |
| Clipboard | Text and image history, type detection, OCR, search, favourites, edit, delete and restore, copy, bundles |
| Activity | Foreground windows, idle and lock handling, recent files, Git commits, projects, classifications, privacy rules, summaries, exports and cross-module recall |
| Audio | Microphone and system recording, file import, streaming transcripts, search, notes, tags, exports, meeting minutes, chapters, shared speech-to-text with GPU/CPU fallback |
| Services | Health checks, incidents and probable causes, logs, GPU history, event bus, job incidents, site, DNS, certificate and domain checks, scheduled SEO/GEO audits, notifications, restart policies |
| Disk | Space scan and tree, hotspots, largest and stale files, extension statistics, cleanup, recycle-bin and permanent-deletion safeguards, scripts, ZIP splitting, model-backup management |

The native interfaces live under `/screen/`, `/clipboard/`, `/activity/`, `/audio/`, `/services/` and `/disk/`, sharing the Hoard theme and the Faustus copilot.
Open by URI: the manifest declares `x-family.open`, so the hub opens final minutes (`hoard://talos/digest/meeting-<session>`) on their session in `/audio/#/sesiones/<session>`, and a published work-session summary or procedure (`digest/session-<id>`, `procedure/procedure-<id>`) on the central memory page with that entry marked (`/static/knowledge.html?entry=<kind>:<id>`).

**Screen**
- Captures screenshots with OCR, searchable by text and by visual similarity, with the day as a strip of windows over the list of its sessions, per-application activity, exclusions, a private mode and retention rules; you can pause, delete a range, import screenshots or watch a folder.

**Clipboard**
- History of text and images with type detection and OCR, search, favourites and restore.
- The list keeps the copy on view beside it: its text or image, label, origin, and copying it again.
- **Gather** combines up to 20 clips into one text with source and date notices, a separator of your choice, copy or TXT download; selections can be saved by name.
- With two copies ticked, **Compare** shows a literal line diff. Looking at a copy never changes it.

**Activity**
- Foreground windows, recent files and Git commits become a timeline of projects with summaries and exports.
- **Projects -> Resume** reads a project's recorded windows, file openings and commits over a look-back interval, to pick up where you left off. An empty interval means no recorded evidence, not no work.
- **Screen to procedure** draft: windows, clips, screenshots and files of a range are segmented into steps with evidence, named inputs (secret-looking values masked), outputs and a list of unknowns. It is a draft for a person or agent to verify and never executes anything.

**Audio**
- **A recorded meeting**: its page plays the sound, at the speed you choose, beside the chapters, the minutes and the transcript; under the player each voice has a lane that shows when it speaks, and another shows the windows, copies and files of the meeting. **Correct** on a line changes its words or who says them, or takes it out, with undo; **Voices** above the transcript gives each voice its name in the whole session, tells them apart and undoes it. **Import a transcript** in Sessions takes an SRT, VTT or text file.
- **What was on the screen**: the captures, copies and files that the other modules kept during a recording are laid over it (`meeting_moments`, `GET /api/meetings/<session>/moments`), also with those modules off. The **On screen** block of the session shows the capture of the moment being heard, each window with its second, and what was copied or opened; each agreement shows the window that was in front when it was said, and the preview other apps see of the recording brings one capture per chapter.
- **The minutes are edited where they are read**: summary, decisions, open questions and attendees (**Edit minutes**), and each agreement with owner, for whom, date, done or not, the sentence it comes from, adding and removing with undo. What is still pending from earlier meetings is listed under the Record form to be ticked off.
- Live and final transcription of microphone and system audio, import and export, search, notes and tags.
- Two speech engines: faster-whisper (accurate, GPU when there is one) and Whistle, a ~17 MB CPU model for Spanish, English, German, French, Italian, Dutch and Polish that decodes a short clip in a fraction of a second. Settings pick one (`auto`, `whisper`, `whistle`) and how many seconds of audio go to Whistle first; `transcribe_file` takes `engine` per job and `transcribe_engines` lists what is available. Whistle is installed separately (`pip install cactus-compute`).
- Echo clean-up removes microphone lines that only repeat what the other track said; meetings of three minutes or more are split into chapters by the global model, shown in the session page, on the waveform, in the minutes and in exports.
- On a session page J, K and L (outside a field) go back ten seconds, play or pause and go forward ten seconds; with the waveform focused the arrows move five seconds.
- **Meeting to requirements**: every sentence is cut into clauses and labelled by Spanish and English linguistic rules as a firm commitment (owner, counterpart and due day only when the words say them), proposal, open question, decision or requirement, each with the exact cue and the source audio segment. "Could", "maybe" and every conditional are proposals, never commitments. Items can be tied to an engagement reference and exported as Markdown, JSON or as commitments for the people app.
- A transcription bench runs recordings with a known script through the configured engine and scores found words, correct side, leaked echo and invented lines.
- **Search** looks for words in every session or in one.
- **Meeting follow-up** brings together actions and questions from final minutes. Filter by project or status, resolve or reopen an item, and jump to its evidence or session.
- In **Meetings and procedures**, send the session's firm commitments to People, see the imported and review counts, and open the created items.
- **Closing a meeting**: each action item of the minutes with an owner and a day is one commitment with an id that stays with it through corrections and new versions, and the address `hoard://talos/minutes/<session>#action:<id>`, which opens the minutes on that item, at its sentence and second. **Send N commitments to Kafka and People** (or `minutes_commitments_send`) makes each one a deadline in Kafka and an appointment in People, tied to the contact it names. Sending again after a lost answer reuses the same requests and creates nothing new. Correct the owner, the day or the words on the item (`minutes_action_correct`, `minutes_action_set_due`) and the same deadline and appointment change; without owner or day they are cancelled; move it in Kafka or People and they tell Talos (`agenda_apply_change`), which updates the minutes and the other app. Each item shows whether its deadline and appointment are up to date and opens them.
- **Tell voices apart** (`scribe_voices`): the other side of a call, or a recording with a single track, becomes «Voice 1», «Voice 2»…, and a line where people change is cut there. A voice that sounds like somebody you named before is asked («Is Voice 2 Marta? 72 %»), never written by itself; naming it once is enough for the next recordings. Boltagon does it on this computer, without internet, when a meeting ends or when you ask; it can be undone, and the minutes follow the names.
- **Correct the transcript**: fix the words of a line, take it out or put it back, and give each voice its name in the whole session (`scribe_correct`, `scribe_speaker`). Search, exports, the quotes of the minutes and new minutes use the corrected text.
- **Import a transcript** (`scribe_import_transcript`): SRT, WebVTT or plain text (`[mm:ss] Name: words`, `Name: words`) becomes a session with its speakers and times, ready for minutes, chapters and search.
- **Changes kept apart**: an agent that opens a proposal (`proposal_open`, or `X-Hoard-Mode: propose` on a normal tool) changes the minutes, the transcript, the names of the voices, the notes or the tags without touching them. Each change waits to be kept, discarded or taken back, on the page of the session or with the proposal tools. Writing the minutes again with the model arrives the same way: only what differs, on top of the ones you have. `minutes_edit` changes the summary, the decisions, the agreements, the questions or the attendees.
- **Versions of the minutes**: every rewrite, import and correction is a numbered version with what changed in each agreement (`minutes_revision_get`). A new version recognises the agreements it continues, keeps what was corrected by hand and moves the deadlines already sent; what it drops is cancelled when the commitments are sent again. **File in a Kafka dossier** (`minutes_archive`) keeps each version as a document of the meeting's dossier, linked to the previous one.
- **Import minutes** (`meeting_import`): the last meeting of Baird's meeting mode, its folder (`events.jsonl`, `frames/` and the minutes) or a reviewed Markdown file becomes a session with transcript, agreements, owners, days, corrections, missing intervals and the picture of each moment. The same meeting again is a new version of the same session. Other apps hand over timed segments with `minutes_from_segments`.

**Services**
- Health checks, incidents with probable causes, logs, GPU and VRAM history, uptime, restart policies, a watch list, reboot detection and an audit trail of agent calls.
- **The Sparks while this machine is off**: what the app that looks after them restarted, reloaded or could not put right arrives with the hub and becomes incidents with the times they really had. If Talos saw the same fall, it stays one incident.
- An incident's **timeline** puts its opening, closure, related services, GPU samples, log lines and actions in order. Each evidence entry can jump to its source.
- Public sites: uptime, TLS certificates, domain expiry and DNS. A site can opt in to a scheduled SEO/GEO audit (`seo_interval_h`, 1 to 720 hours): the first success is the baseline, later runs are compared with the previous run and the baseline, and a drop in score or a new critical finding raises an alert on the family bus. Categories that could not be measured never count as a worsening.

**Disk**
- Scans with a tree and treemap (keyboard navigable), hotspots, largest and stale files, a junk catalogue, find files, folder explanations, cleanup scripts, deletion to the recycle bin or permanent with safeguards, ZIP splitting and management of model backups.

- **Compare scans** saves a reference per scanned root and compares later scans by total size, top-level folder and file extension. Open an existing folder directly from the changes list.

**Cross-module recall**
- Recall queries screen, clipboard and audio together inside this process.
- In **Activity → Recall → Central memory**, search across the family by sphere and project and open each result using its family address.
- In **Activity → Recall**, the address preserves your search and filters when you reload or go back. Save a search or time window as a named investigation with notes and pinned evidence. Reopen it from the list or its direct address to run the same query and jump to a pinned result.

## Run it

Python 3.11+; Windows is required for desktop capture and system integrations.

Windows:

```powershell
git clone https://github.com/Luissalet/TalosHoard.git
cd TalosHoard
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m talos_hoard   # http://127.0.0.1:5220
```

Linux and macOS:

```sh
git clone https://github.com/Luissalet/TalosHoard.git
cd TalosHoard
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m talos_hoard   # http://127.0.0.1:5220
```

Open `http://127.0.0.1:5220`. `Start.cmd` sets up the environment if needed. The server never opens a window automatically; the Hoard Hub reads `faustus-plugin.json` for explicit launch and MCP access.

| Variable | Purpose |
| --- | --- |
| `TALOS_DATA_DIR`, `TALOS_PORT` / `--port` | Central data folder and port. |
| `TALOS_URL`, `TALOS_TOKEN_FILE` | Settings for the MCP bridge. |
| `TALOS_KNOWLEDGE_DIR`, `TALOS_KNOWLEDGE_TICK_S` | Folder of the central memory publication files, and seconds between delivery passes (60 by default, 5 at least). |

A new installation stores data in `data/<module>`. To keep the history of the original apps, with every module off run `scripts\adopt_data.py --parent "C:\path\to\Hoards"`: it writes only `data/modules.json` and leaves databases, screenshots, clipboard images, recordings, settings, tokens and disk snapshots where they are. Module data can also be relocated into `data/native/<module>/data`, moving whole trees. Disabling a module never deletes its history; on activation the native engine resumes with its saved privacy and retention settings.

## Connect to Faustus and the Hoard family

- **Screen privacy**. The local `GET /screen/api/private` reports `"configured": false` before a choice is saved. With `"configured": true`, `"private": true` means private and `"private": false` means non-private. To save a choice, send `POST /screen/api/private` with `{"private": true}` or `{"private": false}`. Both requests work while Screen is off and use Talos's local request guard. Saving the choice leaves Screen off.
- **Materials**: the manifest declares what Talos holds, takes and gives (`x-family.materials`), and `GET /api/family/things`, `/api/family/things/preview` and `/api/family/material` serve it, also with a module off. Recordings, minutes, kept copies, gathered copies, kept captures, the day's story, investigations, incidents and watched sites can be found and previewed from any app. A recording comes as WAV, Ogg, Markdown, text, subtitles or table, and its preview carries the waveform with chapters and spoken lines; minutes come as Markdown, a page to print, table, tasks or calendar. Talos takes sound or video (keeps and transcribes it, or returns text or subtitles), transcripts, written minutes, text and web addresses. Sessions tagged as private and copies marked as sensitive are not listed.
- **MCP**: `GET /api/agent/tools` lists about a hundred tools and `POST /api/agent/call` takes the bearer token in `data/mcp-token`. Calls to an off module answer `module_disabled` and never enable it. `python mcp_server.py` is the stdio bridge; its catalogue works without a running server and never launches one. Modules are controlled with `GET /api/modules`, `PUT /api/modules/{id}` (`{"enabled": true|false}`) and `POST /api/modules/stop-all`, or the tools `talos_modules` and `talos_set_module`.
- **Tool groups**: screen (`screen_*`), clips (`clip_*`, including `clip_bundle`, `clip_compare`, `clip_selections`), activity (`activity_*`, including `activity_project_resume` and `activity_procedure_draft`), audio (`scribe_*`, including `scribe_requirements`, `scribe_chapters`, `scribe_echo_check`, `scribe_bench`), services (`service*`, `sites_*`, including `sites_seo`, `sites_seo_run`, `sites_seo_baseline`), disk and recall. Every tool is listed in [`provenance/`](provenance/).
- **Faustus attention and farm**: the Services module reads what Faustus is waiting on you for (`faustus_attention`) and what it is running (`faustus_farm`) with read-only tokens. It follows Faustus wherever it lives: first `CASSANDRA_FAUSTUS_URL` (default `http://127.0.0.1:7000`), then the address the Hub reports when Faustus runs on a Spark. Tokens are sent only to this machine or to an address of your tailnet (`*.ts.net`, `100.64.0.0/10`).
- **Copilot**: Talos serves the Faustus panel itself (`/api/copilot/*`, also under each module's path). The Services interface tells the assistant which service, site, incident or filter is on screen; the conversation lives in Faustus.
- **Hub**: events and notifications, and compatibility entries for retired identities that keep family tokens, references and cross-app calls working without running the old servers. The meeting commitments feed the people app, and the audio tools also answer on `/legacy/funes/`.
- **Models**: text-model requests use the family's configured global model service; audio and visual engines keep their optional local model downloads and GPU leases. No model loads while its module is off.
- **Skills**: `hoard-what-happened`, `hoard-daily-digest`, `systematic-debugging` and `local-voice-comparison` are offered to connecting agents.
- **Central memory (Mopple)**: only curated knowledge leaves Talos: work-session summaries and reusable procedures that you or an agent explicitly publish, and finished meeting minutes (summary, decisions and open questions). Transcripts, audio, screenshots, clipboard clips, window titles and the rest of the raw activity never leave. The `knowledge.publish` setting (`PUT /api/knowledge/settings`, `{"publish": "off"|"file"|"push"}`) is `off` by default, and then nothing is published. With `file`, published entries go to `mopple-summaries.jsonl` next to the activity data, which Mopple's importer reads; with `push` they are also sent at once through the family client (queued locally while Mopple is away), and minutes that become final are sent too. Publish with the tools `summary_publish` (curated `text` with `start`/`end`, or a `day` with a stored "Write my day" narrative) and `procedure_publish` (verified `text`, or the activity draft of a window), withdraw with `summary_unpublish` / `procedure_unpublish`, and check `knowledge_status` or the `knowledge` block of `/api/health`. The importer only adds entries: withdrawing an entry in `file` mode does not remove what Mopple already imported. Publishing the same content again writes and sends nothing; in `push` mode, entries Mopple refused (a token the hub did not accept, for example) are sent again on each cycle, and a withdrawal Mopple did not silence is shown as an error and retried when you withdraw it again. In `push` mode a withdrawal silences the item in Mopple in whatever sphere and project it was filed under (Mopple accepts the silence because Talos is the app that owns the address), so it stops appearing in search, «Today» and «Related»; publishing it again restores it.
- **Central memory in the interface**: the **Central memory** page (`/static/knowledge.html`, in the bar) chooses the mode (off, file, send now), says what never leaves, shows the published / waiting / refused counters with the last error, and lists what is published (type, title and id, date, delivery status) with **Withdraw** behind a confirmation; sent minutes are listed but are silenced in Mopple, not here. The gestures sit where the things are: **Write my day** (Activity → Today) publishes the day's narrative (it asks for the project) or withdraws it; the procedure draft in **Meetings and procedures** publishes its Markdown as shown (title, optional project) or withdraws it; a final meeting's minutes (Audio session page and the meeting tab) say whether they were sent, wait in the outbox, were refused or go through the importer. With publishing off every publish button is disabled and says why. `GET /api/knowledge/minutes/{session_id}` answers that per-meeting state (never the minutes text), and `GET /api/knowledge` gives each entry its `status` (`file`, `sent`, `queued`, `refused`) plus the sent `minutes`.
- **Related across the family**: on an Audio session page with final minutes, **Details** lists what the other apps of the family know about that meeting, grouped by app, each entry opening the exact place in its app; in **Meetings and procedures** a published procedure shows the same under its state. Only what Talos would publish of the minutes is read (summary, decisions, open questions; never actions, participants or transcript) and only the title and a few distinctive words of it leave Talos; a procedure sends only its title, and an unpublished draft asks nothing. The server decides the scope from the item's `uri` (`KnowledgePublisher.related_scope`): minutes in their session's sphere and project (personal without a project unless the session names them), as Talos files them; a published procedure or summary in the sphere and project it was published with. The page's own `scope` is ignored and Talos's own items are left out. Minutes that are not final, are being rewritten, or belong to a session tagged `privado`, `privada` or `private` ask nothing (`data-private`), and the server refuses them too (409 or 403). Routes: `GET /api/family/related`, `GET /api/family/related/open`, `GET /api/family/related.js`.
- **Family links**: a `hoard://<app>/<type>/<id>` in the minutes of an Audio session or in a proposed procedure becomes a link «app · title» that opens the exact place in its app; the URIs in a session's notes are listed, linked, under them. Never for a private session. Talos relays through its own `/api/family/open` as `talos`. The related panel is silent (declined, no Retry) for private, unfinished or unpublished items.
- **Memory sphere of a session**: **Details** on a session page sets the sphere (personal, work, freelance) and an optional project its minutes are filed under (`PATCH /audio/api/sessions/<id>` `{sphere, project}`; `""` clears the project). Unset, nothing changes: personal sphere without a project (migration 6 adds both columns with that default). Push publication, «Related across the family» and the minutes' state use it. Mopple's importer files the minutes it reads from the audio database under the same sphere and project, so the importer and push publication end in the same place.

## Project layout

| Path | Contents |
| --- | --- |
| `talos_hoard/` | Combined server, module lifecycle and tool catalogue |
| `argus/`, `cassandra_hoard/`, `diskhoard/`, `echo/`, `funes_hoard/` | Engines of the Screen, Services, Disk, Clipboard and Audio/Activity modules |
| `ui/` | Native interface projects (`npm ci && npm run build` in each; built assets are included); [DESIGN.md](DESIGN.md) says how they look |
| `compatibility/` | Manifests that preserve the retired identities |
| `provenance/` | Licences and exact source commits |
| `scripts/` | Data adoption, catalogue builder, synthetic QA server, MCP verification |
| `tests/`, `legacy_tests/` | Test suites |

```powershell
python -m pytest tests -q      # needs pytest and pytest-asyncio
```

`scripts/qa_server.py` starts a synthetic instance with fake capture and audio and offline network engines.

License: MIT (see `LICENSE`).
