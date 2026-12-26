# Manta · Nonplanar 3D printing

Explore how a nozzle could follow a shallow curved surface. Compare a conventional layer map with straight XYZ passes or a continuous spiral on an eye, belly, badge or other small insert.

**[Download Manta 0.3.0](https://github.com/zjenia-tech/manta-nonplanar/releases/download/v0.3.0/Manta-0.3.0.zip)** · [Interactive V6 demo](https://github.com/zjenia-tech/manta-nonplanar/releases/download/v0.3.0/Manta-V6-Demo.html) · [Offline STL viewer](https://github.com/zjenia-tech/manta-nonplanar/releases/download/v0.3.0/OPEN-FIRST.html) · [Release and checksums](https://github.com/zjenia-tech/manta-nonplanar/releases/tag/v0.3.0)

## Try it in a browser

Download either HTML file and open it in a desktop browser with JavaScript enabled. Both work offline without a ChatGPT account.

| What you want to see | What to open |
| --- | --- |
| A complete V6 example | **Manta-V6-Demo.html** shows a synthetic dome. Select **V6 stages → Spiral** to see all 41 finishing turns. Zoom in with **Center** or inspect the return to the rim with **Descent**. |
| Your own STL | **OPEN-FIRST.html** lets you choose **Open STL**, explore the slopes and sketch generic paths. Use **Save brief** to share measurements or **Save map** for a surface preview. Planning V6 on a new part requires the original STL and Python. |

[![Interactive preview of the V6 finishing spiral on a sample dome, with its height profile and head assumptions](Manta-preview.png)](https://github.com/zjenia-tech/manta-nonplanar/releases/download/v0.3.0/Manta-V6-Demo.html)

## Use the skill

Download **Manta-0.3.0.zip** from the release. The ZIP contains one `manta` folder with [SKILL.md](SKILL.md), the viewer, scripts, references and experimental OrcaSlicer plugin.

If your ChatGPT account supports custom skills, open **Plugins → Skills → Add → Upload from your computer** and select the ZIP. Availability and menus can vary by workspace. See [Skills in ChatGPT](https://help.openai.com/en/articles/20001066-skills-in-chatgpt). Other compatible tools can use the extracted `manta` folder in their skills directory. Running the planner requires access to Python and its dependencies.

Attach one STL in millimeters, with the flat face down. Try this prompt with your actual printer and nozzle.

> @manta Compare V6 with straight passes on this insert for my X1 Carbon with a 0.4 mm nozzle. Show the interactive previews, explain the center finish and flag any assumed clearances. If V6 stops, explain why.

## Run locally with Python

Use Python 3.12 in a virtual environment. Start in the extracted `manta` folder or the repository root. Use a fresh output folder for each run.

```sh
python -m pip install -r scripts/requirements-v6.txt
python scripts/examples.py examples
python scripts/manta.py preview examples/dome.stl --style v6 --printer X1C --nozzle 0.4 --out dome-study
python scripts/manta.py preview examples/dome.stl --style lines --printer X1C --nozzle 0.4 --out line-study
```

Open `preview.html` in each output folder. Read `summary.json` for warnings and the V6 decision. Replace the sample path with your STL to try your own part. If the planner stops, check `v6.reason`. Use `--stack` with V6 to include all above-base centerlines.

To inspect a previously sliced G-code file or a single-plate sliced 3MF, run `python scripts/inspect_job.py JOB --out report.json`. This checks selected commands and metadata without contacting a printer.

## Which parts and printers fit?

- **V6** targets one closed solid insert with a flat base, near-vertical rim and one gently curved top. Initial checks include 12–48 mm spans on both XY axes. Holes, multiple peaks and steep transitions can rule a part out. See [V6 workflow and limits](references/v6.md).
- **Printer screening** covers 16 Bambu Lab and 94 Creality model or revision entries. It checks available dimensions and restrictions. [Printer records and sources](references/printers.md) describe the limits. A catalog entry alone cannot establish toolhead clearance.
- **Physical trials** on an X1 Carbon included a V6 oval and rounded triangle. The white frog comparison in the [print review](https://github.com/zjenia-tech/Non-Planar-OrcaSlicer-Plugin/tree/e245970d375de0a26e0d9d10f52adb8aa0927e42/print-review) shows V5 on the left and conventional layers on the right. The V6 frog was evaluated in software.

## Before printing

**The demo and preview CSV files are simulations.** They omit machine commands. The default V6 head dimensions are assumptions. Measure the actual print head and review clearance, descent, flow and the final lift before considering a physical test.

The bundled experimental V6 workflow for machine files targets OrcaSlicer 2.5.4, an X1 Carbon with a 0.4 mm nozzle, Bambu PLA Basic and Textured PEI. Read the [setup and export checks](references/v6.md#use-the-matching-orca-plugin-for-a-machine-file) first. Back up your existing Non-planar plugin and settings because the trial build uses the same installation key. Supervise trials and stop on rubbing, lifting or buildup.

## Source and credits

Manta integrates Continuous Solid Spiral V6 with the [Non-planar plugin by AnteDfff5](https://github.com/AnteDfff5/Non-Planar-OrcaSlicer-Plugin). The bundled contributor build `3bccc47` is tracked in [upstream pull request #3](https://github.com/AnteDfff5/Non-Planar-OrcaSlicer-Plugin/pull/3). The plugin credits Claude as co-author and includes icons from OrcaSlicer. See the [notice, source revision and build hash](assets/orca/NOTICE.txt) and [corresponding source and tests](https://github.com/zjenia-tech/Non-Planar-OrcaSlicer-Plugin/tree/d885ded5ee2dc73d7766beb0ade8b626a77a57cf).

Released under [AGPL-3.0-or-later](LICENSE), without warranty.
