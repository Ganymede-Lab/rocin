"""Built-in Don Quixote ('la-mancha') demo project generator for Rocin & Scribe."""

from __future__ import annotations

import shutil
from pathlib import Path

from rocin.core.binder import Binder
from rocin.core.workspace import (
    Workspace,
    atomic_write_text,
    create_project,
    get_root_dir,
    validate_project_name,
)

DEMO_PROJECT_NAME = "la-mancha"

_STEEDS_SCHEMA = """title: Steed Sheet
description: Mounts, steeds, and travel companions across La Mancha
fields:
  - key: rider
    label: Rider
    widget: link
    source: character
  - key: temperament
    label: Temperament
    widget: select
    options: [steady, spirited, weary, stubborn]
  - key: endurance
    label: Endurance
    widget: progress
    mode: value
    max: 5
    step: 1
    unit: leagues
  - key: status
    label: Status
    widget: select
    options: [saddled, stabled, resting]
"""

_STEEDS_TEMPLATE = """---
type: steeds
title: "{{TITLE}}"
date: {{DATE}}
rider: ""
temperament: steady
endurance: 3
status: saddled
tags: :steeds
---

# {{TITLE}}

- **Build & Markings:**
- **Bearing:**
- **Notes:**
"""

_PLACES_SCHEMA = """title: Place Sheet
description: Villages, inns, roads, and landmarks of La Mancha
fields:
  - key: region
    label: Region
    widget: text
  - key: atmosphere
    label: Atmosphere
    widget: select
    options: [sun-baked, dusty, bustling, quiet]
  - key: status
    label: Status
    widget: select
    options: [draft, established]
"""

_PLACES_TEMPLATE = """---
type: places
title: "{{TITLE}}"
date: {{DATE}}
region: La Mancha
atmosphere: sun-baked
status: draft
tags: :places
---

# {{TITLE}}

- **Sensory Details:**
- **Key Landmarks:**
- **Scenes Set Here:**
"""

_CHAR_DON_QUIXOTE = """---
type: character
name: Don Quixote
title: Don Quixote
role: protagonist
allegiance: Order of Chivalry
status: alive
tags: :character :part1
---

# Don Quixote

- **True Name:** Alonso Quixano, a gentleman of a village in La Mancha.
- **Bearing:** Tall, gaunt, weathered by sun and sleepless nights over chivalric romances.
- **Core Motivation:** Restore the golden age of knight-errantry, right wrongs, and win renown for [[Dulcinea del Toboso]].
- **Steed:** [[Rocinante]], whom he considers nobler than Bucephalus.
- **Squire:** [[Sancho Panza]], promised the governorship of an isle.
"""

_CHAR_SANCHO = """---
type: character
name: Sancho Panza
title: Sancho Panza
role: supporting
allegiance: House of Quixano
status: alive
tags: :character :part1
---

# Sancho Panza

- **Bearing:** Short, practical, armed with wine-skin, saddlebags, and an endless store of proverbs.
- **Core Motivation:** Keep [[Don Quixote]] alive long enough to see his promised island governorship come true.
- **Mount:** [[Dapple]], his steadfast grey ass.
- **Tension:** Sees windmills where his master sees giants, yet rides beside him anyway.
"""

_CHAR_DULCINEA = """---
type: character
name: Dulcinea del Toboso
title: Dulcinea del Toboso
role: mentioned
allegiance: El Toboso
status: alive
tags: :character :part1
---

# Dulcinea del Toboso

- **Origin:** Aldonza Lorenzo of [[El Toboso]], reimagined by [[Don Quixote]] as peerless sovereign lady of his heart.
- **Role in Draft:** Unseen North Star invoked before every tilt, vow, and misadventure across the [[Plains of Montiel]].
"""

_STEED_ROCINANTE = """---
type: steeds
title: Rocinante
rider: Don Quixote
temperament: weary
endurance: 4
status: saddled
tags: :steeds :part1
---

# Rocinante

- **Etymology:** From *rocín* (workhorse) + *ante* (before)—first and foremost among all workhorses in the world.
- **Build & Markings:** Long-limbed, bony, corners sharper than a Spanish real, yet loyal to a fault.
- **Notes:** Took [[Don Quixote]] four full days to settle on a name lofty, sonorous, and significant enough for his steed.
"""

_STEED_DAPPLE = """---
type: steeds
title: Dapple
rider: Sancho Panza
temperament: steady
endurance: 5
status: saddled
tags: :steeds :part1
---

# Dapple

- **Build & Markings:** Sturdy grey donkey accustomed to long dusty roads across La Mancha.
- **Bearing:** Calm where [[Rocinante]] falters; carries [[Sancho Panza]], saddlebags, and provisions without complaint.
"""

_PLACE_MONTIEL = """---
type: places
title: Plains of Montiel
region: La Mancha
atmosphere: sun-baked
status: established
tags: :places :part1
---

# Plains of Montiel

- **Sensory Details:** Red earth, dry thyme, shimmering July heat, and thirty or forty whitewashed windmills turning slowly against a pale sky.
- **Key Landmarks:** The windmill ridge where [[Don Quixote]] and [[Sancho Panza]] ride into legend.
"""

_PLACE_TOBOSO = """---
type: places
title: El Toboso
region: La Mancha
atmosphere: quiet
status: established
tags: :places :part1
---

# El Toboso

- **Sensory Details:** Whitewashed walls, quiet lanes at dusk, and the tolling of the parish bell.
- **Significance:** Home of [[Dulcinea del Toboso]].
"""

_TIMELINE_SALLIES = """---
type: timeline
title: Chronicle of Sallies
tags: :timeline :part1
---

# Chronicle of Sallies

| Era / Stage | Event | Location | Key Figures | Notes |
| :--- | :--- | :--- | :--- | :--- |
| Dawn, First Sally | Alonso Quixano polishes ancestral armor and names [[Rocinante]] | Village in La Mancha | [[Don Quixote]] | Sets out before sunrise |
| Second Sally | Tilting at the thirty or forty windmills | [[Plains of Montiel]] | [[Don Quixote]], [[Sancho Panza]] | Lance shatters against the turning sail |
| Road West | Seeking lodging and counsel after the fray | [[El Toboso]] road | [[Don Quixote]], [[Sancho Panza]], [[Dapple]] | Proverbs fly thick as dust |
"""

_START_HERE = """---
type: scene
title: Start Here — Example Project
date: 2026-11-30
status: outline
pov: Don Quixote
word_goal: 200
tension: 1
act: 1
tags:
  - :guide
  - :example
---

# Start Here — Example Project (`la-mancha`)

Welcome! **`la-mancha`** is Rocin's built-in *Don Quixote* example project—a safe sandbox where you can explore how Rocin works, edit freely, or reset anytime with `scribe projects demo --reset`.

### A 30-Second Tour of Rocin
You are currently looking at a **Papyrus Sheet** (the clean center editor, with its live YAML **Header Strip** at the top).

- **`F2`** (or `Ctrl-Q B`) — Focus the **Binder** on the left. Open *The Knight of La Mancha* inside **Part I**, or expand **Characters**, **Places**, **Steeds**, and **Timelines**.
- **`Ctrl-O P`** — Open the **Papyrus Deck** (the YAML-driven contextual card stack). On *The Knight of La Mancha*, press `[` and `]` to switch between `Scene Desk` and `Research Hub`.
- **`Ctrl-Q D`** — Open **Ledger** live YAML tables. Open *Manuscript Ledger* and press `0` to cycle through its saved queries.
- **`Ctrl-Q L`** — Put your cursor on `[[Don Quixote]]` or `[[Rocinante]]` and press `Ctrl-Q L` to open that note in Reference Split.
- **`Ctrl-K Y`** — Edit live YAML properties & word-goal bars on any Papyrus Sheet.
- **`Ctrl-J`** or **`F1`** — Cycle WordStar help levels (`0` Pure Prose · `1` Compact · `2` Full).

### Ready to Start Your Own Book?
- Press **`Ctrl-K P`** right now to create a new project (or launch `rocin --new-project my-novel` from your terminal).
- Inside any project, press **`Ctrl-K N`** to add a new scene, character, or custom **Note Type**.
"""

_SCENE_1 = """---
type: scene
title: The Knight of La Mancha
date: 2026-11-28
status: revise
pov: Don Quixote
word_goal: 200
tension: 3
act: 1
tags:
  - :scene
  - :part1
papyrus:
  pinned: [status, pov, word_goal, tension]
  windows:
    - title: Scene Desk
      widgets: [status, pov, word_goal, tension, act]
      tables:
        - label: Draft Scenes
          query: TABLE title, status, pov, word_count FROM draft
          on_select: open_main
      actions:
        - key: "1"
          label: Open POV in Ref
          action: open_reference
          target: "{{this.pov}}"
        - key: "2"
          label: Mark Final + Snapshot
          action: batch
          steps:
            - action: set_field
              field: status
              value: final
            - action: snapshot
              label_tag: scene-final
        - key: "3"
          label: Insert Scene Break
          action: insert_snippet
          text: "\\n* * *\\n"
    - title: Research Hub
      widgets: [pov, status]
      tables:
        - label: World & Lore
          query: TABLE title, kind, status FROM * WHERE kind != "scene" SORT kind ASC, title ASC
          on_select: open_reference
      actions:
        - key: "1"
          label: Open POV in Ref
          action: open_reference
          target: "{{this.pov}}"
        - key: "2"
          label: Insert POV [[Wiki Link]]
          action: insert_link
          target: "{{this.pov}}"
---

# The Knight of La Mancha

In a village of La Mancha, the name of which I have no desire to call to mind,
there lived not long since a gentleman of the lance-in-rack, ancient buckler,
lean hack, and greyhound for coursing.

Having sold many an acre of tillage to buy books of chivalry, he spent his
nights reading from twilight to dawn until his brain dried up and he resolved
to turn knight-errant himself. First he scoured his great-grandfather's rusted
armor. Next he spent four full days inspecting his bony hack before granting
him a name lofty and sonorous: [[Rocinante]], first among all workhorses.

Only two things remained before riding out onto the [[Plains of Montiel]]—a
name worthy of his own calling, and a sovereign lady to whom every victory
might be dedicated: [[Dulcinea del Toboso]].
"""

_SCENE_2 = """---
type: scene
title: The Windmills of Montiel
date: 2026-11-28
status: draft
pov: Sancho Panza
word_goal: 250
tension: 5
act: 1
tags:
  - :scene
  - :part1
  - :action
---

# The Windmills of Montiel

At that moment they came in sight of thirty or forty windmills rising along
the ridge of the [[Plains of Montiel]].

"Fortune guides our affairs better than we could have wished," cried
[[Don Quixote]], lifting his lance. "Look yonder, friend [[Sancho Panza]],
where thirty or more monstrous giants stand waiting for battle."

"What giants?" asked Sancho, squinting from atop [[Dapple]]. "Those are
windmills, your worship, and what look like arms are only sails turned by
the wind."

"It is plain you are not seasoned in adventures," replied his master, and
spurring [[Rocinante]] forward without another word, he commended himself to
[[Dulcinea del Toboso]] and charged straight into the turning canvas.

Sancho sighed, gripped his reins, and wondered how far it was to the
[[Inn of Juan Palomeque]].
"""

_SCENE_OUTLINE = """---
type: scene
title: Manuscript Ledger
date: 2026-11-28
status: outline
pov: Don Quixote
word_goal: 100
tension: 1
act: 1
tags:
  - :scene
  - :outline
---

# Manuscript Ledger

A **Ledger note** turns an ordinary Markdown note into a self-updating manuscript dashboard. Any ` ```ledger ` block you save inside a note queries your project's YAML frontmatter live—so instead of maintaining static chapter tables or character checklists by hand, your note updates itself as you draft.

**How to use the queries saved in this note:**
- Press **`Ctrl-Q D`** to open the live Ledger table—Rocin automatically detects every ` ```ledger ` block inside the open note and names it after the heading above it (`Draft Scenes`, `Steeds Roster`).
- Press **`0`** inside Ledger to cycle through the queries saved in this note, or **`1`–`4`** for built-in project presets.
- Press **`E`** on any row to edit its YAML metadata inline, or **`Enter` / `R`** to jump straight to that file.
- From your terminal, run `scribe -p la-mancha query --from-note "Manuscript Ledger"` to print every table below at once.

## Draft Scenes

Track every scene's revision status, POV character, and live word count across your Draft Binder:

```ledger
TABLE title, status, pov, word_count FROM draft SORT title ASC
```

## Steeds Roster

Query custom worldbuilding folders and custom YAML fields (`rider`, `temperament`, `endurance`) the exact same way:

```ledger
TABLE title, rider, temperament, endurance, status FROM steeds SORT title ASC
```
"""

_SCRATCHPAD = """# Scratchpad

- **[2026-11-28 09:15]** Check how many windmills stood on the ridge at Campo de Criptana `:research`
- **[2026-11-28 14:40]** Give Sancho one extra proverb before the Inn of Juan Palomeque scene `:revision`
"""


def create_demo_project(
    name: str = DEMO_PROJECT_NAME,
    root_dir: Path | None = None,
    overwrite: bool = False,
) -> tuple[Workspace, bool]:
    """Create (or reuse) the built-in Don Quixote demo project.

    Returns ``(workspace, created)`` where ``created`` is True if freshly seeded
    and False if an existing project was reused without overwriting user edits.
    """
    clean, err = validate_project_name(name)
    if err or not clean:
        raise ValueError(err or f"Invalid project name '{name}'.")
    root = (root_dir or get_root_dir()).expanduser()
    project_dir = root / "projects" / clean

    if project_dir.is_symlink():
        raise ValueError(f"Refusing to overwrite symlinked project directory: {project_dir}")
    if project_dir.exists():
        if not overwrite:
            return Workspace(root_dir=root, project=clean), False
        shutil.rmtree(project_dir)

    ws = create_project(clean, root_dir=root)

    # Custom Papyrus types: steeds & places
    schemas_dir = ws.base_dir / "schemas"
    for kind, schema_text, tpl_text in (
        ("steeds", _STEEDS_SCHEMA, _STEEDS_TEMPLATE),
        ("places", _PLACES_SCHEMA, _PLACES_TEMPLATE),
    ):
        atomic_write_text(schemas_dir / f"{kind}.yaml", schema_text)
        atomic_write_text(ws.templates_dir / f"{kind}.md", tpl_text)
        (ws.base_dir / kind).mkdir(parents=True, exist_ok=True)

    # Characters
    chars_dir = ws.base_dir / "characters"
    atomic_write_text(chars_dir / "don-quixote.md", _CHAR_DON_QUIXOTE)
    atomic_write_text(chars_dir / "sancho-panza.md", _CHAR_SANCHO)
    atomic_write_text(chars_dir / "dulcinea-del-toboso.md", _CHAR_DULCINEA)

    # Steeds & Places
    atomic_write_text(ws.base_dir / "steeds" / "rocinante.md", _STEED_ROCINANTE)
    atomic_write_text(ws.base_dir / "steeds" / "dapple.md", _STEED_DAPPLE)
    atomic_write_text(ws.base_dir / "places" / "plains-of-montiel.md", _PLACE_MONTIEL)
    atomic_write_text(ws.base_dir / "places" / "el-toboso.md", _PLACE_TOBOSO)

    # Timeline & Scratchpad
    atomic_write_text(ws.base_dir / "timelines" / "chronicle-of-sallies.md", _TIMELINE_SALLIES)
    atomic_write_text(ws.scratchpad, _SCRATCHPAD)

    # Draft scenes ordered with Start Here guide + Part I chapter folder in binder.yaml
    s0_path = ws.draft_dir / "00-start-here.md"
    s1_path = ws.draft_dir / "01-the-knight-of-la-mancha.md"
    s2_path = ws.draft_dir / "02-the-windmills-of-montiel.md"
    s3_path = ws.draft_dir / "03-manuscript-ledger.md"
    atomic_write_text(s0_path, _START_HERE)
    atomic_write_text(s1_path, _SCENE_1)
    atomic_write_text(s2_path, _SCENE_2)
    atomic_write_text(s3_path, _SCENE_OUTLINE)

    binder = Binder(ws)
    binder.draft = []
    binder.add_file(s0_path, title="Start Here — Example Project")
    part1 = binder.add_folder("Part I")
    binder.add_file(s1_path, title="The Knight of La Mancha", parent_id=part1.id)
    binder.add_file(s2_path, title="The Windmills of Montiel", parent_id=part1.id)
    binder.add_file(s3_path, title="Manuscript Ledger")
    binder.save()

    return ws, True
