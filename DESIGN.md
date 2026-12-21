# How Talos looks

Talos follows the look of the family: `hoard-theme.css` (generated in the Hub, never edited here) brings the surfaces, the ink, the single amber accent, the fonts and the `.h-*` components, in dark and light. This page says what Talos adds and where.

## One frame

`talos_hoard/frame.py` puts the same 40 px bar on every page, whatever engine draws it: the modules as tabs (the ones that are off, dimmed and leading to their switch), **Find or do** (Ctrl K), the pages of Talos and a menu with the theme and the language. `native_response.py` calls it for the pages of the modules and `runtime.py` for its own. `web/frame.js` applies the theme and the language before the page starts and keeps them for every module (`talos-theme`, `talos-lang`).

`web/frame.css` is linked last. It holds:

- the frame (`.t-marco`, `.t-lateral`, `.t-centro`, `.t-cuerpo`, `.t-cab`);
- the vocabulary the modules share (`.btn`, `.field`, `.chip`, `.nav-link`, `.banner`, `.switch`…) drawn with the values of the theme, and their old variables pointing at them.

Each module keeps in its own CSS only what nobody else has: `a-` Audio (`audio.css`), `s-` Screen (`screen.css`), `e-` Clipboard (`clip.css`), `c-` Services (`services.css`), `d-` Activity (`app.css`). The pages without a framework use `web/pages.css`; Disk carries its own block in `diskhoard/web/index.html`.

## Shape of a page

- A list on the left and what is on view beside it, 372 to 460 px; the arrows move the selection, Enter opens, Space looks.
- Rows of 30 px (44 on a phone), one line, with the text that identifies the thing first and the figures in columns.
- What happens in time is drawn on its clock: the meeting (`Track.jsx`), the day of the screen (`Timeline.jsx`), the day of the activity (`TodayView.tsx`), the incident.
- One amber button per zone at most: the action the page is for. Amber also marks what is playing, selected or running.
- Settings are a name and its control. A sentence appears only when the name cannot say it.
- On a phone there is one column: the toolbar scrolls sideways, the detail takes the page and has its way back.

## Colour as data

The categories of Activity use quiet hues of the same lightness (`theme.css`), only in the strip and its legend. The dots of Services use the theme's good, waiting and danger. Nothing else brings a colour.

## Things

Every row that is a thing of Talos carries `data-hoard-thing`, `data-hoard-type` and `data-hoard-title`, so it can be looked at, dragged, left in the tray or turned into something else. Changes an agent proposes show on the element with their `data-proposal-path`: the line, the name of the voice, the agreement.

## Checking it

`mira <url> --scheme dark,light` in the Hub's tools reads a page at 1440 and 390 px and lists what goes against the guide.
