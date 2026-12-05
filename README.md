# SlideShift backend

The API behind SlideShift. It turns outdated lecture slides into clean slides and interactive lectures. Built with FastAPI, SQLAlchemy 2 (async), PostgreSQL and Alembic.

Course 503N / 798S Agentic Systems, Fall 2026. Zahraa Salloum and Razan Al Moughrabi.

## Links

* Live app on Azure: https://slideshift-review-1d199d19.austriaeast.cloudapp.azure.com/ (sign in with the lecturer account the team gives you, public sign up is closed)
  * The live app needs a real Gemini API key on the server to generate: `GEMINI_API_KEY` in the server `.env`, with `SLIDESHIFT_PIPELINE_PROVIDER=gemini` and `SLIDESHIFT_PIPELINE_MODEL=models/gemini-3.5-flash-lite`. Without it the server uses the offline mock model, which only checks the setup.
* Backend (this repository): https://github.com/zahraa-salloum/slideshift-backend
* Frontend (the Angular web app): https://github.com/zahraa-salloum/slideshift-frontend
* Technical report: `SlideShift_Technical_Report.docx` in the frontend repository, https://github.com/zahraa-salloum/slideshift-frontend/blob/main/SlideShift_Technical_Report.docx
* SlideShift lab (where the pipeline was built and its settings measured): https://github.com/zahraa-salloum/slideshift-lab
* Figma design: https://www.figma.com/design/jD4CyCuAAI0oDQA3Ooa2mX/SlideShift?node-id=1-2&t=bo8apRD9RkFA6NqV-1

## Run it

You need Python 3.11, [uv](https://docs.astral.sh/uv/) and Docker Desktop. To upload PowerPoint
decks you also need Microsoft PowerPoint (Windows) or [LibreOffice](https://www.libreoffice.org/):
a `.pptx` is turned into a PDF by one of them before it is read. PDF decks need neither.

```bash
cp .env.example .env
```

Fill in `SLIDESHIFT_JWT_SECRET` (the file shows how to generate one). Then:

```bash
docker compose up -d db
```

```bash
uv sync
```

Install the browser the checks use. It measures every page (overflow, overlap, text size) and draws
the slide pictures; without it those checks are skipped and counted as skipped, never passed:

```bash
uv run playwright install chromium
```

```bash
uv run alembic upgrade head
```

```bash
uv run python -m scripts.seed
```

```bash
uv run uvicorn app.main:app --reload --port 8000
```

In a second terminal, start the run worker. It executes the queued runs (model calls, checks, repairs):

```bash
uv run python -m app.worker
```

The seed script creates `demo@example.com` with three courses and twelve projects from the Figma design, and prints its password once (or uses `SLIDESHIFT_DEMO_PASSWORD`).

The web app is in the [slideshift-frontend](https://github.com/zahraa-salloum/slideshift-frontend) repository (`npm ci`, then `npm start`, at http://localhost:4200). It talks to this API on port 8000.

### Make an admin

Admins see the Costs, Errors, Runs, Users, Models and Templates pages. There is no screen to become one, on purpose: the first admin is made by someone with access to the server. Create the account first (sign up in the web app, or use the seeded `demo@example.com`), then, with the database running:

```bash
uv run python -m scripts.make_admin someone@example.com
```

It prints `someone@example.com is now admin.`, or `No account with the email ...` when there is no such account yet. The account's sessions end, so sign in again to see the admin pages. To make it a lecturer again:

```bash
uv run python -m scripts.make_admin someone@example.com --remove
```

The email is matched without regard to case. Once there is one admin, other accounts can be made admins from the Users page.

API docs: http://localhost:8000/docs (development only, turned off in production).

To run the API and the worker in containers too: `docker compose up --build`.

The worker uses the offline mock model unless `.env` says otherwise. To use Gemini, set `SLIDESHIFT_PIPELINE_PROVIDER=gemini`, `SLIDESHIFT_PIPELINE_MODEL=models/gemini-3.5-flash-lite` and `GEMINI_API_KEY`. Real runs cost money and count against the lecturer's monthly limit.

## Check it

```bash
uv run pytest --cov
```

```bash
uv run ruff check . && uv run ruff format --check . && uv run mypy app
```

```bash
uv run pip-audit
```

Tests use SQLite through the same models, so they need no database, network, mail or model call. The pipeline is exercised with the offline mock model, end to end from upload to a finished run. CI also runs every migration up and down on a real PostgreSQL.

`tests/pipeline/` holds the lab's own tests, copied with the pipeline. Tests that read the lab's sample decks run when `slideshift-lab` sits next to this folder and are skipped otherwise (CI).

## Layout

```
app/
  main.py            app factory: middleware, error handlers, routers
  core/              config, security (passwords, tokens), errors, logging, middleware, rate limits
  db/                engine, session, declarative base and shared column types
  models/            SQLAlchemy tables (users, tokens, courses, projects, usage)
  schemas/           Pydantic request and response models, the API contract
  services/          business logic, one class per area, no HTTP in here
  api/v1/            thin routers: validate, call a service, return a schema
  worker.py          the run worker process
pipeline/            the SlideShift pipeline, copied unchanged from slideshift-lab
alembic/             migrations
scripts/seed.py      demo data for development
scripts/sync_pipeline.py   copied the pipeline from the lab once; refuses to run now
tests/               API, security, wizard, worker and migration tests
tests/pipeline/      the pipeline tests, first copied from the lab
```

Rule of thumb: routers stay thin, services hold the logic, schemas are the contract with the frontend.

## The pipeline and the worker

The pipeline (ingest, prompts, model calls, renderers, checks, repair) was built in `slideshift-lab`, where every setting is exposed and measured, and copied here on 10 November 2026. Since 14 November 2026 it is changed here, in `pipeline/` and `tests/pipeline/`: the lab belongs to someone else and the two are merged by hand later.

`scripts/sync_pipeline.py` would copy the lab over this folder and lose those changes, so it refuses to run unless given `--overwrite-backend`. A pipeline fix follows the lab's rule: a new failure gets a row in `FAILURE_MATRIX.md` and a test in `tests/pipeline/` first. `pipeline/` keeps the lab's own style, so the backend's ruff and mypy skip it. Its tests run here as part of the suite.

The product hides the lab's settings. The wizard offers a few plain choices and `app/services/run_settings.py` maps them to the pipeline settings, fixing everything else to the winners of the lab's settings sweep. Speaker notes are never sent.

How a run flows:

1. `POST /decks` checks the file (type, size, real signature, zip structure) and reads it with the pipeline's reader. No model call.
2. `POST /projects` checks the usage limit, creates the project and queues a run with everything the pipeline needs.
3. The worker claims the run with a conditional update (so two workers never take the same run), checks the limit again, starts the pipeline and copies its progress into the run every couple of seconds. That update is also its heartbeat.
4. At the end it records the cost against the lecturer's month, and sets the project to Ready, Needs review or Failed.
5. A run whose worker stopped reporting is marked failed by the next worker. A lecturer can stop a run at any time.

In PDF to Slides, the worker checks selected pages with uncropped drawings before it splits the text. It sends at most nine page images to the configured vision model in groups of three and reuses cached detections. The worker crops figures from a copy of the PDF, matches short printed captions to their images, and removes plain backgrounds on light slide themes when the figure can be kept intact. Formula regions with broken text extraction stay as source crops. The original upload remains available in the editor.

## The editor

For slide decks with pale source figure margins on a dark canvas, the editor can suggest a lighter template and show a side by side comparison of the same slide. It uses local image and contrast checks and leaves the saved deck intact.

`/projects/{id}/editor` returns the finished result: slides (Slides mode) or screens (Interactive lecture), each with its layout or component, source slides and checks. Edits go through the lab's own edit code (`pipeline/edits.py`, `patches.py`, `export.py`), so the page is always rebuilt from the plan and checked again:

* delete a slide or a screen, and undo the last edit (no model call)
* change one slide or screen through a prompt: one model call (with repairs), shown as a preview, applied only when the lecturer accepts it, refused if it fails a check, costed against the monthly limit
* download every slide as PDF or as an editable PowerPoint (text boxes, lists, tables and pictures placed as on the page; diagrams as pictures; opens in Google Slides), one slide as PDF, or a lecture as HTML
* figures: choose the original picture, the rebuilt diagram or a new picture for each figure; edit the numbers of a rebuilt chart (drawn again and marked as the lecturer's numbers); ask the image model for a new picture (`SLIDESHIFT_IMAGE_PROVIDER`, mock by default), kept as a version until chosen and costed against the limit
* AI written text (headings, card titles, notes, quiz questions the pipeline lists): the lecturer approves it, saved in `ai_text_approvals`. A slide or screen with unapproved AI text needs review. Editing or removing that text is a pipeline action, still to build in `pipeline/`

## Account and admin

* `/me`: name, university, department and theme. The email and the role can not be changed here. `/me/photo` takes a PNG or JPEG up to 2 MB; the server draws it again as a 256 pixel PNG (no metadata, nothing hidden after the picture) and keeps only that, in `user_photos`. `/me/usage/details` feeds the Usage and plan page.
* `/admin/*` needs the admin role on every request: costs, errors by kind, runs with filters and paging, one run with its attempts and the pipeline's `run.json`, lecturers with their spend, and the models page. Admin changes are logged with the admin's id.
* Which model a run uses: the lecturer's own model (Users), else the admin default (Models, stored in `app_settings`), else `SLIDESHIFT_PIPELINE_MODEL`. Only models of the configured provider can be chosen, and a stored model the provider no longer lists is ignored. The same order applies to the monthly limit and to the picture model.
* With Gemini, the Models page shows the models Gemini offers now (`app/services/gemini_catalog.py`, the free `GET /v1beta/models` list, kept 15 minutes, `?refresh=true` reads it again). Text models: Gemini 3.5 and newer that write text. Pictures: every Gemini image model (Imagen can not edit a picture, so it is left out). The list has no prices, and spend and the limits are counted from `providers.json`, so a model without a price there is shown but can not be chosen until its price is added. If Gemini does not answer, the priced `providers.json` models are shown. Tests never call Google (`no_gemini_list` in `tests/conftest.py`).
* The first admin is made on the server: `uv run python -m scripts.make_admin someone@example.com`. After that an admin can make any lecturer an admin on the Users page (`PATCH /admin/users/{id}` with `role`). Once an admin, always an admin: the API refuses to turn an admin back into a lecturer (`admin_stays`), so the admin pages always have someone. Only someone with server access can undo it, with `make_admin --remove`, which also ends that person's sessions.

Generated pages are shown in the browser in a sandboxed iframe (`sandbox allow-scripts`, no same origin, a CSP that blocks every network request). The iframe can not send the bearer token, so page and slide image URLs carry a short lived page token that only opens pages of that one project.

## Video Studio

Open a finished Video project and choose the Studio tab. Select a scene to see which claims it uses and where the supporting text appears in the uploaded deck. Lecturer decisions and source support are recorded separately. If the chapter contains saved claim evidence, you can preview revised narration, rebuild from surviving claims or replace the visuals with the available source material. Selecting a preview leaves the active player intact. Accepting it switches the player and captions to that revision. Scene locks protect accepted work and earlier versions can be restored.

Draft player and review report downloads are available for playable chapters. User reviewed and evidence checked exports use the server's current claim and technical checks. The latter describes a check against the uploaded material. It provides no independent validation. Revised scenes currently export as HTML and captions.

The Studio stores review data and immutable player versions inside the chapter's run directory. Keep this directory on persistent storage shared by API instances, with SQLite locking support. Back up the chapter directory to preserve revision history.

Preview, Video Studio and Verification Center each have their own workspace. Studio selects chapter scenes and edits embedded source illustrations with renderer presets for size, position, title color, reveal and reading hold. A proposal renders a new player and retains the unaffected audio and cues. Verification Center links to the relevant scene and can recheck the exact cited excerpt from an older chapter. Rechecking source evidence changes the review record. Restoring the content is an explicit scene proposal.

Rutherford particle paths are an optional Studio visualization. The editor offers it when an active claim cites a description of alpha particle scattering through gold foil. The built-in renderer computes schematic trajectories and uses the existing theme, audio and caption timings. Preview and acceptance follow the normal revision flow.

## Native SmartArt in Slides and PDF to Slides

In the slide editor, choose **Download**, then **PowerPoint with SmartArt (.pptx)**. This exports supported
processes of up to six steps, block lists, timelines, matrices, hub diagrams, pyramids, hexagon
clusters, and cycles without a center label as native SmartArt. Hub diagrams preserve the relationship
between the central idea and its branches.
The slide template preview shows all eight diagram layouts in the template and palette you choose.
PowerPoint can edit or rearrange the nodes. A matching original PowerPoint diagram is reused when its layout and
node text match the current slide. The native download uses the editor's slide design and theme colors. The
regular PowerPoint download follows the project's export profile and course template settings.

The exporter fills trusted PowerPoint templates with text from the reviewed slide and validates the
diagram relationships before returning the file. Source diagrams with external links are skipped.
Diagrams with timed builds, equations, or content that needs more room use the regular slide objects.

### Inspect or copy SmartArt from a PowerPoint file

PowerPoint imports read the SmartArt data model, including text and the parent order it uses. To inspect diagrams or copy a selected native frame into a separate editable deck, use the backend command below.

~~~powershell
.\.venv\Scripts\python.exe -m pipeline.smartart input.pptx --slide 2
.\.venv\Scripts\python.exe -m pipeline.smartart input.pptx --slide 2 --diagram 1 --copy extracted.pptx
~~~

The copy resolves the data, layout, quick style, colors and cached drawing. It keeps their editability. It uses the destination slide master and preserves the native layout and style definitions. The output path must be new.

## Security

The threats, the defence against each, its test or real run, and what is still at risk are in [THREAT_MODEL.md](THREAT_MODEL.md).

* **Passwords** are hashed with Argon2id and upgraded automatically when the parameters change. Login spends the same time on unknown emails, and the error never says which part was wrong.
* **Sessions.** A short access token (15 minutes, JWT with issuer, audience, type and version) is kept in memory by the web app. The refresh token is a random string in an HttpOnly, SameSite=Strict cookie limited to `/api/v1/auth`. Only its SHA 256 hash is stored.
* **Rotation and theft detection.** Every refresh replaces the token. If an old token comes back, the whole login family is revoked. Within 10 seconds of a renewal the old token is renewed again instead, as long as the login is still live: that covers two tabs refreshing at once and a page reload that lost the new cookie. A logout, password change or revocation leaves no live token, so the grace window never brings a session back.
* **Password change or reset** ends every session at once (token version and refresh revocation).
* **Reset links** are single use, expire after 30 minutes, are sent in the URL fragment so they never reach a server log, and the response is identical whether or not the account exists.
* **CSRF.** Cookie endpoints need SameSite=Strict, a custom `X-Requested-With` header and a matching `Origin`.
* **Authorization.** Every query is scoped to the signed in lecturer. Another lecturer's course or project is reported as not found, so ids can not be probed.
* **Uploads.** PDF and PPTX only, up to 50 MB, checked by real file signature and zip structure (entry count and unpacked size, against zip bombs) before any parser sees them. Stored under a random id, never under the uploaded name. A failed upload leaves nothing behind. The lecturer must confirm they may send the deck to the model.
* **Input.** Unknown fields are rejected. Strings are trimmed, length limited and free of control characters. Course defaults are fixed choices, never free text, so nothing there can carry instructions to the model. Request bodies are capped at 1 MB.
* **Rate limits** on log in, sign up and password reset.
* **Headers.** Strict CSP, nosniff, no framing, no referrer, HSTS over HTTPS, trusted hosts and a CORS allow list of one origin.
* **Errors** follow RFC 9457 problem details with a stable `code`. Server errors never leak internals. Validation errors never echo submitted values.
* **Video Studio.** A source recheck sends the selected claim, its cited entries and section heading to Gemini. A visual prompt sends the request, current scene, renderer capabilities and checked excerpts. A narration prompt sends the request and the selected scene's surviving checked statements to the configured Gemini model. A narration preview sends the selected narration to the chapter's saved voice provider when it uses an online voice. Evidence review and source visual previews use saved content locally. Review decisions and versions follow the run's ownership and retention. A preview never runs code supplied by the user or by the model.
* **Secrets** come from the environment only. Production refuses to start with a weak JWT secret, a plain HTTP frontend origin or the console mailer.
* **Logs** are JSON with a request id on every line. They never contain passwords, tokens, query strings or slide content.

## Product rules enforced here

* A workspace is a course. A project belongs to one course and starts from its defaults.
* Opening a project only reads stored results. It never calls the model.
* Each lecturer has a monthly limit (20 dollars unless the admin sets another). At the limit AI actions stop, while viewing, editing by hand and downloading keep working (`UsageService.ensure_within_limit`).
* The model name is stored for admins only and never sent to lecturers.

## Failure matrix

`FAILURE_MATRIX.md` (a course deliverable) lists every failure found in testing, with its regression test. It was copied from the lab on 14 November 2026 and is kept here from now on: a new failure gets a row (from 139) and a test first. The lab copy stays separate until the two are merged.

## Next

* **Font:** the font of the look (Inter, Plus Jakarta Sans, Source Serif 4) is built into every slide and lecture page (pipeline/fonts.py, FAILURE_MATRIX row 226). Templates are built (`pipeline/templates.py`, admin custom templates).
* **Mailer:** development prints mail to the console (`app/services/mailer.py`). Production needs a real SMTP or API mailer.
* **Prompt changes in the worker:** edits and prompt changes run inside the API process. Moving prompt changes to the worker would keep long model calls off the API.
* **Removing AI text:** lecturers can edit text (`pipeline/text_edits.py`) and approve or revoke AI text, but there is no action that removes an AI text outright.
* **Real runs:** Gemini text and image runs have been made in the product (FAILURE_MATRIX rows 140 to 163). New failures found in them get a row and a test first.

## Verify a saved chapter

The QA command checks scene registrations, embedded audio and caption timing, illustrated assets,
player controls and sampled frames. It reads the saved run and source deck locally. Add `--sheet` for
a frame sheet covering the opening, construction and end of every scene.

```powershell
uv run python -m pipeline.video_qa data/runs/6208d258b316 --chapter 1 --out qa/vector --sheet
```

Use `--player` and `--measure` together to check a revised player against the same source deck. The report
distinguishes procedural scenes, custom model code and actual fallbacks. Older exports are classified only
where the saved settings and registrations establish a decision.

The video setting `comprehension_seconds` defaults to 2.5 seconds for complex Illustrated math scenes.
The voice and captions keep their own clock while the completed construction remains on screen.
