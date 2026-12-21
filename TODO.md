# TODO

## Ingest the 5 missing manuals

archive.org failed to serve these PDFs during the full ingest (500 errors / timeouts):

- [ ] Quake (`quake`) — downloadable again as of 2026-10-17
- [ ] Hydro Thunder (`hydro-thunder`)
- [ ] Rayman 2 (`rayman-2`)
- [ ] Tetrisphere (`tetrisphere`)
- [ ] WWF WrestleMania 2000 (`wwf-wrestlemania-2000`)

Stop `n64-serve` first (both use the Chroma index), then:

```bash
uv run n64-ingest --game quake   # one manual
uv run n64-ingest                # or all manuals
```

A full run skips finished downloads and Gemini-transcribed pages, but it retries
OCR-fallback pages with Gemini and re-embeds every manual.

Failures are listed in `data/ingest_failures.json`.

## Bugs to fix

Found in the 2026-12-21 review.

- [ ] **High: partial answers are discarded** (`answer()` in `services/answerer.py`).
  If a reply answers one part of a question and says "the manual doesn't say" about
  another, the whole reply is replaced with the refusal. Example (Banjo-Kazooie): "How
  do I do the Talon Trot and how do I beat Gruntilda?" Fix: normalize only when the
  entire reply is a refusal, and tell the prompt to answer the part that is covered.
- [ ] **High: a failed re-ingest removes the game** (`replace_game()` in
  `models/store.py`). Old chunks are deleted before the new ones are embedded, so an
  embedding error drops the game from the index. Fix: embed first, then upsert, then
  delete stale IDs.
- [ ] **High: a second device can get answers from the wrong game** (`ask()` in
  `controllers/chat.py`). The active game is shared, so if one device swaps games,
  another device still showing the old game gets answers from the new one. Fix: send
  `slug` with `/api/ask` and return 409 on a mismatch.
- [ ] **Medium: "How do I boost?" gets a flat refusal for F-Zero X.** The scanned manual
  refers to a separate Operation Card for the controls, and no boost button was found in
  the transcription. The manual does say when boost unlocks. Six manuals mention such
  cards; the other five have not been checked for missing controls. Fix: say what the
  manual does cover, and add the missing cards as extra sources.
- [ ] **Medium: a bad download is cached forever** (`download()` in
  `services/archive.py`). An HTML error page returned with status 200 is saved as a
  `.pdf`, treated as a valid manual and never fetched again. No current PDFs are
  affected. Fix: check for `%PDF-` before renaming the `.part` file.

## Add manuals from other consoles

- [ ] Sony PlayStation (PS1)
- [ ] Sony PlayStation 2 (PS2)
- [ ] Xbox 360

Code changes needed first:

- [ ] Store a console field per game in the catalog; one manual sheet per console
- [ ] Use the console name in the answer/transcribe prompts instead of hardcoded "N64"
- [ ] Rename the `n64bot` package, `n64-*` commands, `N64_*` env vars and UI title
