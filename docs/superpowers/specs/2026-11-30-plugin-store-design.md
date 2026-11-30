# Shelf plugin store: the website page and on-page submissions

Agreed with the owner on 2026-11-30 from three mockups (store page v3, the submission flow, the
form). Builds on Shelf's plugin design (`shelf` repo, `docs/superpowers/specs/2026-11-29-plugins-design.md`,
"The store"), which already settled the store repository, the check and the publish step.

## Why

Shelf's next update brings plugins. The owner wants people to send in plugins **from a form on
the website**, have each one **reviewed and approved** by the owner, and only then see it
**published** in a plugin store on the site, where each plugin shows **who made it** and **an
image to identify it**.

## Goals

- `plugins.html` on the site: browse approved plugins (search, tags, image, creator,
  "what it uses", a details panel with install steps), a "Submit a plugin" section, and an
  "In review" list of open submissions with their status.
- A submission form on that page: sign in with GitHub, drop the plugin folder, see it checked
  in the browser and previewed as a store card, add notes for the reviewer, send.
- Every submission becomes a pull request on the store repository, where the existing
  automatic check runs and the owner reviews, approves (merges), asks for changes or closes,
  exactly as in the "What happens to a submission" mockup. Merging publishes it.
- The creator shown is the **GitHub account that sent it**, confirmed by GitHub sign-in, so
  nobody can list a plugin under someone else's name, including the owner's.
- Every plugin carries an image (`icon.png`), shown on the site.
- Plugins have **tags**. When submitting, developers pick from the tags already in use or
  create their own; people browsing filter by them. (Added by the owner mid-design.)
- Developers who use Git can still open a pull request directly; it goes through the same check
  and review.

## Non-goals

- Reviewing or approving from the website. Review stays on GitHub (email and phone
  notifications, line comments, diffs between versions).
- Accounts, passwords or storage of our own. GitHub is the identity; the store repository is
  the database.
- Ratings, reviews, download counts, screenshots beyond the one image.
- Paid plugins.

## Anti-goals (a failure even if it works)

- Anything published that the owner didn't approve, or published code that differs from what
  was approved (the store's existing rule: the zip is built from the merged source).
- Someone updating a plugin that isn't theirs.
- A submission's own code getting hold of a token or secret that can change the store.
- The form asking developers for broad access to their GitHub account.
- Spam filling the review queue.

## Constraints

- The site is static (GitHub Pages, plain HTML/CSS/JS, no build step). The page follows the
  site's look (`--pg-*` tokens, Inter, SVG icons only, never emoji) and works at phone width.
- The browser can't finish a GitHub sign-in or write to a repository on its own, so a small
  service is needed (below).
- Shelf servers already read `index.json` from `Spinjitsudoom/shelf-plugins` and only install
  listed versions whose SHA-256 matches. Nothing here changes that.

## Approaches considered

1. **Link out to GitHub's upload page.** No service to run, but developers leave the site, and
   attaching an image and a creator relies on them following instructions. Offered first;
   the owner wanted the form on the page.
2. **A form on the page with a small service behind it** (chosen). The service handles GitHub
   sign-in and turns each form into a pull request. Costs a free Cloudflare account and one
   small piece to keep running.
3. **A full backend** with our own accounts and review screens. Far more to build and run, for
   nothing the owner asked for.

## Design

### The pieces

| Piece | Where it lives | What it does |
|---|---|---|
| Store page | this site, `plugins.html` | Lists `index.json`, hosts the form, shows the queue |
| Submission service | Cloudflare Worker; code in `shelf-plugins/worker/` | GitHub sign-in, receives the form, opens/updates the pull request, serves the queue |
| GitHub App "Shelf Plugin Store" | the owner's GitHub account | Sign-in for developers (identity only), and the bot that opens pull requests |
| Store repository | `Spinjitsudoom/shelf-plugins` (seed in `shelf/store/`) | Reviewed sources, check on pull requests, publish on merge, `index.json`, zips, images |
| Inbox repository | `shelf-plugin-inbox/shelf-plugins`, a fork of the store in a free GitHub organisation the owner creates (GitHub doesn't let an account fork its own repository) | Holds submission branches, so submission pull requests come from a fork |
| Shelf | `shelf` repository | Plugin rules (image, tags), checker, guide, examples |

### Sign-in

"Sign in with GitHub" sends the developer to GitHub's authorize page for the GitHub App. The
app asks for **no permissions on the developer's account**: it only learns who they are
(login, picture). The service exchanges the code, reads the user, and sends the browser back
to `plugins.html` with a short-lived signed session (HMAC, 12 hours) in the URL fragment; the
page keeps it in `sessionStorage` and sends it with each request. (Cookies are third-party
from the site's point of view and get blocked, so no cookies.)

### Sending a submission

The page sends the plugin's files to the service with the session, the notes and the two
ticked statements. The service:

1. Checks the session, the size (at most 5 MB and 300 files in all), and that every path sits
   under one folder named after the plugin's id, with no `..`, absolute paths or links.
2. Reads `plugin.toml` (id, version) and checks ownership: a new id belongs to whoever sends
   it first; an existing id only accepts versions from its owner (`owners.json` in the store,
   below). Others get "This plugin id belongs to someone else."
3. Turns away a version already published, and limits each account to 3 open submissions.
4. With the app's bot identity, writes the files as one commit on a branch
   `<login>/<id>-<version>` in the inbox fork, then opens a pull request into the store
   titled "Add <name> <version>" or "Update <name> to <version>", or, if that developer
   already has an open one for the same id, **updates it** (so "send again" after a requested
   change lands in the same review). The body @mentions the developer (so GitHub emails them
   about comments and the outcome), carries their notes, and a hidden line
   `submitted-by: <login>` the check and publish steps read.
5. Returns the pull request's number and link, which the page shows ("Sent for review").

### The store repository changes

- **Pull requests from the inbox** run the existing check workflow. Because they come from a
  fork, GitHub gives them no secrets and a read-only token, so a plugin's tests can't touch
  the store. Direct pull requests from developers' own forks work the same way.
- **Who sent it:** for pull requests opened by the app's bot, the submitter is the
  `submitted-by` line (only the bot and the owner can write that body). Otherwise it's the
  pull request's author. The check adds a line to its report: "Sent by @login (owner of
  this id)" or fails with "this id belongs to @other".
- **`owners.json`** (`{"<id>": "<login>"}`) is written by the publish step on first publish
  and read by the service and the check. The owner can edit it by hand to transfer a plugin.
- **Publish** additionally copies `plugins/<id>/icon.png` to `icons/<id>-<version>.png`, and
  `index.json` gains per plugin: `author` (the GitHub login), `author_avatar`
  (`https://github.com/<login>.png`), `icon` (that version's image URL),
  `tags`, and `official: true` when the login is the owner's. `name`, `summary`, `what_it_uses` and the
  `versions` list stay as they are, so Shelf servers keep working unchanged.

### Plugin rules (in Shelf)

- `icon.png` is required: PNG, square, at least 256×256, at most 500 KB. Enforced by
  `shelf.plugins.check` (and so by the store's check), by the form in the browser, and by the
  service.
- `tags` in `plugin.toml`: a list of 1 to 5 tags, each lowercase letters, digits and dashes,
  at most 20 characters (`tags = ["lyrics", "last-fm"]`). Optional for Shelf itself; required
  by the store's check.
- The four example plugins get images and tags; the template and the developer guide explain
  both rules and point at the website's form as the way to submit.

### Tags

- **Tags already in use** = a starter list kept in the store (`tags.json`: `home`, `lyrics`,
  `covers`, `sharing`, `discord`, `last-fm`, `theme`, `playlists`, `autoplay`, `stats`) plus
  every tag on a published plugin. The service serves this list (`/tags`, with how many
  plugins use each).
- **In the form:** a tag picker after the plugin is dropped in. It starts with the tags from
  the plugin's `plugin.toml`; typing suggests tags already in use, and Enter on a new word
  makes a custom tag (shown as "new"). 1 to 5 tags. The service writes the chosen tags into
  `plugin.toml` in the commit, so the reviewed source, the zip and the listing all agree, and
  Git users get the same result by editing `plugin.toml` themselves.
- **Review:** the check's report lists the tags and marks new ones ("New tag: vinyl"), so the
  owner approves new tags along with the plugin and can ask for a rename. A custom tag only
  shows up for other people (in the picker and on the store) once a plugin carrying it is
  published, so unapproved submissions can't fill the list.
- **On the store page:** the most-used tags as filter chips (with a "More tags" list for the
  rest), tags on each card and in the details panel, and clicking a tag filters by it.
  Search also matches tags.

### The page

As in mockup v3 (kept at
`/tmp/claude-1000/-var-mnt-Drive-J-3ds-My-Projects-My-website/983fa5a9-f78f-47e7-9523-939a88b9ef26/scratchpad/.superpowers/brainstorm/1401757-1796030445/content/plugin-store-v3.html`):

- **Hero:** Shelf Plugins, Browse and Submit buttons.
- **Browse:** search, tag chips, cards with image, name, creator (picture, login, OFFICIAL
  for the owner's), version, summary, tags, badges, "what it uses". Clicking a creator filters to
  their plugins. The details panel has the large image, a creator box, install steps (Admin →
  Plugins), what it uses, settings it asks for, versions with dates, and a link to the
  reviewed source. Data comes from `index.json` on raw.githubusercontent.com; a failed load
  shows a plain message.
- **Submit:** the three steps, the "turned down" rules, the direct pull-request path for Git
  users, and the form (sign in, drop folder or pick it, in-browser checks with the same rules
  as the checker where a browser can tell, tag picker, store-card preview, notes, two
  statements, send).
  The browser checks are a convenience; the service and the store's check are the real gate.
- **In review:** open pull requests on the store, from the service's `/queue` (cached 2
  minutes, so the page doesn't hit GitHub's rate limit): image, name, version, sender, status
  (Checking, Check failed, Ready for review, Changes asked), age, link.
- Nav, footer, meta and link-preview image like the site's other pages; `sitemap.xml` entry;
  `tools/og/make.py` entry. A "Plugins" link on `shelf.html` (nav and a line in Features).

### Setup the owner does (with guided steps)

These need the owner's own logins, so they're done by the owner, with a step-by-step script:

1. Create a free Cloudflare account.
2. Create a free GitHub organisation for the inbox (`shelf-plugin-inbox`, or another free
   name). Create the GitHub App (one click, from a prepared app manifest) and install it on
   the store and the inbox fork only.
3. Put the app's id, private key, client secret and a session key into the Worker's secrets.

Claude creates the two repositories (with the owner's go-ahead at that step), deploys the
Worker once the account exists, and tests the whole path with a real submission.

## Decided by Claude (the owner can overturn any of these)

- **Cloudflare Workers** for the service: free at this scale, no server to look after.
- **One GitHub App** for both sign-in and the bot, asking developers for nothing but who they
  are, rather than an OAuth app that would need write access to all their public repositories.
- **Submission branches in a separate inbox fork**, so submitted code never runs with the
  store's own permissions.
- **First sender owns an id**, and only they can update it; `owners.json` is the record.
- **The creator shown is the GitHub login**; `author` in `plugin.toml` stays (Shelf needs it)
  but the store lists the login.
- **Limits:** 5 MB and 300 files per submission, 3 open submissions per account.
- **Tags replace fixed categories**, with the starter list above; 1 to 5 per plugin; new tags
  approved as part of the plugin's review and public only once published.
- **The owner's four example plugins** are added to the store directly (not through the form),
  with `owners.json` listing the owner for them.
- After sign-in, the session is removed from the address bar straight away.
- **Going live:** the page, store and form go live once everything works end to end, before
  the Shelf release with plugins, so developers can send plugins in time for it. The page
  says plugins need "the next Shelf update" until that release ships.

## Decided by the owner after the first draft

- **Images and tags show inside Shelf too** (2026-11-30): Admin → Plugins (the store list and
  installed plugins) and Settings → Plugins, on the web/desktop apps and the native Android
  app, show each plugin's image and tags next to its creator. Shelf keeps the image with the
  installed plugin (it's in the zip), and reads the store's `icon` and `tags` for plugins not
  yet installed. Shelf's Admin already shows "by <author>", which becomes the GitHub login.
- **The design is approved as written** (2026-11-30).

## Left to the builder

The Worker's exact endpoints and code, the app manifest, the exact check report wording,
the page's exact layout within the mockup, error wording, and test layout.
