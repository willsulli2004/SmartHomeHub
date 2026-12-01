# Report material

Source material for the CpE417 final report (due December 10th, 2026). Each file stands on its own, so
sections can be copied into the report in whatever order it needs.

| File | What it holds |
|---|---|
| [architecture.md](architecture.md) | What the system is made of: a diagram, each part's job, the hardware, and the design choices behind it. |
| [data-flow.md](data-flow.md) | What happens, step by step, for a spoken command, a question, a timer and a full alarm with the robot; the MQTT topics. |
| [milestones.md](milestones.md) | What each milestone set out to do, what was built, and where it ended up. |
| [test-results.md](test-results.md) | What was tested, how, and the result; and what was not tested. |

## How to read it
- **Diagrams** are written in Mermaid. GitHub draws them on the page; PyCharm's Markdown preview
  draws them once its Mermaid extension is switched on. To get an image for a document, open the
  file on GitHub and take a screenshot, or paste the diagram's text into a Mermaid editor.
- **Every claim about hardware behaviour comes from Will's reported tests,** recorded in the milestone
  docs in `docs/milestones/`. Where something was built but not confirmed on the hardware, it says so.
- **Dates and details** are as recorded in those docs and in the git history. The milestone docs
  remain the fuller record; these files summarise them.

## Numbers at a glance
| | |
|---|---|
| Milestones merged | M0 to M6c, ten in all (M6d was dropped) |
| Satellite firmware | ESPHome 2026.11.0, version 0.6.0, tagged `sat-hub-v6` |
| Automated checks | 254, all passing: 159 Home Assistant, 61 analytics, 17 mock robot, 17 robot tools |
| MQTT topics in the contract | 7, plus 3 for development |
| Devices | the hub (ESP32-S3), the robot (ESP32-S3), a mini PC running Home Assistant |
