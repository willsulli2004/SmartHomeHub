# M07 — Report and wrap-up
Status: in review   Branch: `milestone/M07-report-and-wrap-up`   PR: https://github.com/willsulli2004/SmartHomeHub/pull/14

## Goal
The material for the CpE417 final report, due December 10th, 2026, and the milestone list brought up
to date.

This milestone was planned as "Demo hardening and report". On November 30th, 2026 Will removed the
demo parts: the live demo was done, and the rest is shown in use on the home network. The offline
demo mode (M6d) was dropped the same day.

## What was built
**Report material** (`docs/report/`, new):
- `README.md` — what each file holds, how to view the diagrams, and the project's numbers at a glance.
- `architecture.md` — a diagram of the parts, each part's job, the design choices and the reasons for
  them, the hardware of the satellite and the robot with their built-in limits, and where the code
  lives.
- `data-flow.md` — step-by-step diagrams for a spoken command or question and for a full alarm with
  the robot; timers; setting alarms; every way an alarm can stop; what the analytics service adds;
  the MQTT topics; how the robot steers; how each device is updated.
- `milestones.md` — for each milestone: the goal, what was built, what was found. Ends with what was
  learned.
- `test-results.md` — the automated checks by area, hardware results by milestone, every problem the
  hardware tests found with its cause and fix, what was not tested or finished, and the known limits.

**Housekeeping:**
- `docs/MILESTONES.md` — M6, M6b and M6c set to `merged` and a duplicated M6c row removed. M6d
  marked `dropped`, with a new status value for it. M7 renamed and rewritten to match what it became.
  The failure cases cut from M7 added to the backlog.
- `docs/milestones/M06-robot-link.md` — status `merged`; Will's confirmation that its remaining
  checks passed.
- `docs/milestones/M06b-robot-firmware.md`, `M06c-robot-navigation.md` — status `merged`.
- `docs/milestones/M07-report-and-wrap-up.md` — new. This doc.

No firmware, Home Assistant configuration or Python code changed.

## How it connects to the rest of the project
It summarises the ten milestone docs, the MQTT contract (`docs/robot-integration.md`) and the
navigation guide (`docs/robot-navigation.md`). Those remain the full record. Nothing depends on the
report folder.

## How to deploy
Nothing to back up, flash or install. To read it:

    git fetch
    git checkout milestone/M07-report-and-wrap-up

Open `docs/report/README.md`. The diagrams are drawn on GitHub; in PyCharm they need the Markdown
preview's Mermaid extension switched on.

**The hub's firmware.** `sat-hub-v6` (0.6.0) is the last tagged build. If the demo-mode build 0.7.0
was flashed for the demo, the hub is still running it, untagged. To put the tagged build back:

    git checkout sat-hub-v6
    .\.venv\Scripts\esphome.exe run firmware/satellite/sat-hub.yaml --device sat-hub.local
    git checkout main

**Optional, once this is merged:** mark the state the report describes, so it can always be found:

    git checkout main
    git pull
    git tag -a cpe417-report -m "Project state described in the CpE417 report"
    git push origin cpe417-report

## How to test
There is no hardware to test. This is a read-through, and Will is the only one who can do it.

1. **Diagrams.** Open `architecture.md` and `data-flow.md` on GitHub. **Pass: three diagrams draw,
   with no error box in their place.**
2. **Facts.** Read `milestones.md` and `test-results.md` against what actually happened. **Pass:
   nothing claims a test passed that did not, and nothing important is missing.** The rows most
   worth checking, because they rest on a short answer or on Claude's reading of a log:
   - M6 "Passed", from Will's "yes" on November 30th
   - M6b "Passed", and the note that the stop time was not measured again
   - M1's result, which is taken from the milestone doc's own checklist
3. **Dates.** M2 to M5 are recorded in their docs as tested on November 23rd. **Pass: the report
   uses dates Will is happy with.**
4. **The report's own format.** **Pass: the sections the course asks for can each be filled from
   these files.** If one cannot, tell Claude which.

Checks Claude ran:
- `pytest`: 254 passed.
- The satellite and robot compile checks, to confirm the figures quoted in the report.
- Every figure in the report was taken from a milestone doc, the code or a command's output, not
  from memory.
- Not checked: how the diagrams look when drawn. Claude wrote them and cannot see them.

## Deviations from the plan
- **The demo script and the failure-case checklist were not written** (Will's decision, above).
- **The report's required format is not known.** Will gave the due date but not a template, so the
  material is plain Markdown arranged by topic.
- **Diagrams are Mermaid text, not image files.**

## Known limitations / follow-ups
- **It is source material, not the report.** The wording is plain and factual; the report's own
  introduction, discussion and conclusions are Will's to write.
- **No photos, screenshots or measurements.** Pictures of the hub, the robot, the dashboards and the
  LiDAR viewer would have to be taken by Will.
- **No component costs or schematic.** Neither is in the repo.
- **What the report cannot claim** is listed in `test-results.md` under "What was not tested, or not
  finished". The largest item is the robot's driving.
- **Phase A is otherwise complete.** What is left over is in the backlog in `docs/MILESTONES.md`;
  Phase B starts at M8.
