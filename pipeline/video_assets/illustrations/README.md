# SlideShift illustration library

This folder stores SVG files locally in the backend repository. It is a
starter collection for Illustrated explainer. The narration planner may
choose from up to three matching assets per section. The player embeds
verified files from this folder and can work offline after generation.

| Folder | Examples |
| --- | --- |
| `math/` | Powers notation, cubes, areas, fractions, and Euclid's proof |
| `healthcare/` | Anatomy, heart circulation, examination, and first aid |
| `science/` | Animal cells, atoms, the microscope, and lab equipment |
| `computing/` | Code, robotics, data storage, and networks |
| `environment/` | Weather, Earth, energy, and material cycles |
| `processes/` | Feedback, decisions, timelines, and trends |

[catalog.json](catalog.json) records each file's stable ID, category, image
type, teaching tags, creator, source, license, and SHA256 checksum. The
original files were downloaded and checked for scripts, event handlers,
and remote references. Use the catalog ID to identify a stored image.

The outline icons come from [Tabler Icons version 3.44.0](https://github.com/tabler/tabler-icons/tree/v3.44.0).
Keep the [MIT license notice](LICENSE-TABLER.txt) when redistributing them.
The Wikimedia diagrams retain their original artwork and individual
credits. The renderer currently uses MIT, CC0 and public domain assets.
The heart circulation diagram with CC BY terms remains in the catalog
for use with visible credits.
The [CC0 dedication](https://creativecommons.org/publicdomain/zero/1.0/)
and [CC BY 2.5 license](https://creativecommons.org/licenses/by/2.5/)
are linked here for reference.

The cube and superscript assets are visual cues for a powers scene. A
dedicated animation can use them alongside a step by step explanation of
repeated multiplication.
