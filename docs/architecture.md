# Architecture

How Dailies is put together: the runtime, the data it reads, the pipelines that produce that data and the releases,
and the decisions behind them. This is the [MVP-first proposal](proposals/mvp-first.md) trimmed to the design that
shipped; the proposal keeps the research citations, the alternatives that were weighed and the full roadmap. The JSON
files are specified in [`data-format.md`](data-format.md).

## Overview

Dailies is a GNOME app that lists daily guessing games ("-dles") and opens them. It is Python 3 with PyGObject,
GTK 4 and libadwaita, with the UI written in Blueprint and built with Meson, packaged as the Flatpak
`io.github.tim_van_oudheusden.Dailies` on `org.gnome.Platform//51`. It has no third-party Python dependencies at
runtime: HTTP is libsoup 3, JSON is the standard library, images are GTK.

The window is an `Adw.NavigationSplitView`: a sidebar (Favorites first, then this week's Popular and Trending shelves,
then ten fixed categories) beside a grid of game tiles, each with a star to pin it to Favorites. A game opens in a
built-in WebKitGTK page by default ([#9][issue-9]) or in the system browser through the OpenURI portal.

The data is two JSON files in this repository, `data/v1/games.json` (the catalog) and `data/v1/popularity.json` (the
weekly shelves). A snapshot ships inside the Flatpak so the app works offline from the first start; the app revalidates
it from GitHub with ETags. Games enter the catalog through a GitHub issue form; popularity is recomputed by a Monday
workflow. Both end in a pull request: the maintainer merges the catalog one, and the popularity one merges itself once
the required checks pass. Releases are `.flatpak` bundles for x86_64 and aarch64, built
when a `v*` tag is pushed.

| Layer | Choice |
|---|---|
| Language | Python ≥ 3.12 with PyGObject (3.58 in the GNOME 51 SDK) |
| UI | GTK 4.24 and libadwaita 1.10 (Meson floors), Blueprint 0.22 `.blp` files compiled to `.ui` at build time |
| Build | Meson ≥ 1.4 with a `profile` option: `release` builds the app ID, `development` builds `<id>.Devel` |
| Runtime | `org.gnome.Platform//51` and `org.gnome.Sdk//51`, no SDK extensions |
| HTTP | libsoup 3 (`Soup.Session`) through GObject introspection, conditional GET with `If-None-Match` |
| JSON | standard-library `json`; the app does a structural check, full JSON Schema validation happens in CI |
| Built-in browser | WebKitGTK 6.0, already in the Platform, imported lazily (`HAVE_WEBKIT` is false when it is missing) |
| External browser | `Gtk.UriLauncher` (OpenURI portal), falling back to `Gio.AppInfo.launch_default_for_uri_async` |
| Lint and tests | ruff (check and format), pytest with coverage, Meson tests for the desktop file, metainfo, schema and Blueprint |

## Runtime data flow

```mermaid
flowchart LR
  subgraph bundled["Bundled snapshot: /app/share/dailies/data/v1"]
    BG["games.json"]
    BP["popularity.json"]
  end
  subgraph remote["GitHub: Pages, then raw.githubusercontent.com"]
    RG["games.json"]
    RP["popularity.json"]
    RI["icons/&lt;id&gt;.png"]
  end
  subgraph cache["Cache: $XDG_CACHE_HOME/dailies/v1"]
    CG["games.json + .etag + .fetched"]
    CP["popularity.json + .etag + .fetched"]
    CI["icons/&lt;id&gt;.png + .etag + .fetched"]
  end
  remote --> F["data/fetcher.py<br/>libsoup 3, If-None-Match"]
  F --> cache
  bundled -.->|"first run or unreadable cache"| cache
  cache --> C["core/catalog.py<br/>parse, check, keep status"]
  cache --> P["core/popularity.py<br/>shelves and ranks"]
  C --> S["data/store.py<br/>Gio.ListStore of GameObject"]
  P --> S
  FAV["data/favorites.py<br/>GSettings key favorites"] --> S
  DONE["data/done_today.py<br/>GSettings key done-today"] --> S
  S --> FL["Gtk.FilterListModel<br/>ui/filters.py: section + search"]
  FL --> SO["Gtk.SortListModel<br/>search rank, then section order"]
  SO --> GV["Gtk.GridView<br/>GameTile per game"]
  GV -->|"request_icon"| IC["data/icons.py<br/>glycin, sandboxed"]
  IC --> CI
  IC -.->|"tile shown, icon a week old"| RI
  GV -->|"activate"| OP["ui/opener.py<br/>in-app, external or custom"]
  OP --> WK["ui/browser_page.py<br/>WebKit.WebView"]
  OP --> UL["Gtk.UriLauncher<br/>OpenURI portal"]
```

### Modules

The package splits into `core/` (pure Python, never imports `gi`), `data/` (thin wrappers over GLib, GIO and libsoup)
and `ui/` (GTK and libadwaita). Catalog parsing, popularity maths and search therefore run under plain pytest on any
machine, and the coverage floors apply to `dailies/core` and `scripts/` only.

| Module | Uses `gi` | Responsibility |
|---|---|---|
| `core/models.py` | no | Frozen `Game` dataclass; `Category` enum (ten ids, display names, glyph names); `Difficulty` enum. An unknown category maps to `trivia` so a newer catalog never crashes an older app |
| `core/catalog.py` | no | `parse(bytes) -> Catalog`: structural check (`schema_version == 1`, required keys, tolerant enums); hides entries whose `status` is not `active` but keeps them so favourites still resolve |
| `core/popularity.py` | no | `parse(bytes) -> Popularity` (week, `valid_until`, `popular`, `trending`), `rank_of(id)`, `is_stale(now)` |
| `core/_fields.py` | no | `Fields`, the structural check `catalog.parse`, `popularity.parse` and `favorites_file.parse` share: presence and JSON type of each key, errors that name the key's path and raise the parser's own error class; `SCHEMA_VERSION` (1) |
| `core/search.py` | no | Ranked, case- and accent-folded matching over name, description, tags and category label: name prefix > word starts ("t m c" for The Mini Crossword) > name substring > other fields > one typo from six letters, two from nine; whether a new query narrows or widens the matches (a query that may match with a typo always re-tests every game) |
| `core/sections.py` | no | The sidebar's section ids (Favorites, Popular, Trending, then the category ids), which categories have active games, the section to restore, the "as of" date of stale shelves; what each section holds, the sort keys (shelf rank, favourite order, name, or the `sort-mode` override, including "not done first"), the moves a favourite can make there, the empty-state page, the tiles' colour classes |
| `core/languages.py` | no | The "Show games in other languages" filter: the primary language subtag of a locale name or tag, the system's languages (English for the C locale), and whether a game is shown with `show-other-languages` off |
| `core/done_today.py` | no | The "Done today" marks (game id → local `YYYY-MM-DD`): `is_done`, `prune` (only today's marks are kept), `toggle`, `mark`, the seconds until local midnight, and `AUTO_MARK_SECONDS` (60) for the automatic mode |
| `core/reorder.py` | no | Reordering favourites: `moved()` (an id to an index), the destination of Move Up, Move Down and Move to Top (`None` when impossible) and of a drop before or after another favourite |
| `core/cache.py` | no | The cache directory (`<name>.json`, `.etag`, `.fetched`, atomic writes) and the decisions of one refresh: skip while younger than the maximum age, `If-None-Match`, fall-through order of the data URLs, `Retry-After` backoff, validate before writing; the stale-banner rule |
| `core/icons.py` | no | The icon cache (`icons/<name>.png`, `.etag`, `.fetched`, atomic writes; `prune` keeps only the icons the catalog names) and the decisions of one icon fetch: none on a metered network, none while younger than a week, `If-None-Match`, fall-through order of the data URLs, only a PNG of at most 256 KiB replaces the cached one |
| `core/favorites_file.py` | no | The favourites export file (see [Exporting favourites](#exporting-favourites)): `dump`, `parse` (raises `FavoritesFileError` on anything but a valid version-1 file) and `combine` for Merge and Replace |
| `core/opening.py` | no | How a game opens (see [Opening games](#opening-games)): `OpenMode`, a game's `open-mode-override`, whether the built-in browser can show a game, `resolve` against what the installation can do, the modes Preferences and the Open With menu offer, host access from the probe's D-Bus error, the custom command's argv (never a shell), the toast and "Open Here" after an open, the first-run banner |
| `core/web.py` | no | The built-in browser's decisions that need no WebKit: `SessionIsolation` and each game's session directory, the `Game` settings path, catalog ids as safe path elements, the cookie, hardware-acceleration and user-agent policies, the host the header shows, which URIs are web links, which website data belongs to a site |
| `data/fetcher.py` | Soup, Gio, GLib | Thin asynchronous libsoup 3 shell over `core/cache.py`: one `Soup.Session` with `User-Agent: Dailies/<version> (+https://github.com/Tim-van-Oudheusden/Dailies)` sends the requests a refresh asks for, one at a time, and never retries in a loop; its `icons` uses the same session and data URLs |
| `data/icons.py` | Soup, Gly, Gdk | `Icons`: `load(GameObject)` sets the game's icon from the cache, then fetches it at low priority once per run when `core/icons.py` asks for it; `decode()` turns a PNG into a `Gdk.Texture` with glycin in its sandbox; `forget()` clears the icons the catalog dropped |
| `data/favorites.py` | Gio, GLib | Wraps the `favorites` string-array key: `is_favorite`, `toggle`, `add`, `move` (one key write per move), `order` (as the user arranged it; a new favourite goes last), `set_order`, `import_ids`; emits `changed(id)`. `export` and `read_export` write and read the export file with Gio's asynchronous file I/O |
| `data/done_today.py` | Gio, GLib | Wraps the `done-today` key: `is_done`, `toggle`, `mark`, `refresh()`; prunes earlier days at startup and at local midnight (a GLib timeout, re-armed each day); emits `changed(id)` |
| `data/store.py` | Gio | Owns the `Gio.ListStore` of `GameObject`; applies catalog, popularity, favourites and the done-today marks; uses the cached copy of each data file unless the bundled one has a later `generated_at`; `reload()` diffs by id so the grid keeps its scroll position |
| `ui/game_object.py` | GObject | `GameObject` with `game`, `name`, `category-label`, `difficulty-label`, `caption`, `description` (the caption and whether it is unavailable or done, for screen readers), `available`, `favorite`, `popular-rank`, `trending-rank` and `done` properties for Blueprint bindings and filters, `icon` (a `Gdk.Texture`, or None) with `request_icon()`, and `in-favorites`, `can-move-up` and `can-move-down`, which the window sets for the tile's menu and drag-and-drop |
| `ui/filters.py` | Gtk | `SectionFilter` (Favorites, Popular, Trending or a category) and `SearchFilter`, combined in a `Gtk.EveryFilter`; `SectionSorter` orders shelves by rank, Favorites by favourite order, categories by name; `SearchSorter`, first in a `Gtk.MultiSorter`, puts the best matches first while a query is active and leaves the section order otherwise |
| `ui/tile.py` | Gtk, Adw | `GameTile`: a `.card` button (tinted category glyph, or the game's icon on that tint with the glyph as a corner badge unless `show-category-badge` is off; name, category, difficulty pill, a "Done today" badge on a dimmed card; screen readers hear "Name, Category · Difficulty") with an overlaid star toggle, never a button inside a button; `game_menu()` builds the tile's context menu (right click, long press, Shift+F10 or Menu), whose **Open With** and **Isolated Session** items set the game's own `Game` settings; in Favorites, the drag source and drop target that reorder favourites |
| `ui/library.py` | GLib | The library's translated texts: category and difficulty names, tile captions, the This Week subtitle, the stale banner |
| `window.py` | Adw | Window, sidebar, grid, search bar, empty states, toasts; `open_game()` is the one way a game is opened |
| `ui/browser_page.py` | WebKit | The in-app browser page; only imported when `HAVE_WEBKIT` |
| `ui/opener.py` | Gtk, Gio | Turns the `open-mode` setting into an action (see [Opening games](#opening-games)) |
| `ui/preferences.py` | Adw | `Adw.PreferencesDialog`: open mode, website data, the category badge, catalog options |
| `ui/favorites_transfer.py` | Gtk, Adw | Export Favorites… and Import Favorites… (`app.export-favorites`, `app.import-favorites`): `Gtk.FileDialog`, the Merge/Replace `Adw.AlertDialog` and the result toasts |
| `application.py` | Adw | `Adw.Application`, its actions and accelerators, the `.devel` style in the Devel build, the About dialog read from the metainfo |
| `config.py.in` | none | `APP_ID`, `VERSION`, `PROFILE`, `PKGDATADIR`, `DATA_URLS`, `LOCALEDIR`, filled in by Meson |

### Startup sequence

1. `Store.load_initial()` reads `$XDG_CACHE_HOME/dailies/v1/games.json`. If it is missing, does not parse or is older
   than the bundled `PKGDATADIR/data/v1/games.json`, the bundled file is copied into the cache first. The same happens
   for `popularity.json`. The grid is filled before the window is shown; the files are tens of kilobytes, so there is
   no spinner.
2. After the window maps, `Fetcher.refresh_all()` runs asynchronously. For each file whose last fetch is older than its
   maximum age (catalog 6 h, popularity 24 h) it sends a conditional GET. A `304` only updates the fetch time; a `200`
   is parsed, written with its ETag and fetch time, and followed by `Store.reload()`; any failure is logged and the old
   data stays. On a metered connection (`Gio.NetworkMonitor`) the refresh is skipped.
3. An `Adw.Banner` reading "Showing the game list from *date*" appears only when the last successful fetch is older
   than 14 days and the machine is online, so a fresh install without network stays quiet. Popular and Trending carry
   the subtitle "Week 2026-W42", or "Week 2026-W42 (as of *date*)" once `valid_until` has passed; the shelves are shown
   either way.
4. **Refresh Game List** (primary menu, Ctrl+R in the library) forces a revalidation and reports the result in a toast.
5. A tile that shows a game asks for its icon (`GameObject.request_icon()`). `Icons` puts the cached PNG on the tile as
   soon as glycin has decoded it, and asks the data URLs for `icons/<id>.png` when the cached copy is missing or a week
   old, at most once per icon and run and never on a metered connection. Until then, and for good when there is no
   icon, the tile shows its category glyph; the square has the same size either way.

### Caching and offline behaviour

| Item | Location | Policy |
|---|---|---|
| Catalog and popularity | `$XDG_CACHE_HOME/dailies/v1/`, inside the Flatpak `~/.var/app/<id>/cache/dailies/v1/` | Seeded from the bundled snapshot; conditional GET every 6 h (catalog) and 24 h (popularity); the last good copy is kept on any failure; fully usable offline |
| Website data of the built-in browser | `$XDG_DATA_HOME/dailies/web/shared/` (or `web/games/<id>/` per game) and the matching cache directories | Persistent `WebKit.NetworkSession` per session directory with its own SQLite cookie file (`cookies.sqlite`), so logins and streaks survive a restart; cleared from Preferences (every session, also ones not opened since the app started), or on exit when enabled |
| Favourites, done-today marks, preferences, window state | GSettings | Stored by GLib; inside the Flatpak in `~/.var/app/<id>/config/glib-2.0/settings/keyfile`; nothing leaves the device |
| Game icons | `$XDG_CACHE_HOME/dailies/v1/icons/` | Fetched from the data URLs only for the games on screen; revalidated with `If-None-Match` after a week, never on a metered connection; a PNG that does not decode is deleted; every catalog reload deletes the icons it no longer names (takedowns). Without an icon, the category glyph bundled in the GResource |

### Settings

GSettings schema `io.github.tim_van_oudheusden.Dailies` (the Devel build gets its own ID and path):

| Key | Type | Default | Meaning |
|---|---|---|---|
| `favorites` | `as` | `[]` | Favourite game ids in display order |
| `open-mode` | enum `in-app`, `external`, `custom` | `in-app` ([#9][issue-9]) | How a game opens |
| `external-browser-command` | `s` | `''` | Host command for `custom`; inert unless the user granted host access |
| `clear-web-data-on-exit` | `b` | `false` | Clear the built-in browser's website data when the app quits |
| `sort-mode` | enum `default`, `name`, `difficulty`, `not-done` | `default` | `default` is shelf rank, favourite order or name, depending on the section; `not-done` is the default order with the games done today last |
| `show-other-languages` | `b` | `true` | Show games whose language differs from the system locale |
| `show-category-badge` | `b` | `true` | Show the category glyph as a badge on the corner of a game's own icon ([#195][issue-195]); a game without an icon always shows the glyph in its square |
| `done-today` | `a{ss}` | `{}` | Game id → local date (`YYYY-MM-DD`) it was marked as done; only today's marks count, the others are pruned at startup and at midnight |
| `auto-done-today` | `b` | `false` | Mark a game as done once it has been open in the built-in browser for 60 seconds |
| `session-isolation` | enum `shared`, `per-game` | `shared` | `shared`: one session for all games (v0.1); `per-game`: a session per game in `web/games/<id>`. Switching moves no data, so games need to sign in again |
| `cookie-policy` | enum `always`, `never`, `no-third-party` | `always` | `WebKit.CookieAcceptPolicy` of every session; `always` keeps third-party log-in flows working |
| `itp-enabled` | `b` | `false` | Intelligent Tracking Prevention; while on, WebKit ignores `no-third-party` |
| `hardware-acceleration` | enum `always`, `never` | `always` | `always` leaves WebKit's own choice (on where the system supports it); `never` forces `HardwareAccelerationPolicy.NEVER` |
| `user-agent` | `s` | `''` | Compatibility fixes only; empty keeps WebKit's user agent with `Dailies/<version>` appended. Never set by default |
| `developer-extras` | `b` | `false` | The Web Inspector (Inspect Element in the page's context menu) |

A `State` child schema keeps `width`, `height`, `is-maximized`, `last-section` and `first-run-banner-dismissed`. The
relocatable `Game` schema lives at `<schema path>/games/<id>/` for each catalog id (`core/web.py: game_settings_path`):
`open-mode-override` (`s`, `''`: an `open-mode` nick that replaces it for this game; empty or unknown uses
`open-mode`) and `isolated-session` (`b`, `false`: a session of its own for this game even while games share one).
Each game's tile menu sets them (see [Per-game opening](#per-game-opening)); `gsettings` works too, inside the Flatpak
with `flatpak run --command=gsettings <app id> set
<app id>.Game:/io/github/tim_van_oudheusden/Dailies/games/wordle/ isolated-session true`. New keys are additive and
need no migration.

### Exporting favourites

The primary menu's **Export Favorites…** writes the favourites, in display order, to a file the user picks:

```json
{
  "schema_version": 1,
  "favorites": [
    "worldle",
    "connections"
  ]
}
```

UTF-8, 2-space indented. Both file choosers are `Gtk.FileDialog`, which goes through the FileChooser portal inside
the Flatpak, so no `--filesystem` permission is needed. **Import Favorites…** checks the whole file first: malformed
JSON, another `schema_version`, a `favorites` that is not a list, an id that is not a non-empty string, or an id listed
twice shows "This file is not a Dailies favorites export" and changes nothing. With favourites already set, an
`Adw.AlertDialog` offers **Merge** (the default: keep the current order and append the file's ids not among them) or
**Replace** (take the file's list); then a toast says "Imported N favorites". Ids the catalog does not know are kept
and resolve once the catalog has them.

### Window

`Adw.ApplicationWindow` → `Adw.ToastOverlay` → `Adw.NavigationView` with a `library` page (the split view) and a
`browser` page pushed when a game opens in-app. A popped browser page keeps its tag until its slide-out ends, so a game
opened before then removes it first (cutting the animation short) and pushes a fresh page. The sidebar is an
`Adw.Sidebar`; below 500 sp the split view collapses. The content is an `Adw.ToolbarView` with sort and search buttons,
a `Gtk.SearchBar` (Ctrl+F) and a stack of the grid and `Adw.StatusPage` empty states. Every user-facing string goes
through gettext; the widgets are current libadwaita API only.

Toasts follow one policy: sentence case without a trailing period, the default 5 s timeout, and **Undo** for every
reversible action (removing a favourite puts it back where it was). Irreversible actions say so without a button
("Website data cleared"), and say when they failed ("Could not clear website data"): a toast never claims success the
app did not get. A game or a script pop-up that opens in the default browser shows "Opened in your browser",
with **Open Here** to load it in the built-in browser when WebKit is available (`core/opening.py: notice`,
`offers_open_here`). Leaving the library for the browser page dismisses all toasts (`dismiss_all`), so an undo for the
library does not linger over a game.

**Done today** ([#76][issue-76]) marks the games the user has played today, by the local calendar day, and never
leaves the device. A game is marked from its tile's menu (right click, long press, Shift+F10 or Menu on the focused
tile: **Mark as Done Today** / **Mark as Not Done**), from the built-in browser's page menu (a **Mark as Done Today**
check for the game shown) or, with the off-by-default **Mark games as done automatically** preference
(`auto-done-today`), once the game has stayed open in the built-in browser for 60 seconds (`AUTO_MARK_SECONDS`: a quick
look or a misclick doesn't count, the quickest dailies take longer). A marked tile shows a "Done today" check badge on a
dimmed card, and screen readers hear "…, done today". The **Not Done First** sort keeps the section's order with the
done games last. The marks expire at local midnight: `data/done_today.py` sets a GLib timeout for the next midnight,
and because that timer runs on the monotonic clock (it stops during a suspend, and ignores clock and time-zone
changes) the window also re-checks the day whenever it becomes active. The tile menu is built by one function,
`ui/tile.py: game_menu()`, one section per concern: done today, then how the game opens
([Per-game opening](#per-game-opening)), then in Favorites the moves and the removal.

In Favorites the tile menu also holds **Move Up**, **Move Down**, **Move to Top** (disabled when the move is
impossible) and **Remove from Favorites**; Ctrl+Up and Ctrl+Down move the focused favourite, and the focus stays on it
after a move. A favourite can also be dragged onto another: dropped on the first half of a tile it goes before it, on
the second half after it, and an accent bar on that side shows where. Every move rewrites the `favorites` key once.
Moves are only offered while Favorites shows its own order: sorted by name, difficulty or not done first, the menu's
moves are disabled and nothing can be dragged.

## Opening games

The brief's order of preference is "configured browser, then built-in browser, then external browser". Inside a Flatpak
a *specific* host browser can only be started with `--talk-name=org.freedesktop.Flatpak`, which Flatpak documents as a
sandbox escape. Dailies therefore maps the brief onto what the sandbox allows without that permission, and leaves the
escape to the user.

```text
mode = game["open-mode-override"] or settings["open-mode"]
if mode == custom and host access granted and command != "":
    flatpak-spawn --host -- <argv…> <url>    # only after the user ran `flatpak override --talk-name=...`
elif mode in (in-app, custom) and HAVE_WEBKIT and not game.external_only:
    push BrowserPage(url)                    # built-in browser
else:
    Gtk.UriLauncher(url).launch(window)      # OpenURI portal, host default browser
    on error: Gio.AppInfo.launch_default_for_uri_async(url)
```

A catalog entry with `external_only: true` (the site asked not to be embedded, e.g. Mapcade in [#469][issue-469]) opens
as if WebKit were missing (`core/opening.py: built_in_browser`): in the default browser, or with the custom command
when that runs; its tile menu offers neither **Built-in Browser** nor **Isolated Session**, and its toast no
**Open Here**.

- Host access is probed once per session, the first time the custom mode, Preferences or a tile menu needs it
  (`ui/opener.py`): a call to `org.freedesktop.Flatpak.Development.HostCommand` on the session bus with no arguments,
  which can never run anything. Observed with Flatpak 1.18.4: without the override the sandbox's D-Bus proxy answers
  `org.freedesktop.DBus.Error.ServiceUnknown`; with it `flatpak-session-helper` answers
  `org.freedesktop.DBus.Error.InvalidArgs` (`Type of message, “()”, does not match expected type
  “(ayaaya{uh}a{ss}u)”`). Only `InvalidArgs` counts as granted (`core/opening.py: host_access_granted`); every other
  outcome, `AccessDenied` included, means not granted.
- Outside Flatpak (no `/.flatpak-info`) the custom command is always available and runs directly through
  `Gio.Subprocess`. The command is split with `GLib.shell_parse_argv` and the URL appended as one more argv element
  (`core/opening.py: custom_command_argv`); no shell runs, so `;`, `$()`, backticks and spaces in a URL stay literal.
  A command that does not parse or start falls back like an unavailable one, and the toast "Custom command
  unavailable — opened in …" says so once per session.
- **Custom command** is hidden in Preferences until access is detected, and **Built-in browser** is hidden when WebKit
  is missing; while **Custom command** is chosen a monospace **Command** entry row (applied with its apply button)
  shows. [`CONTRIBUTING.md`](../CONTRIBUTING.md#custom-browser-command) and the
  [README](../README.md#custom-browser-command) have the `flatpak override` lines.
- While games open in-app, the library shows a first-run `Adw.Banner` ("Games open inside Dailies…") with a
  **Preferences** button; pressing it, or opening a game in-app, dismisses it for good (`first-run-banner-dismissed`).
- WebKit is imported the first time a game opens, Preferences or a tile menu needs to know, never at startup.
- Every in-app page has **Open in Browser** (Ctrl+Shift+O) and **Copy Link** in its menu.
- The built-in page is an `Adw.NavigationPage` with back, forward, reload and a title showing the page title and host.
  By default one `WebKit.NetworkSession` is shared by all games (sibling games share a login). With
  `session-isolation` `per-game`, or a game's `isolated-session`, the game gets
  `WebKit.NetworkSession.new(<data>/web/games/<id>, <cache>/web/games/<id>)` instead (`core/web.py: session_dir`;
  ids that are not catalog ids share), made once per run and cached by directory. Opening a game whose session
  differs from the shown page's replaces that page at once (`AdwNavigationView.replace`), and a page popped a moment
  ago that still slides out is removed before a new one is pushed, so two pages never hold the `browser` tag; a pop-up
  brought back with **Open Here** loads in the shown page's session. Every session stores its cookies persistently in
  its own `cookies.sqlite` and follows `cookie-policy` and `itp-enabled` live. The open page follows
  `hardware-acceleration`, `user-agent` and `developer-extras` live too; a new user agent reloads it, because a loaded
  page keeps the one it was loaded with. TLS errors fail; downloads are cancelled and handed to the external
  browser; permission requests are denied; WebRTC and `data:` top-level navigation are off; `target="_blank"` links
  load in the same view, while script pop-ups (`window.open`) and unsupported file types go to the external browser.
  There are no injected scripts or styles, no ad blocking and no user-agent spoofing: `user-agent` is empty unless the
  user sets it for a compatibility fix. One `WebView` lives at a time, in a `WebKit.WebContext` of its own; when its
  page is popped the view is closed and dropped with its context, which ends its web processes (the network sessions
  stay). A `beforeunload` handler cannot keep a closing view alive: its confirmation is answered "leave", since Back
  already chose to leave and a popped page has nowhere to ask. A site that closes itself (`window.close()`) pops its
  page, back to the library, like a closed browser tab. Ctrl+R reloads while the page is shown and refreshes the game
  list on the library. Ctrl+F (search), Ctrl+D (favourite) and Shift+F10 or Menu (tile menu) act on the library only,
  so the web page gets them while it is shown.
- Preferences → Built-in browser has a **Privacy and compatibility** expander row with the six browser keys; the
  website-data row says that switching moves no data and games will need to sign in again. **Clear website data…**
  clears every session: the shared one and every `web/games/<id>` directory on disk, opened in this run or not.

### Per-game opening

Every tile menu (right click, long press, Shift+F10 or Menu on the focused tile) has an **Open With** submenu and,
when WebKit is available, an **Isolated Session** check; both write the game's relocatable `Game` settings and are
read again each time the menu pops up (`ui/tile.py: GameTile`).

- **Open With** is a group of radio items for `open-mode-override`: **Default** (empty: follow `open-mode`), then
  **Built-in Browser**, **Default Browser** and **Custom Command**, each only where Preferences offers it
  (`core/opening.py: game_choices`). An override this installation cannot do shows as what the game actually does,
  and choosing that item keeps the override, as Preferences does for `open-mode` (`shown_game_choice`).
- **Isolated Session** toggles `isolated-session`. While `session-isolation` is `per-game` every game already has a
  session of its own, so the check is on and disabled (`core/web.py: isolated_session_toggle`). The next page opened
  for the game uses the new session.
- The menu is a `Gtk.PopoverMenu` built from a `Gio.Menu`: arrow keys move through it, Right or Enter opens
  **Open With**, Left or Escape goes back, and screen readers hear the items as radio and check menu items with their
  state. Every item has a mnemonic.

## Data and release pipelines

```mermaid
flowchart TD
  subgraph submit["Game submissions"]
    FORM["Add a game issue form<br/>new-game.yml"] --> A["Stage A<br/>game-submission-check.yml<br/>validate, comment, label"]
    A -->|"maintainer adds approved"| B["Stage B<br/>game-submission-approve.yml<br/>re-validate, add entry"]
    B --> PR1["PR: data(games): add a game<br/>Closes the issue"]
  end
  subgraph weekly["Weekly popularity"]
    CRON["Monday 04:17 UTC<br/>popularity.yml"] --> COLLECT["Collect Tranco ranks"]
    COLLECT --> COMPUTE["Compute shelves<br/>deterministic Python"]
    COMPUTE -.->|"schedule or narrate: true"| REPORT["Claude writes<br/>docs/popularity/WEEK.md<br/>report_guard.py checks"]
    COMPUTE --> PR2["PR: data(popularity): week WEEK"]
    REPORT --> PR2
  end
  PR1 -->|"human merge"| MAIN["main"]
  PR2 -->|"merges itself"| MAIN
  MAIN -->|"push touching data/v1/**"| PAGES["pages.yml<br/>GitHub Pages: /Dailies/v1/"]
  PAGES --> APP["Dailies fetcher"]
  subgraph release["Releases"]
    TAG["git push tag vX.Y.Z"] --> REL["release.yml<br/>verify, build x86_64 and aarch64, publish"]
    REL --> ASSETS["GitHub Release<br/>Dailies-x86_64.flatpak, Dailies-aarch64.flatpak,<br/>Dailies-flatpark.tar.xz, SHA256SUMS"]
    ASSETS -.->|"resolve-update.sh, twice a day"| FP["FlatPark<br/>re-pins Dailies-flatpark.tar.xz,<br/>users get it with flatpak update"]
  end
```

**Game submissions.** Issues from the **Add a game** form go through two workflows. Stage A
(`game-submission-check.yml`) runs on `issues: opened/edited` with a read-only contents token, passes form values to
the validator only through `env:`, and checks: https only, the host resolves to a public address, the URL answers
within 10 s and five redirects, the final registrable domain equals the submitted one, no blocklisted title, no
duplicate URL, id or alias, and the candidate entry passes the schema. Stage B (`game-submission-approve.yml`) runs
when an owner, member or collaborator adds `approved`; anyone else adding the label starts nothing. It validates again
rather than trusting stage A (the issue may have been edited since); an invalid submission gets a comment and no pull
request. Otherwise `scripts/add_game.py` inserts the entry sorted by id, bumps `generated_at` and keeps the file's
formatting, so the diff is the new entry plus that one line; `scripts/icons/fetch_icon.py --id <slug>` then fetches the
game's icon (see **Game icons** below); the whole catalog is checked with `check-jsonschema` and `pytest tests/data`,
and `data/add-<slug>` becomes a pull request `data(games): add <name>` that closes the issue.
Stage B's `add` job, which reads the issue and fetches the icon, holds no write token; its `pull-request` job applies
the change on a fresh runner, where `scripts/catalog_guard.py`, copied before the patch is applied, fails it unless
only the catalog and its icons changed, as regular files (#314). It then opens the pull request with the repository's
bot GitHub App token (#79), so the required checks run on it, and the maintainer reviews and merges it.
A weekly link check (Sundays, in the nightly compliance workflow) opens one issue listing broken entries, and a
`data/link-status` pull request with the `status` change once a game failed the same check two weeks in a row (or
passed again two weeks in a row, or was hijacked to a gambling page), never a deletion; it is opened with the same
token and the maintainer merges it.

**Popularity.** Numbers are computed by deterministic Python; a language model may only write prose. The main source
is the Tranco rank of each game's registrable domain, smoothed over seven days and log-scaled; every game on a
domain gets its full score, and a shelf holds at most two games of one domain, picked in the order of
`data/v1/domain_weights.json`. `popular` holds the top `max(5, min(12, 10 % of active games))`; `trending` holds rising
games outside the top five, topped up with the newest games (`reason: "new"`) so the shelf is never empty. If Tranco
fails for more than 20 % of domains the job fails and the old file stays. Wikipedia pageviews, Hacker News story
counts and Cloudflare Radar buckets are optional collector flags, off by default ([#78][issue-78]); the weekly workflow
turns on Wikipedia for the games with an article ([#103][issue-103]); since [#136][issue-136] (`method_version: 4`)
an article can raise a game's score but never lower it, see
[`data-format.md`](data-format.md#how-method_version-4-is-computed).

**Game icons.** `scripts/icons/fetch_icon.py` ([#77][issue-77]) downloads each game's icon (web-app manifest,
`apple-touch-icon`, `<link rel="icon">`, `/favicon.ico`, then Google's and DuckDuckGo's favicon services), normalises
it with Pillow to a 64×64 PNG in `data/v1/icons/<id>.png` and records `icon` and `icon_source` in the entry. Every
request goes through `scripts/lib/urlcheck.py`, so only public https addresses are fetched. Ids in
`scripts/data/icon-takedowns.txt` are never fetched and their icon is deleted. The icons reach Pages with the rest of
`data/v1/` and are never installed with the app ([`data-format.md`](data-format.md#icons)).

**Publishing.** `pages.yml` publishes `data/v1/` (schemas included) and `docs/popularity/` to GitHub Pages at
`https://tim-van-oudheusden.github.io/Dailies/v1/` on every push to `main` that touches them, and after every merge by
the merge queue. The app tries that URL first and falls back to `raw.githubusercontent.com` on a server error, a 429 or
a network failure.

**Weekly report.** In the `publish` job of `popularity.yml`, `anthropics/claude-code-action` writes
`docs/popularity/<week>.md` from `summary.json` and `popularity.json`; it may write that one file and nothing else.
`scripts/popularity/report_guard.py` then fails the job unless `git status` shows only that report and a
`popularity.json` byte-identical to the `compute` artifact. The `pull-request` job, on a fresh runner without the
model, takes the shelves from the `compute` artifact and only the report file from `publish`, runs the guard again,
which sets `report` to `../popularity/<week>.md`, and opens the pull request with the bot GitHub App token. It merges
itself once the required checks pass (#79). The report step has `continue-on-error`, so a failed report still leaves
the numbers-only pull request ([`docs/popularity/`](popularity/README.md),
[`SECURITY-AI.md`](security/SECURITY-AI.md#the-popularity-report)).

**Releases.** See [Releasing in `CONTRIBUTING.md`](../CONTRIBUTING.md#releasing). The tag, `version:` in `meson.build`
and the newest metainfo `<release>` must agree, which the `verify` job checks before anything is built. Bundles do not
update themselves; [FlatPark](https://flatpark.org/apps/io.github.tim_van_oudheusden.Dailies/) installs do. Its package
(`registry/io.github.tim_van_oudheusden.Dailies/` in `flatpark/flatpark`) checks the latest GitHub Release twice a
day, pins its `Dailies-flatpark.tar.xz` as extra-data and publishes, so a FlatPark install gets each release through
`flatpak update` with no change in this repository. A Flathub submission is the owner's to write (#207).

## Decisions

**Decision:** Python with PyGObject, not Rust or C. Why: the UI reference the owner named (Cartridges) is
Python, Blueprint and Meson; a launcher has no CPU-bound work; the data scripts are Python too, so app, tooling and
pipelines share one language. Rust adds compile times and binding crates to bump for no gain here; C (as in Bazaar) is
far more code for the same launcher. The fallback trigger to Rust is a measured cold start above about one second in
the Flatpak on a modern laptop (see [Measurements](#measurements)).

**Decision:** zero third-party Python dependencies at runtime. Why: libsoup, GLib, GTK and the standard library already
cover HTTP, JSON, settings and images. No pip module in the Flatpak means no `flatpak-pip-generator`, no generated
requirements module to keep current and a smaller supply chain. Tools only CI needs (`check-jsonschema` and the like)
live in `scripts/requirements.txt`, pinned with hashes; the app itself does a structural check instead of full JSON
Schema validation.

**Decision:** one JSON catalog file, not one YAML file per game. Why: an entry takes about 700 bytes, so a few hundred
entries make a single `games.json` of under 200 KB (`tests/data/test_catalog_file.py` enforces the limit), which is one
HTTP round trip and one ETag; per-game files would add a second format and
a build step that concatenates them, for nothing a solo maintainer needs. Per-entry history lives inside the entry
(`history[]`) instead.

**Decision:** favourites live in GSettings (`favorites`, a string array), not in a JSON file. Why: the list is small,
needs no schema versioning, is stored by GLib in the app's sandboxed config directory and survives reinstalls, and
Cartridges shows collections in GSettings work well. Export and import can come later as a menu action writing JSON.

**Decision:** favourites are reordered in the `Gtk.GridView`, not in a `Gtk.FlowBox` ([#75][issue-75]). Why: each tile
carries its own `Gtk.DragSource` (the game id as a string) and `Gtk.DropTarget` (`str`, move), and a drop only rewrites
the `favorites` key; the section sorter re-sorts the model, so no widget is moved by hand and recycled tiles need no
bookkeeping. What a tile may do comes from `GameObject` properties the window keeps current (`in-favorites`,
`can-move-up`, `can-move-down`), since a tile does not know the section or the sort mode. A `FlowBox` would have made
`insert()` at an index trivial but meant a second grid with its own filtering, sorting and keyboard navigation.

**Decision:** games open in the built-in browser by default (`open-mode` `in-app`, [#9][issue-9]). Why: the built-in
browser is what sets Dailies apart from a bookmarks folder, and a shared session keeps logins and streaks across sibling
games. **Default browser** is one setting away, a first-run banner says so, and every in-app page has **Open in
Browser**. The rejected alternative was `external` by default, on publisher terms-of-service grounds.

**Decision:** releases are cut by pushing a `vX.Y.Z` tag ([#12][issue-12]), not by a push to `main` that changes a
version file. Why: a Flatpak release needs the metainfo release entry and the tag to exist together, and `v*` tags are
what the manifest's `x-checker-data` and a later Flathub manifest consume.

**Decision:** the manifest never requests `--talk-name=org.freedesktop.Flatpak`. Why: that permission lets the app run
any command on the host, Flatpak calls it a sandbox escape, and Flathub grants it only with strong justification.
Without it a specific host browser cannot be started, so the **Custom command** mode stays hidden and inert until the
user grants the permission with `flatpak override`, a choice they make knowingly. The finish-args are network, IPC,
fallback X11, Wayland, PulseAudio and DRI; no filesystem access and no D-Bus names.

**Decision:** the manifests request `--socket=pulseaudio` from the first release ([#16][issue-16]). Why: music games
(Bandle, Heardle Decades, Songless) play their clips in the built-in browser, and WebKitGTK has no other route to the
sound server. The socket is used for playback only; Dailies itself makes no sound.

**Decision:** `dailies/core` never imports `gi`. Why: parsing, ranking and search are then tested with plain pytest
on any runner in seconds, without the GNOME SDK; the GTK layers stay thin and are covered by the build checks and the
smoke test.

**Decision:** the icon is the "Torn Page", today's page torn off a pad and filled by a Blue/Orange guess grid
([#209][issue-209]), which replaced the "Daily Grid" calendar card of [#8][issue-8]. Why: binder rings and a header
band made the old icon read as a calendar app; the grid uses blue and orange, not the genre's green and yellow,
because the launcher gains nothing from Wordle's trade dress and loses a risk by avoiding it.

**Decision:** game icons are build-time favicons served from GitHub Pages, option (b) of [#17][issue-17], not runtime
favicons fetched by the app. Why: one origin the app already trusts and caches, no request from the user's machine to
every game's site, and icons that are fetched, checked and reviewed once in a pull request. The cost is that Dailies
redistributes third-party marks, so they stay out of the Flatpak, are not covered by the catalog's CC0, and a takedown
list removes one on request.

**Decision:** the app fetches a game's icon only when its tile is shown, keeps it for a week, and decodes it with glycin
([#77][issue-77]). Why: the first start does not download 100+ icons the user may never scroll to, a week matches how
rarely an icon changes, and the PNG comes from the network, so it is decoded in glycin's sandbox, as the GTK
documentation recommends for untrusted images. The glyph stays as a badge so the categories remain scannable.

**Decision:** the catalog is a curated seed, and fan-made games based on someone else's IP are included with the
`fan-made` tag ([#10][issue-10]). Why: a curated list keeps quality and link health manageable for one maintainer, and
the tag makes a "hide fan-made games" filter trivial if takedowns become a problem.

**Decision (superseded by [#88][issue-88]):** games sharing a registrable domain split its Tranco score equally, unless
`data/v1/domain_weights.json` overrides the shares ([#13][issue-13]). Why it was dropped: `nytimes.com` is split nine
ways, so no New York Times game reached Popular, and even a 35 % share left Wordle below eleventh place
(`method_version: 1`).

**Decision:** every game gets its domain's full score, and Popular and Trending each hold at most two games of one
registrable domain ([#88][issue-88], `method_version: 2`). `domain_weights.json` keeps its format and checks but now
orders a domain's games (highest weight first, unlisted games last) instead of splitting the score. Why: Tranco ranks
domains, not pages; without a split the best domains' games show up, and the cap keeps one publisher from filling a
shelf. Rejected: no split without a cap (LinkedIn plus all nine NYT games), and 1/√n damping (still no NYT game).

**Decision:** Wikipedia, Hacker News and Cloudflare Radar are optional signals behind `collect.py` flags, off by default
([#78][issue-78]). With them, `popularity` is the weighted mean of the scores a game has (Tranco 0.80, Wikipedia 0.15,
HN 0.05, Radar 0.20), renormalised over the ones present, and the file is `method_version: 3`; without them it stays
byte-identical to `method_version: 2`. Why: Wikipedia covers only a handful of games and HN title search is noisy, so
neither may outvote Tranco or penalise a game for having no article; Radar needs a token and is CC BY-NC, so it must
be skippable, and a missing token or a source failing for more than 20 % of its items drops it with `ok: false` in
`sources` instead of failing the week.

**Decision:** the weekly workflow passes `--wikipedia` and leaves `--hn` and `--radar` off ([#103][issue-103]). Why: HN
title search matched 62 stories for the catalog in four weeks, two of them about the game, and searching the game's URL
instead found one; a signal that is zero for nearly every game only scales the scores down. Radar waits for an
owner-made `CLOUDFLARE_RADAR_TOKEN`. Wikipedia titles are set only where an English article is about the game itself.

**Decision:** Wikipedia is a bonus: `popularity` is the larger of the weighted mean without the Wikipedia score and
the one with it, and the file is `method_version: 4` ([#136][issue-136]). Why: pageviews score below Tranco for nearly
every game, so under the plain mean of `method_version: 3` an article cost a game score. On a shared domain, where
every game has the same Tranco score, that cost overrode `domain_weights.json`: Wordle and Connections lost their
`nytimes.com` slots in Popular to The Mini Crossword and Pips, which have no article. Rejected: using Wikipedia only to
order a shared domain's games (it would then never lift a game above its domain), and keeping the plain mean. HN and
Radar keep the plain mean: HN is off, and Radar ranks the domain, as Tranco does.

## Measurements

Measured for [#52][issue-52] on 2026-10-16, at commit `782bc26` (`main`; the branch that adds this section changes no
code), on the Devel build `io.github.tim_van_oudheusden.Dailies.Devel` built from that commit with
`flatpak-builder --user --install` and run as an installed Flatpak.

**Machine.** A desktop, not a laptop: AMD Ryzen 7 7800X3D (8 cores, 16 threads), 32 GB RAM (30.4 GiB usable),
Crucial T500 2 TB NVMe SSD (`CT2000T500SSD8`, btrfs), AMD Radeon RX 7900-series GPU. Bazzite 44 (Fedora Silverblue
base), Linux 7.2.9, GNOME Shell 50.5 on Wayland, Flatpak 1.18.4. Runtime `org.gnome.Platform//51`: Python 3.14,
WebKitGTK 2.54.1. Other jobs (builds and test runs) were running on the machine at the same time, so the times are not
from an idle system.

### Startup

**Method.** A Python harness timed `flatpak run --user io.github.tim_van_oudheusden.Dailies.Devel --smoke` (wall
clock, process start to exit): one warm-up run, then 10 measured runs, as `hyperfine --warmup 1 --runs 10` would.
`--smoke` skips the network refresh and quits 500 ms after the window maps, so each run is "start, map the window,
wait 0.5 s, shut down". p95 is the nearest-rank value, which for 10 runs is the slowest one.

Cold runs could not use `echo 3 > /proc/sys/vm/drop_caches`, which needs root. Instead, before each run the harness
called `sync` and then `posix_fadvise(POSIX_FADV_DONTNEED)` on every file of the app deployment, the
`org.gnome.Platform//51` runtime, its locale, GL (`26.08`, `26.08-extra`) and codecs extensions, the app's
`~/.var/app` directory and the `flatpak` and `bwrap` binaries (27,946 files). This only approximates dropping the
caches: the kernel keeps pages that another process has mapped. With GNOME Text Editor (same runtime) running, 126 MiB
of the 2,121 MiB runtime and app stayed in memory, among them most of `libgtk-4`, `libpython3.14` and `libadwaita`;
one start then read another 66 MiB back from disk. On a machine with no other GNOME 51 app running, a cold start
reads more and takes longer than measured here.

| Run | Median | p95 | Range |
| --- | --- | --- | --- |
| Warm, whole `--smoke` run | 0.849 s | 0.857 s | 0.838–0.857 s |
| Cold (approximate), whole `--smoke` run | 0.967 s | 1.055 s | 0.939–1.055 s |
| Cold (approximate), to the mapped window (minus the fixed 0.5 s) | ≤ 0.47 s | ≤ 0.56 s | |

### Import profile

`flatpak run --command=sh … -c 'PYTHONPATH=/app/share/dailies python3 -X importtime -m dailies --smoke'` (warm):
219 modules, about 120 ms of imports in total. The ten slowest by cumulative time:

| Module | Cumulative | Self | Imported by |
| --- | --- | --- | --- |
| `dailies.application` | 102.6 ms | 3.5 ms | the entry point; includes everything below |
| `gi.repository.Adw` | 35.4 ms | 34.9 ms | `dailies.application` (loads the Adw, Gtk and Gio typelibs) |
| `gi` | 20.5 ms | 0.3 ms | `dailies.application` |
| `gi._gi` | 18.0 ms | 0.9 ms | `gi` |
| `asyncio` | 15.2 ms | 0.3 ms | `gi._gi` (PyGObject's asyncio integration) |
| `logging` | 14.9 ms | 1.3 ms | `dailies.application` |
| `dailies.core.cache` | 13.0 ms | 3.4 ms | `dailies.application` |
| `asyncio.base_events` | 12.0 ms | 0.6 ms | `asyncio` |
| `traceback` | 10.9 ms | 0.5 ms | `logging` |
| `_colorize` | 7.8 ms | 3.6 ms | `traceback` |

WebKit is not among them: no module of the profile mentions WebKit or `browser_page`, and with the library shown the
app process has no `libwebkitgtk` mapped ([#45][issue-45]). `dailies.window` (7.0 ms) loads in `do_activate`.

### Memory

**Method.** `smem` is not installed, so a Python harness summed the PSS (the figure `smem` reports) from
`/proc/<pid>/smaps_rollup` of the processes `smem -P 'dailies|WebKit'` would select in the app's sandboxes: the
`python3 /app/bin/dailies` process and its `WebKit*Process` helpers (the `bwrap` processes add 0.5 MiB and are left
out). The app ran in the live GNOME session with the default settings (`open-mode` `in-app`). The harness opened
Wordle (`https://www.nytimes.com/games/wordle/index.html`) by activating `win.open-game` with `'wordle'` over D-Bus
(`org.gtk.Actions`), waited 25 s, then pressed the browser page's **Back** button through AT-SPI and sampled 15 s and
30 s later (both samples agreed to 0.3 MiB). For comparison, `/usr/libexec/webkitgtk-6.0/MiniBrowser` from
`org.gnome.Platform//51` (run with `--socket=wayland --share=network --share=ipc --device=dri`) loaded the same URL and
was sampled after 25 s; it warns that `flatpak-spawn --sandbox` is unusable there and runs its web process without the
WebKit sandbox. Medians, with the range in brackets; three app runs and four MiniBrowser runs, the first of each was
the highest.

| State | `dailies` / `MiniBrowser` | `WebKitWebProcess` | `WebKitNetworkProcess` | Total |
| --- | --- | --- | --- | --- |
| (a) Library alone | 51.6 MiB (51.5–60.5) | — | — | 51.6 MiB (51.5–60.5) |
| (b) Wordle open in-app | 77.7 MiB (77.6–93.0) | 265.4 MiB (263.0–296.0) | 31.3 MiB (30.8–40.0) | 373.8 MiB (372.0–429.0) |
| (c) Back on the library | 84.5 MiB (84.3–110.7) | — | 32.3 MiB (30.0–46.9) | 116.6 MiB (114.5–157.6) |
| MiniBrowser, Wordle | 102.0 MiB (101.1–115.0) | 267.2 MiB (252.3–300.4) | 30.0 MiB (29.2–39.2) | 398.6 MiB (383.4–454.6) |

One open NYT game costs about 320 MiB over the library, almost all of it the web process, and the built-in browser is
no heavier than WebKit's own MiniBrowser on the same page. Popping the page ends the web process, as [#46][issue-46]
intends. Two things stay: the network process (about 32 MiB), because the one `WebKit.NetworkSession` lives for the
app run, and about 33 MiB more in the app process, which now has WebKit and GL loaded. PSS splits shared pages
between the processes using them, so the totals are lower than RSS and depend on what else runs.

### WebKit defaults

Checked with `flatpak run --command=python3 io.github.tim_van_oudheusden.Dailies.Devel` (WebKitGTK 2.54.1), which
settles the two **[U]** items in `embedded-browser.md` §10:

- `WebKit.Settings` `hardware-acceleration-policy` defaults to `ALWAYS` (the enum has only `ALWAYS` and `NEVER`).
- `WebKit.NetworkSession.get_itp_enabled()` is `False` by default: on the default session, on a persistent session
  from `NetworkSession.new(data_dir, cache_dir)` (what `browser_page.py` uses) and on an ephemeral one. Dailies does
  not change either setting.

**Decision:** Cold start ≤ 0.47 s to the mapped window (0.97 s median for the whole `--smoke` run, which includes a
fixed 0.5 s wait and the shutdown) → no Rust port (threshold ~1 s). Caveats: a desktop, not a laptop, and an
approximate cold start that left shared libraries in memory; re-measure on a laptop if startup ever feels slow.

[issue-8]: https://github.com/Tim-van-Oudheusden/Dailies/issues/8
[issue-9]: https://github.com/Tim-van-Oudheusden/Dailies/issues/9
[issue-10]: https://github.com/Tim-van-Oudheusden/Dailies/issues/10
[issue-12]: https://github.com/Tim-van-Oudheusden/Dailies/issues/12
[issue-13]: https://github.com/Tim-van-Oudheusden/Dailies/issues/13
[issue-16]: https://github.com/Tim-van-Oudheusden/Dailies/issues/16
[issue-17]: https://github.com/Tim-van-Oudheusden/Dailies/issues/17
[issue-45]: https://github.com/Tim-van-Oudheusden/Dailies/issues/45
[issue-46]: https://github.com/Tim-van-Oudheusden/Dailies/issues/46
[issue-52]: https://github.com/Tim-van-Oudheusden/Dailies/issues/52
[issue-78]: https://github.com/Tim-van-Oudheusden/Dailies/issues/78
[issue-75]: https://github.com/Tim-van-Oudheusden/Dailies/issues/75
[issue-76]: https://github.com/Tim-van-Oudheusden/Dailies/issues/76
[issue-77]: https://github.com/Tim-van-Oudheusden/Dailies/issues/77
[issue-88]: https://github.com/Tim-van-Oudheusden/Dailies/issues/88
[issue-103]: https://github.com/Tim-van-Oudheusden/Dailies/issues/103
[issue-136]: https://github.com/Tim-van-Oudheusden/Dailies/issues/136
[issue-195]: https://github.com/Tim-van-Oudheusden/Dailies/issues/195
[issue-209]: https://github.com/Tim-van-Oudheusden/Dailies/issues/209
[issue-469]: https://github.com/Tim-van-Oudheusden/Dailies/issues/469
