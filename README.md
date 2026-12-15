# Editable graphical abstracts

Transform source papers and measurements into a single-page visual summary. Verify bar values, error magnitudes, label colors and SVG-to-row links.

[Skill instructions](graphical-abstract-7030fff2/SKILL.md) · [Setup and dependencies](graphical-abstract-7030fff2/README.md) · [Illustrative examples](graphical-abstract-7030fff2/examples)

The self-contained Skill is in [`graphical-abstract-7030fff2`](graphical-abstract-7030fff2/). Use that directory as the package root. The source is editable SVG with named elements. The export workflow produces PDF and PNG previews.

## Verification

From this repository, after installing the dependencies, run the following in a terminal.

```sh
cd graphical-abstract-7030fff2
python tests/run_self_test.py
python tests/regression.py
```

The local regression suite uses synthetic fixtures. The [public-data check](graphical-abstract-7030fff2/README.md#reproducing-a-public-data-check) describes a separate test using Michelson’s optical observations. Publication-size warnings remain visible for dense figures. Review them against the intended output size and the source material.
