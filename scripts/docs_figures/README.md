# Docs figure kit

Every figure, terminal walkthrough, explainer data file and example output in SAMYA's documentation is generated
here from **real runs of the package**. Nothing is drawn by hand, and a check fails the build when a picture no
longer matches what the package prints.

| Make target | What it does |
|---|---|
| `make docs-figures` | Regenerate `docs/assets/figures/*.svg`, `docs/assets/flows/*.svg` and `website/src/data/**/*.json` |
| `make docs-figures-check` | Regenerate in memory and compare with the committed files; lint every SVG; re-run every walkthrough command |
| `make examples-check` | Run every example, compare with `expected/`, and check that the docs quote both exactly |
| `make examples-update` | Rewrite `expected/` outputs and the quoted blocks in the docs from real runs (then review the diff) |

`tests/test_docs_figures.py` runs both checks, so CI covers them. The kit needs only the standard library and
`samya`; `DOCS_PY` picks the interpreter (`make docs-figures-check DOCS_PY=/path/to/venv/bin/python`).

## The truth rule

Every number, status, field name, command and line of output shown in a figure, walkthrough or page comes from
running the package. Nothing is invented, rounded for looks or "illustrative". If the real output is awkward to
show, choose a different real input. Generators read values from results and stop the build (`cases.require`)
when a result is not what the figure is drawn for.

## Files

| File | Role |
|---|---|
| `build.py` | Discovers generators, writes or checks every output |
| `registry.py` | `@figure(name)` and `@data(name)` decorators |
| `svgkit.py` | `Figure` (shapes, text, keyframe helpers), `Timeline`, `PALETTE`, `TERM_THEME`, `num`, `esc` |
| `check_svg.py` | The checker: refuses scripts, event attributes, external references, small text, missing title/desc or reduced-motion rule |
| `flows.py` | Loads walkthrough specs from `flows/*.py`, renders them, re-runs their commands (`verify_spec`) |
| `term_flow.py` | Terminal walkthrough renderer, vendored from the living-diagrams skill (changes listed in its header) |
| `samya_run.py` | `run_command`, `samya_cli`, `seal_ok`, `canonical`, `REPO`: run the real package |
| `cases.py` | Shared real inputs (`guide(...)`: the guide-mirror case) and `require` |
| `explainer.py` | `step`, `bar`, `seg`: build explainer data |
| `examples_check.py` | Runs `examples/**`, checks `expected/` and the `<!-- include: ... -->` blocks in the docs |
| `fig_*.py`, `mech_*.py` | Figure generators (`mech_` for the mechanics side) |
| `data_*.py` | Explainer data generators |
| `flows/*.py` | Walkthrough specs (`SPECS = [...]`) |

## Add a figure

Create `fig_<topic>.py` (or `mech_<topic>.py`); `build.py` imports it by name. A generator runs the package,
checks the result is what it draws, and returns the SVG text.

```python
from cases import guide, require
from registry import figure
from svgkit import PALETTE as P
from svgkit import Figure


@figure("my-figure")  # -> docs/assets/figures/my-figure.svg
def my_figure() -> str:
    r = guide(30).result  # a real run
    require(r.status.value == "partial", "drawn for a partial answer")
    fig = Figure(
        "my-figure",
        "Title in words",
        f"Description with the real numbers: {r.recovered} recovered.",
        width=1080,
        height=420,
        total=12.0,
        hold=3.5,
    )
    fig.heading("Title", "subtitle")
    fig.rect(64, 140, r.recovered * 10, 36, fill=P["verdigris"], cls="bar")
    fig.grow_x("bar", 1.0, 2.5)  # final state = the static attributes
    fig.text(64, 200, f"recovered {r.recovered}", size=16, cls="label")
    fig.fade_in("label", 2.7)
    return fig.render()
```

Then `make docs-figures`, look at it (below), and commit the generator and the SVG together. Embed it in a page
with a relative path, which works on GitHub and on the site:
`![Words that describe the finished picture.](../assets/figures/my-figure.svg)`.

### Drawing helpers (`svgkit.Figure`)

- Shapes: `rect`, `line`, `path`, `circle`, `text` (size ≥ 13, `mono=True` for code, `display=True` for
  headings), `chip` (a rounded status label; returns its width), `heading`, `caption`, `group(cls)` (a context
  manager), `add(raw_markup)`, `style(css)`.
- Motion (each takes the class to animate; the element's static attributes are its final state):
  `fade_in(cls, t0)`, `fade_out(cls, t0, to=0)`, `grow_x(cls, t0, t1)`, `grow_y(cls, t0, t1)`,
  `move(cls, t0, t1, dx, dy)` (travel from an offset to the drawn position), `route(cls, points, t0, t1)`
  (travel along a polyline ending at the drawn position), `pulse(cls, t0)`, `draw_line(cls, t0, t1, length)`,
  and `fig.tl.anim(cls, [(seconds, "css"), ...])` for anything else.
- `fig.tl.end` is the last moment anything may move; `fig.tl.fade` is when the loop resets.
- An element animated with `move`/`route`/`grow_*` must not also carry an SVG `transform` attribute (the CSS
  transform replaces it): draw it at its final absolute position, or animate a wrapping `group`.
- When an element should be hidden in the finished picture (an overlay that fades away), give its class a static
  rule too: `fig.style(".k{opacity:0}")`.

## Rules every figure follows (the checker enforces the first five)

1. Self-contained: no `<script>`, no `on*` attributes, no `href`, no `url()` except `url(#id)`, no `@import`, no
   external fonts or images.
2. `<title>` and `<desc>` say in words what the finished picture shows, with its real numbers.
3. `@media (prefers-reduced-motion: reduce)` switches animation off. The finished state alone tells the story.
4. Natural width 960-1200 px; text at least 13 px (use 15-19 px for the numbers and statuses a reader must see).
5. Loops of 8-20 s (walkthroughs up to 60 s), with the final state held at least 3 s (`hold`).
6. Drawn on its own solid card in the palette below, so it reads on GitHub light and dark, PyPI and the site.
7. Motion carries meaning: a token travels a route, a bar fills to its limit, a record is sealed. No decoration.
8. Deterministic bytes: format numbers with `svgkit.num` or fixed format strings; iterate in sorted order; no
   timestamps. `build.py` writes with `newline="\n"`.
9. Readable at 390 px: on a phone the site keeps figures at least 680 px wide and lets the reader swipe or tap to
   open them. If a figure still needs more than that, split it into two.

## Palette (`svgkit.PALETTE`, from `website/src/styles/samya.css`, light theme)

| Name | Hex | Use |
|---|---|---|
| `bg` / `surface` / `surface2` | `#f4f6f5` / `#ffffff` / `#eef2f0` | card / panels / quiet fills |
| `ink` / `muted` / `line` | `#17211f` / `#4b5755` / `#d6dedb` | text / secondary text / hairlines |
| `verdigris` (`_soft`, `_ink`) | `#138a7c` (`#dcefeb`, `#0b5a50`) | recovered, complete, on time, tension |
| `carmine` (`_soft`, `_ink`) | `#c23b5e` (`#f8e3e9`, `#8f1f3f`) | unmet, failure, late, compression |
| `indigo` (`_soft`, `_ink`) | `#4c51bf` (`#e5e6f8`, `#34389a`) | demand, inputs, digests, unknown |
| `saffron` (`_soft`, `_ink`) | `#d99a16` (`#fbefd2`, `#6e4700`) | limits, the binding constraint, focus, partial |
| `graphite` (`_soft`, `_ink`) | `#5d6772` (`#e6e9ec`, `#343c45`) | existing load, neutral marks |

Use the `_ink` colour for text on `_soft` fills and on the card (each pair is at least 4.5:1).

## Add a terminal walkthrough

Capture the real session first (`NO_COLOR=1 COLUMNS=100`). Write a spec in `flows/<topic>.py`:

```python
SPECS = [
    {
        "id": "cli-capacity",  # -> docs/assets/flows/cli-capacity.svg
        "title": "The command line on a capacity file",
        "subtitle": "Real commands and their real output.",
        "steps": [{"title": "Run it", "text": "JSON in, JSON out."}],
        "session": [
            {"cmd": "cd examples/cli", "step": 0},
            {
                "cmd": "samya capacity --model mirror-model.json --scenario outage.json --indent 2",
                "step": 0,
                "out": ["{", "…", '  "status": "partial",', "…", "}"],
            },
        ],
    }
]
```

- Every `out` line is printed by the command (stdout, then stderr). A line that is exactly `…` stands for lines
  left out; without one, `out` must be the whole output. Narration goes in `"note"`, never in `out`.
- Commands are `samya ...`, `python ...` or `cd <dir>` (from the repository root). The check re-runs every
  command and compares. `"expect_exit": 2` for a command that should fail. `"check": False` plus a `"captured"`
  note only for commands that need the network (installing from PyPI).
- Keep it to 4-7 commands; `rows` sets the visible terminal height.

## Add an example

`examples/<name>.py` (or `examples/<dir>/<name>.py`) with a docstring that says what it shows; run
`make examples-update` to write `examples/<dir>/expected/<name>.txt`, review it, commit both. A one-line CLI
example is `examples/<dir>/<name>.cmd` holding one `samya ...` line (`#` comments, `exit: 2` for an expected
failure). Examples run in their own folder, so they read sibling data files by relative path.

Quote them in a page so the check keeps the page honest:

````markdown
<!-- include: examples/first_run.py -->
```python
(the file, exactly; make examples-update writes it)
```

<!-- include: examples/expected/first_run.txt -->
```text
(the output, exactly)
```
````

`lines=2-2` after the path quotes a line range. In `docs/learn/`, `docs/mechanics/` and `docs/applications/` every python, text,
console, json or shell block needs an include marker, or `<!-- not-run: why -->` for a block that is not a
runnable claim.

## Add an explainer

1. Record the data in `data_<topic>.py` (or `mech_<topic>.py`), from real runs:

   ```python
   from explainer import bar, seg, step
   from registry import data


   @data("my-explainer")  # -> website/src/data/my-explainer.json ("mech/x" -> data/mech/x.json)
   def my_explainer() -> dict:
       r = guide(30).result
       return {
           "id": "my",
           "title": "...",
           "intro": "...",
           "source": "scripts/docs_figures/data_my.py",
           "scenarios": [
               {
                   "id": "a",
                   "label": "30 reads/min",
                   "summary": "...",
                   "steps": [
                       step(
                           "Fill the spare",
                           f"Recovered {r.recovered}.",
                           bars=[
                               bar(
                                   "route mirror",
                                   50,
                                   [
                                       seg(35, "graphite", "used 35"),
                                       seg(r.recovered, "verdigris", f"recovered {r.recovered}"),
                                   ],
                                   "capacity 50",
                               )
                           ],
                           facts=[("status", r.status.value)],
                           verdict=(r.status.value, "saffron"),
                           state={"anything": "a specialised picture needs"},
                       )
                   ],
               }
           ],
       }
   ```

2. Add `website/src/components/explainers/<name>.astro` (a sub-folder gives `mech/<name>`):

   ```astro
   ---
   import Explainer from "../Explainer.astro";          // "../../Explainer.astro" from a sub-folder
   import data from "../../data/my-explainer.json";
   import type { ExplainerData } from "../../lib/explainer";
   ---
   <Explainer data={data as ExplainerData} />
   ```

   For a specialised picture, pass an SVG in the `visual` slot and redraw it in a `<script>` on
   `root.addEventListener("explainer:step", (e) => draw(e.detail.step.state))`, where `root` is the
   `[data-explainer-root]` element.
3. Place it in a page with the Markdown comment `<!-- explainer: <name> -->` on its own line, next to a static
   figure (GitHub shows the figure; the site shows both).

The component gives a scenario picker, Back/Next and step dots, ← → keys, visible focus, no motion under
`prefers-reduced-motion` or `?motion=static`, and without JavaScript the last step of the first scenario.

## Look at it

Reading the code is not checking it. For a single SVG, copy it into a scratch folder with a small HTML page and
serve that folder over `http://127.0.0.1:<port>/`; for pages, build the site (`cd website && SITE_BASE=/ npm run
build`) and serve `website/dist`. Drive Chrome with the living-diagrams skill's `cdp_check.mjs` (real-time
frames), take screenshots at 1400 px and 390 px, mid-animation and final, light and dark, and look at them.

## File names

- Figures, walkthroughs and data: lowercase kebab-case (`capacity-fill`, `first-run`). Mechanics: `mech-` prefix
  for figures and walkthroughs, `mech/` sub-folder for data.
- Generator modules: `fig_<topic>.py`, `mech_<topic>.py`, `data_<topic>.py`; walkthrough specs `flows/<topic>.py`
  (mechanics: `flows/mech_<topic>.py`).
- Examples: `examples/<snake_case>.py`; mechanics under `examples/mechanics/`; CLI examples under `examples/cli/`.
