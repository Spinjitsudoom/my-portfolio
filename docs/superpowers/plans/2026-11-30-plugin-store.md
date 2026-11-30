# Shelf Plugin Store Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A plugin store page on the website where developers sign in with GitHub and submit plugins through a form, each submission becomes a reviewed pull request, and merging publishes it, with every plugin showing its image, creator and tags on the site and inside Shelf.

**Architecture:** Four places. **Shelf** (`shelf` repo) gains the image and tag rules, shows images and tags in its apps, and carries the store's seed (`store/`: publish tool, workflows, and now the submission service in `store/worker/`). The **store** (`Spinjitsudoom/shelf-plugins`, created from that seed) and its **inbox** fork hold sources and submissions. A **Cloudflare Worker** does GitHub sign-in and turns forms into pull requests. The **website** gets `plugins.html`.

**Tech Stack:** Python 3.12 + pytest (Shelf, store tools); FastAPI (Shelf server); vanilla JS (Shelf web app, website); Kotlin/Compose (Shelf Android); Cloudflare Workers (plain JS modules, WebCrypto), tested with `node --test` on Node 26, deployed with `npx wrangler`; GitHub Actions; GitHub App.

**Spec:** `docs/superpowers/specs/2026-11-30-plugin-store-design.md` (this repo). Background: Shelf's `docs/superpowers/specs/2026-11-29-plugins-design.md` ("The store").

## Global Constraints

- Website: plain HTML/CSS/vanilla JS, no build step, no npm; the site's look (`--pg-*` tokens, Inter); **SVG icons only, never emoji**; works at phone width with no sideways page scroll.
- Image: `icon.png` in the plugin's folder, **PNG, square, at least 256×256, at most 500 KB**.
- Tags: `tags` in `plugin.toml`, **1 to 5**, each matching `^[a-z0-9][a-z0-9-]{0,19}$` (lowercase letters, digits, dashes, at most 20 characters).
- Starter tags (`store/tags.json`): `home`, `lyrics`, `covers`, `sharing`, `discord`, `last-fm`, `theme`, `playlists`, `autoplay`, `stats`.
- A custom tag is public (picker, store) only once a plugin carrying it is published.
- Submission limits: **5 MB and 300 files** in all; **3 open submissions per account**.
- Session: HMAC-signed, **12 hours**, passed in the URL fragment then removed from the address bar; kept in `sessionStorage`; no cookies.
- Queue cache: **120 seconds**.
- Store owner login: `Spinjitsudoom` (gets `official: true`).
- Repos: store `Spinjitsudoom/shelf-plugins`; inbox `shelf-plugin-inbox/shelf-plugins`, a fork of the store in a free organisation the owner creates (GitHub won't fork a repository into its own account). The organisation name is a Worker var (`INBOX_REPO`), so another free name works.
- Submission branch: `<login>/<id>-<version>` in the inbox. Pull request titles: `Add <name> <version>` / `Update <name> to <version>`. Body carries `<!-- submitted-by: <login> -->` and @mentions the sender.
- The first sender owns an id (`owners.json`, `{"<id>": "<login>"}`); only the owner can send versions of it; the store owner can edit `owners.json` by hand.
- `index.json` stays readable by today's Shelf: existing fields unchanged; new per-plugin fields `author` (login), `author_avatar`, `icon`, `tags`, `official`.
- Outward-facing steps (creating repos, pushing Shelf or the site, deploying, the GitHub App) happen only at the tasks that say so, with the owner's go-ahead at that moment.

## Review Focus

1. **The session runs out while a developer is filling in the form** (12 hours, or they signed in yesterday): Send should say "Sign in again" and keep the dropped plugin, tags and notes, not lose them. Test in Task 9.
2. **A real folder carries junk** (`.git/`, `__pycache__/`, `.DS_Store`, `.venv/`): the page and the service leave dotfiles and `__pycache__` out instead of failing on the 300-file limit or uploading `.git`. Tests in Tasks 6 and 9.
3. **Tags typed loosely** ("Last FM", "  Lyrics", a duplicate, a sixth): normalised to `last-fm`/`lyrics`, duplicates dropped, a sixth refused with a message. Tests in Tasks 1 (checker), 6 (service) and 9 (page).
4. **The store or the service is unreachable**: the page still shows its hero, Submit section and a plain "The store can't be reached right now" in Browse; the queue says it's unavailable; the form says sending isn't possible right now. Test in Task 9.
5. **Sending again**: the same id and version while its pull request is open updates that pull request; a version already published is refused with "Version X is already published: change `version` in plugin.toml". Tests in Task 6.

---

## Part A: Shelf (repo `shelf`, cloned at the scratchpad's `shelf-now/`; commit there)

### Task 1: Image and tag rules in the manifest and the checker

**Files:**
- Modify: `src/shelf/plugins/manifest.py` (`Manifest`, `read`)
- Modify: `src/shelf/plugins/check.py` (`check`)
- Test: `tests/test_plugins_manifest.py`, `tests/test_plugins_check.py`

**Interfaces:**
- Produces: `manifest.TAG: re.Pattern` (`^[a-z0-9][a-z0-9-]{0,19}$`); `Manifest.tags: list[str]` (default `[]`); `manifest.normal_tag(text: str) -> str` (lowercase, trim, runs of spaces/underscores → `-`); `manifest.icon_problem(folder: Path) -> str | None` (`None` when `icon.png` is fine, else the sentence to show); constants `ICON_MIN = 256`, `ICON_MAX_BYTES = 500_000`, `TAGS_MAX = 5`.

- [ ] **Step 1: Write the failing tests**

```python
def test_tags_are_read_and_normalised(tmp_path):
    write_toml(tmp_path, tags=["Lyrics", "last fm", "lyrics"])
    assert manifest.read(tmp_path).tags == ["lyrics", "last-fm"]

def test_six_tags_is_too_many(tmp_path):
    write_toml(tmp_path, tags=["a", "b", "c", "d", "e", "f"])
    with pytest.raises(manifest.ManifestError, match="at most 5 tags"):
        manifest.read(tmp_path)

def test_bad_tag(tmp_path):
    write_toml(tmp_path, tags=["-nope"])
    with pytest.raises(manifest.ManifestError, match="lowercase letters, digits and dashes"):
        manifest.read(tmp_path)

def test_icon_rules(tmp_path):
    assert manifest.icon_problem(tmp_path) == "There's no icon.png"
    png(tmp_path / "icon.png", 300, 200);  assert "square" in manifest.icon_problem(tmp_path)
    png(tmp_path / "icon.png", 128, 128);  assert "at least 256×256" in manifest.icon_problem(tmp_path)
    (tmp_path / "icon.png").write_bytes(b"GIF89a"); assert "isn't a PNG" in manifest.icon_problem(tmp_path)
    png(tmp_path / "icon.png", 512, 512);  assert manifest.icon_problem(tmp_path) is None

def test_check_fails_without_icon_or_tags(example_copy):   # a copy of song-of-the-day
    (example_copy / "icon.png").unlink()
    r = check.check(example_copy, run_tests=False)
    assert any("icon.png" in f for f in r.failures)

def test_check_fails_without_tags(example_copy):
    drop_tags(example_copy)
    assert any("tags" in f for f in check.check(example_copy, run_tests=False).failures)
```

`png(path, w, h)` writes a minimal valid PNG (signature + IHDR); `write_toml` writes a valid plugin.toml with the given extra keys. Put both helpers in the test file.

- [ ] **Step 2: Run them to see them fail**

Run: `uv run pytest tests/test_plugins_manifest.py tests/test_plugins_check.py -q`
Expected: FAIL (`AttributeError: ... normal_tag` / `icon_problem`, `tags`)

- [ ] **Step 3: Implement**

In `manifest.py`: `tags` optional for Shelf (missing → `[]`), each passed through `normal_tag`, duplicates dropped keeping order, then validated against `TAG` and `TAGS_MAX` (messages: "plugin.toml has more than 5 tags: at most 5 tags", "Tag 'x' must be lowercase letters, digits and dashes, at most 20 characters"). `icon_problem` reads the PNG signature and IHDR width/height with `struct` (no Pillow), checks size on disk. Messages: "There's no icon.png", "icon.png isn't a PNG", "icon.png must be square (it's W×H)", "icon.png must be at least 256×256 (it's W×H)", "icon.png must be at most 500 KB (it's N KB)".
In `check.py`, after the manifest reads: `icon_problem` → failure; no tags → failure "plugin.toml needs 1 to 5 `tags`: the store lists and filters plugins by them"; on success add `passed` lines "icon.png is W×H" and "Tags: a, b".

- [ ] **Step 4: Run the tests to see them pass**

Run: `uv run pytest tests/test_plugins_manifest.py tests/test_plugins_check.py -q`
Expected: PASS (the `example_copy` fixture copies song-of-the-day and writes a 512×512 `icon.png` and `tags` into it, so these tests don't wait for Task 2)

- [ ] **Step 5: Commit**

`git commit -am "Plugins: icon.png and tags rules in plugin.toml and the store check"`

### Task 2: Images and tags for the examples, the template and the guide

**Files:**
- Create: `plugins/examples/{song-of-the-day,lyrics-ovh,discord-channel,midnight}/icon.png`, `plugins/template/my-plugin/icon.png`
- Modify: each of those `plugin.toml` (add `tags`), `docs/plugins/guide.md` (sections "Its image", "Tags", and "Sending it to the store" now pointing to `https://spinjitsudoom.github.io/my-portfolio/plugins.html` first, pull requests second), `store/README.md` (same)
- Test: `tests/test_example_plugins.py`

Tags: song-of-the-day `["home"]`; lyrics-ovh `["lyrics"]`; discord-channel `["sharing", "discord"]`; midnight `["theme"]`; template `["home"]`.
Images: 512×512 PNGs rendered from the mockup's art (the `IMG` SVGs in `plugin-store-v3.html`), with headless Chromium like `tools/og/make.py`, then `magick` to strip metadata. The Discord example's art must not be Discord's logo: use a speech bubble with a music note in Discord-ish blue.

- [ ] **Step 1: Add to `test_example_plugins.py`: every example and the template passes `manifest.icon_problem(...) is None` and has 1+ tags.** Run, expect FAIL.
- [ ] **Step 2: Render and add the five images; add the tags.** Run `uv run pytest tests/test_example_plugins.py tests/test_plugins_check.py -q`, expect PASS. Run `python -m shelf.plugins.check plugins/examples/*` and expect exit 0.
- [ ] **Step 3: Update the guide and store README. Commit** `"Plugins: images and tags for the examples and template; guide points to the store form"`.

### Task 3: Shelf shows images and tags (server, web, Android)

**Files:**
- Modify: `src/shelf/plugins/store.py` (`parse_index`, `_listing`), `src/shelf/app.py` (`_about`, new route), `src/shelf/web/js/plugins.js` (`mountMyPlugins`, `mountAdminPlugins` store list and installed list), the web app's CSS for `.plugin-icon`/`.plugin-tags`, `sw.js` cache version bump
- Modify: `android/app/src/main/java/app/shelf/data/Models.kt` (`PluginInfo`), `android/app/src/main/java/app/shelf/ui/settings/PluginSettings.kt` (`PluginEntry`)
- Test: `tests/test_plugins_store.py`, `tests/test_plugins_api.py`, `android/app/src/test/java/app/shelf/ui/settings/PluginSettingsTest.kt` (create if absent, following the other UI tests there)

**Interfaces:**
- Consumes: `Manifest.tags` (Task 1).
- Produces: `parse_index` entries gain `icon: str` (URL or `""`), `tags: list[str]` (only valid tags kept, at most 5), `author_avatar: str`. Store listing items and `_about(item)` gain `icon` and `tags`. `_about` `icon` is `/api/plugin-icons/<id>?v=<version>` when the installed folder has `icon.png`, else the store's `icon` URL if the id is in the cached index, else `""`. Route `GET /api/plugin-icons/{pid}` (signed-in) returns the installed `icon.png` as `image/png`, 404 otherwise. Android `PluginInfo` gains `icon: String? = null`, `tags: List<String> = emptyList()`.

- [ ] **Step 1: Failing tests**

```python
def test_index_keeps_icon_tags_and_drops_bad_tags():
    [p] = store.parse_index(index_with(icon="https://x/i.png", tags=["home", "BAD TAG!", "lyrics"]))
    assert p["icon"] == "https://x/i.png" and p["tags"] == ["home", "lyrics"]

def test_old_index_without_new_fields_still_lists():
    [p] = store.parse_index(index_with())       # no icon/tags/author_avatar keys
    assert p["icon"] == "" and p["tags"] == []

def test_plugin_icon_route(client_with_example_installed):
    r = client.get("/api/plugin-icons/song-of-the-day")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert client.get("/api/plugin-icons/nope").status_code == 404
    assert client.get("/api/plugins").json()[0]["tags"] == ["home"]
```

Android: `PluginEntry` with `icon` set shows an image node tagged `plugin-icon-<id>` and each tag as text; with `icon = null` no image node.

- [ ] **Step 2: Run, expect FAIL.** `uv run pytest tests/test_plugins_store.py tests/test_plugins_api.py -q`; `./gradlew :app:testDebugUnitTest --tests '*PluginSettings*'`
- [ ] **Step 3: Implement.** Web: a 40px rounded image left of the name (`<img class="plugin-icon" loading="lazy">`, omitted when `icon` is empty) and small tag pills under the summary, in all three lists. Android: `AsyncImage` 40dp with 10dp corners before the name column (relative `/api/...` paths go through the existing `address()` as in `PluginRows.kt`), tags as `Tag(...)` chips in a `FlowRow`.
- [ ] **Step 4: Run, expect PASS.** Also a headless look at Settings → Plugins and Admin → Plugins on the web with the examples in developer mode: images and tags show, nothing overflows at 390px.
- [ ] **Step 5: Commit** `"Plugins: show each plugin's image and tags on the web and Android"`.

### Task 4: The store publishes images, tags, owners and creators

**Files:**
- Modify: `store/tools/publish.py` (`publish`), `store/.github/workflows/publish.yml`
- Create: `store/tags.json`, `store/owners.json` (`{}`), `store/tools/submitter.py`
- Test: `tests/test_store_publish.py`, `tests/test_store_submitter.py`

**Interfaces:**
- Produces: `publish(root: Path, base_url: str, today: str | None = None, submitters: dict[str, str] | None = None, store_owner: str = "Spinjitsudoom") -> list[str]`. For each newly published version: copies `icon.png` to `icons/<id>-<version>.png`; `owners.json` gets `setdefault(id, submitters.get(id, store_owner))`; the index entry gets `author` = owner login, `author_avatar` = `https://github.com/<login>.png`, `icon` = `<base_url>/icons/<id>-<version>.png` (of the newest version), `tags` from plugin.toml, `official` = (owner login == store_owner). `submitter.py`: `who_sent(pr: dict) -> str` (the `submitted-by` line when `pr["user"]["login"]` ends in `[bot]`, else that login); CLI `python tools/submitter.py <commit-sha>` prints `id=login` pairs for the plugin folders the merged pull request changed (via `GITHUB_TOKEN` and `GET /repos/{repo}/commits/{sha}/pulls`), nothing when there's no pull request.
- `publish.yml`: a step before publishing runs `submitter.py "$GITHUB_SHA"` and passes each line as `--submitter id=login`; the commit step also adds `icons owners.json`.

- [ ] **Step 1: Failing tests**

```python
def test_publish_lists_icon_tags_and_owner(repo):
    publish.publish(repo, BASE, today=DAY, submitters={"song-of-the-day": "marlow-dev"})
    [e] = json.loads((repo / "index.json").read_text())["plugins"]
    assert e["author"] == "marlow-dev" and e["official"] is False
    assert e["icon"] == f"{BASE}/icons/song-of-the-day-1.0.0.png" and (repo / "icons/song-of-the-day-1.0.0.png").exists()
    assert e["tags"] == ["home"]
    assert json.loads((repo / "owners.json").read_text()) == {"song-of-the-day": "marlow-dev"}

def test_owner_is_kept_on_update_and_defaults_to_store_owner(repo):
    publish.publish(repo, BASE, today=DAY)                       # no pull request: the store owner
    bump_version(repo, "song-of-the-day", "1.0.1")
    publish.publish(repo, BASE, today=DAY, submitters={"song-of-the-day": "someone-else"})
    [e] = json.loads((repo / "index.json").read_text())["plugins"]
    assert e["author"] == "Spinjitsudoom" and e["official"] is True

def test_who_sent():
    assert submitter.who_sent({"user": {"login": "shelf-plugin-store[bot]"}, "body": "x\n<!-- submitted-by: marlow-dev -->"}) == "marlow-dev"
    assert submitter.who_sent({"user": {"login": "tapedeck"}, "body": "<!-- submitted-by: marlow-dev -->"}) == "tapedeck"
```

- [ ] **Step 2: Run, expect FAIL.** `uv run pytest tests/test_store_publish.py tests/test_store_submitter.py -q`
- [ ] **Step 3: Implement** (argparse gains repeated `--submitter id=login`).
- [ ] **Step 4: Run, expect PASS**, plus the existing Shelf-installs-what-it-makes test still passes.
- [ ] **Step 5: Commit** `"Store: publish images, tags, creators and owners"`.

### Task 5: The store's check reports the sender, the owner and new tags

**Files:**
- Create: `store/tools/review.py`
- Modify: `store/.github/workflows/check.yml` (a step after "Only plugin folders change": `python tools/review.py` with the pull request's author and body from the event, appends to `$GITHUB_STEP_SUMMARY`, and its exit status counts)
- Test: `tests/test_store_review.py`

**Interfaces:**
- Consumes: `submitter.who_sent` (Task 4), `owners.json`, `tags.json`, `index.json`.
- Produces: `review(root: Path, changed_ids: list[str], sender: str) -> tuple[bool, str]` (ok, markdown). Lines: "Sent by @x (new plugin: x will own `id`)" / "Sent by @x (owner of `id`)"; failure "`id` belongs to @y; only @y can send new versions of it"; failure "Version V of `id` is already published: change `version` in plugin.toml"; "Tags: a, b" with "New tag: vinyl" for each tag in neither `tags.json` nor any listed plugin.

- [ ] **Step 1: Failing tests** for: new id; owner update; someone else's id (ok False); already-published version (ok False); a new tag flagged and a starter tag not flagged.
- [ ] **Step 2: Run, expect FAIL.** `uv run pytest tests/test_store_review.py -q`
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit** `"Store: the check reports who sent it, ownership and new tags"`.

## Part B: The submission service and the store going live

### Task 6: The Worker

**Files (all under `store/worker/` in Shelf, so they move into the store repository with the seed):**
- Create: `wrangler.toml` (name `shelf-plugin-store`, `main = "src/index.js"`, vars `STORE_REPO`, `INBOX_REPO`, `SITE_ORIGIN = "https://spinjitsudoom.github.io"`, `SITE_PAGE = "https://spinjitsudoom.github.io/my-portfolio/plugins.html"`, `APP_SLUG`), `package.json` (scripts `test: node --test test/`, `deploy: wrangler deploy`; devDependency `wrangler` only)
- Create: `src/index.js` (router + CORS for `SITE_ORIGIN`), `src/session.js`, `src/github.js`, `src/rules.js`, `src/submit.js`, `src/queue.js`, `src/tags.js`
- Test: `test/session.test.js`, `test/rules.test.js`, `test/submit.test.js`, `test/queue.test.js` (a fake `fetch` that records GitHub API calls and answers from fixtures)

**Interfaces:**
- Secrets (`wrangler secret put`): `APP_ID`, `APP_PRIVATE_KEY` (PKCS#8 PEM), `CLIENT_ID`, `CLIENT_SECRET`, `SESSION_KEY`.
- Routes:
  - `GET /login` → 302 to `https://github.com/login/oauth/authorize?client_id=…&state=<signed nonce>`.
  - `GET /callback?code&state` → exchanges the code, reads `/user`, 302 to `SITE_PAGE#session=<token>&login=<login>&avatar=<url>`; a bad state or code → `SITE_PAGE#signin-error=<message>`.
  - `GET /tags` → `{"tags": [{"tag", "count"}]}`: starter tags plus tags of listed plugins (from the store's `index.json` and `tags.json`), cached 120 s.
  - `GET /queue` → `{"items": [{"number", "url", "title", "id", "version", "sender", "avatar", "icon", "status", "opened"}]}`, `status` ∈ `checking | failed | ready | changes`, from open pull requests on the store + their check runs + reviews; cached 120 s. `icon` is the inbox branch's raw `icon.png` URL.
  - `POST /submit` (header `Authorization: Bearer <session>`, JSON `{"files": [{"path", "base64"}], "tags": [..], "notes": "", "agree": [true, true]}`) → `{"number", "url", "updated": bool}`; errors `{"error": "<sentence>"}` with 400/401/403/409/413/429.
- `session.js`: `sign(payload: object, key: string, ttlSeconds = 43200) -> Promise<string>`, `verify(token: string, key: string) -> Promise<object | null>` (HMAC-SHA256 via WebCrypto; expired or tampered → null).
- `rules.js` (pure, shared rules): `normalTag(s) -> string`, `checkTags(list) -> {tags, error}`, `cleanFiles(files) -> {id, files, error}` (drops dotfile paths and `__pycache__`; requires one top folder; rejects `..`, absolute paths, >300 files, >5 MB; strips the top folder), `pngSize(bytes) -> [w, h] | null`, `checkIcon(bytes) -> error | null`, `readToml(text) -> {id, name, version, tags}` (just the flat keys needed; quoted strings and a one-line string array), `setTags(tomlText, tags) -> string` (replaces or adds the `tags = [...]` line).
- `github.js`: `appJwt(env) -> Promise<string>` (RS256 via WebCrypto), `installationToken(env, repo) -> Promise<string>`, `gh(token, method, path, body?) -> Promise<object>`.
- `submit.js`: `submit(env, login, body) -> Promise<{number, url, updated}>`. Order: verify agreement → `cleanFiles` → `readToml(plugin.toml)` (id must equal the folder) → `checkIcon` → `checkTags`, then `setTags` into plugin.toml → ownership from the store's `owners.json` (403 "This plugin id belongs to @y") → published versions from `index.json` (409 already published) → open pull requests by this sender (body marker) for other ids ≥ 3 → 429 "You have 3 submissions waiting for review" → write blobs, tree, commit on `<login>/<id>-<version>` in the inbox (force-update if it exists) → open the pull request into the store, or update the existing open one for that branch (title, body), and set label `new plugin` or `update`.

- [ ] **Step 1: Failing tests**

```js
test('session round trip, expiry and tampering', async () => {
  const t = await sign({ login: 'marlow-dev' }, 'k', 60);
  assert.equal((await verify(t, 'k')).login, 'marlow-dev');
  assert.equal(await verify(t + 'x', 'k'), null);
  assert.equal(await verify(await sign({ login: 'a' }, 'k', -1), 'k'), null);
});
test('tags are normalised, deduped and capped', () => {
  assert.deepEqual(checkTags(['Last FM', ' Lyrics', 'lyrics']).tags, ['last-fm', 'lyrics']);
  assert.match(checkTags(['a','b','c','d','e','f']).error, /at most 5/);
});
test('junk is left out and paths are checked', () => {
  const r = cleanFiles([f('my/plugin.toml'), f('my/.git/HEAD'), f('my/__pycache__/x.pyc'), f('my/.DS_Store')]);
  assert.deepEqual(r.files.map(x => x.path), ['plugin.toml']);
  assert.match(cleanFiles([f('a/x'), f('b/y')]).error, /one folder/);
  assert.match(cleanFiles([f('a/../x')]).error, /path/);
});
test('someone else\'s id is refused', ...403...);
test('an already published version is refused', ...409 /already published/...);
test('a fourth waiting submission is refused', ...429...);
test('sending again updates the open pull request', async () => {
  // fixtures: an open PR whose head is marlow-dev/lastfm-scrobbler-1.0.0
  const r = await submit(env, 'marlow-dev', body);
  assert.equal(r.updated, true); assert.ok(calls.some(c => c.method === 'PATCH' && c.path.endsWith('/pulls/12')));
});
test('a new submission opens a pull request with the marker and mention', async () => {
  const r = await submit(env, 'marlow-dev', body);
  const pr = calls.find(c => c.method === 'POST' && c.path.endsWith('/pulls'));
  assert.match(pr.body.body, /<!-- submitted-by: marlow-dev -->/); assert.match(pr.body.body, /@marlow-dev/);
  assert.equal(pr.body.head, 'shelf-plugin-inbox:marlow-dev/lastfm-scrobbler-1.0.0');   // inbox org:branch
});
test('queue statuses', ...checking / failed / ready / changes from check runs and reviews...);
```

- [ ] **Step 2: Run, expect FAIL.** `cd store/worker && npm install && npm test`
- [ ] **Step 3: Implement** the modules above.
- [ ] **Step 4: Run, expect PASS.** Then `npx wrangler dev` locally and `curl` `/tags` and `/queue` against a fixture-backed `env` (or skip until Task 7's secrets exist).
- [ ] **Step 5: Commit** `"Store: the submission service (Cloudflare Worker)"`.

### Task 7: GitHub App, repositories, deploy (owner's logins; outward-facing)

**Files:**
- Create: `store/worker/app-manifest.json` (name "Shelf Plugin Store", url the store page, callback `https://shelf-plugin-store.<subdomain>.workers.dev/callback`, `request_oauth_on_install: false`, permissions `contents: write`, `pull_requests: write`, `issues: write` (labels), `checks: read`, `metadata: read`; no user permissions; no webhook), `store/worker/SETUP.md` (the steps below, in order, written for the owner), `store/worker/create-app.html` (a local page that posts the manifest to `https://github.com/settings/apps/new` and shows the returned code's next step)

- [ ] **Step 1: Ask the owner for the go-ahead, then create the repositories:** `gh repo create Spinjitsudoom/shelf-plugins --public`, push the contents of Shelf's `store/` (with `owners.json` = the four examples → `Spinjitsudoom`, and the four example folders under `plugins/`), run its Publish workflow once and check `index.json` lists 4 plugins with icons and tags. Then the owner creates the free organisation (github.com/organizations/plan, Free), and Claude runs `gh repo fork Spinjitsudoom/shelf-plugins --org shelf-plugin-inbox --clone=false`. Turn on branch protection for `main` on the store (pull requests required, the "Check plugin" check required; the owner may merge).
- [ ] **Step 2: The owner creates the app** with `create-app.html` (one click), then installs it on `Spinjitsudoom/shelf-plugins` and `shelf-plugin-inbox/shelf-plugins` only. Claude converts the downloaded key to PKCS#8 (`openssl pkcs8 -topk8 -nocrypt`).
- [ ] **Step 3: Deploy.** `npx wrangler login` (the owner clicks Allow), `wrangler secret put` for the five secrets (`SESSION_KEY` from `openssl rand -hex 32`), `npx wrangler deploy`. Check: `curl https://…/tags` lists the starter tags; `curl -I https://…/login` is a 302 to github.com.
- [ ] **Step 4: Commit** `SETUP.md`, the manifest and the page in Shelf's `store/worker/`, and mirror them into the store repository.

## Part C: The website (this repo)

### Task 8: `plugins.html`: browse and queue

**Files:**
- Create: `plugins.html` (inline `<style>` and `<script>`, the project pages' tokens and nav pattern, SVG sprite)
- Create: `tools/plugins-page/test.json` (cdp.mjs steps) and `tools/plugins-page/fixtures/` (`index.json`, `queue.json`, `tags.json`)

**Interfaces:**
- Consumes: the store's `index.json` (Task 4 fields), Worker `/queue` and `/tags` (Task 6).
- Produces (constants at the top of the script, used by Task 9): `STORE_INDEX = 'https://raw.githubusercontent.com/Spinjitsudoom/shelf-plugins/main/index.json'`, `SERVICE = 'https://shelf-plugin-store.<subdomain>.workers.dev'`; overridable by `?fixtures=1`, which loads `tools/plugins-page/fixtures/*` instead (for tests only; harmless in production). Functions: `loadStore() -> Promise<Plugin[]>`, `drawBrowse()`, `openDetails(id)`, `loadQueue()`, `avatar(login, url)`.

Layout and content follow mockup v3 (path in the spec): hero; Browse (search over name, summary, creator and tags; the 8 most-used tags as chips plus "More tags"; cards; clicking a creator or a tag filters; details panel); Submit section (three steps, "turned down" rules, the Git path); In review (from `/queue`); footer. Use the real data only: no made-up plugins.

- [ ] **Step 1: Write `test.json`** that loads `plugins.html?fixtures=1` at 1366×900 and 390×844 and prints: the number of cards (fixture: 5), the chip labels, the count after clicking chip `sharing` (2), after clicking creator `marlow-dev` (1), the queue's statuses in order, `scrollWidth == innerWidth` at 390. And a second load with `fetch` failing for both URLs, printing the Browse and queue messages (Review Focus 4).
- [ ] **Step 2: Run** `node tools/loft-demo/cdp.mjs tools/plugins-page/test.json`; expect failure (no page).
- [ ] **Step 3: Build the page.**
- [ ] **Step 4: Run again; expected prints match; look at the screenshots** at both widths.
- [ ] **Step 5: Commit** `"Plugins page: browse the store and the review queue"`.

### Task 9: `plugins.html`: the submission form

**Files:**
- Modify: `plugins.html`
- Modify: `tools/plugins-page/test.json` (+ fixtures: a valid plugin folder `fixtures/plugin-ok/`, one with junk `fixtures/plugin-junk/` holding `.git/HEAD` and `__pycache__/x.pyc`, one with a 128×128 icon)

**Interfaces:**
- Consumes: `SERVICE` routes (Task 6), the same rules as `store/worker/src/rules.js`, **copied** into the page's script (the site has no build step; a comment names the source file to keep them in step).
- Produces: `openForm()`, `readFolder(files: File[])`, `tagPicker(el, initial: string[])`, `sendSubmission()`.

Behaviour: as mockup v3, with real sign-in (Sign in → `SERVICE/login`; on return read `#session`, `#login`, `#avatar`, store in `sessionStorage`, `history.replaceState` to clean the address bar; `#signin-error` shows in step 1), folder by drop or `webkitdirectory` picker (dotfiles and `__pycache__` ignored, Review Focus 2), browser checks, tag picker after the plugin is read (starts from its `plugin.toml` tags; suggestions from `/tags` with counts; Enter or comma adds a custom tag shown "new"; 1–5), store-card preview, notes, two statements, Send (files as base64 JSON). On 401: show "Your sign-in ran out: sign in again" and keep everything (save the dropped files in memory and tags/notes in `sessionStorage` before redirecting to sign in; restore after). Success: the "Sent for review" screen with the pull request's number and link; the queue reloads.

- [ ] **Step 1: Add tests to `test.json`** (with `window.fetch` stubbed by a step for `SERVICE` calls): reading `plugin-ok` gives all green and a preview; reading `plugin-junk` leaves out `.git` and `__pycache__` (prints the file count); the 128×128 icon gives the "at least 256×256" line and Send stays disabled; tags `"Last FM"`, `" Lyrics"`, `"lyrics"` → `last-fm`, `lyrics`; a sixth tag is refused; Send with a 401 stub keeps the folder and tags (print them after the simulated re-sign-in); Send with a 200 stub shows "Sent for review" and `#13`.
- [ ] **Step 2: Run, expect failures.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run, expect the prints; screenshots at both widths.**
- [ ] **Step 5: Commit** `"Plugins page: the submission form"`.

### Task 10: Wire it into the site, end-to-end test, go live (outward-facing)

**Files:**
- Modify: `shelf.html` (nav link "Plugins" before GitHub, in the mobile menu too; one Features line "Plugins: add new things to Shelf from the plugin store"), `sitemap.xml`, `tools/og/make.py` (a `plugins` entry), `og/plugins.jpg` (rendered), `CLAUDE.md` (pages table, a "Plugin store" section: the page, the Worker URL, where the rules live in three copies, the fixtures test)
- Modify: `plugins.html` meta (`og:image`, description, canonical)

- [ ] **Step 1: End to end, for real.** With the owner's account on the deployed page: sign in, send a test plugin (`zz-store-test`, a copy of the template with a new id), see the pull request in the store with the marker, the mention, the label and the check's report (sender, ownership, tags); send again with a changed note and see the same pull request update; see it in the page's queue as "Ready for review". Then close it and delete its inbox branch; `owners.json` and `index.json` are untouched.
- [ ] **Step 2: Ask the owner for the go-ahead, then push** Shelf's commits (Tasks 1–7) and this site's (`git pull` first, then `git push origin main`). Check the live page lists the 4 examples with images, tags and the OFFICIAL badge, and that `og/plugins.jpg` loads.
- [ ] **Step 3: Commit** `"Plugins page: link it from Shelf, sitemap, preview image, CLAUDE.md"` and push.
