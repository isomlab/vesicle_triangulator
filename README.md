# vesicle_triangulator

Reconstruct the **topology of vesicle-transfer events** from 2D coordinate data.

Give it the coordinates extracted from thresholded two-channel images and it builds a
2D Delaunay triangulation (via the 3D convex-hull down-projection method), then emits
the triangulated mesh both as a visualization overlay and as a formatted Excel report.
Designed for quantifying vesicle transfer between cells and characterizing vesicular
neighbourhoods.

## Install & run

**Most people: just use the launcher — no typing.**

- **macOS:** in the `launchers` folder, double-click **`Launch Vesicle Triangulator.command`**
- **Windows:** double-click **`launchers\Launch Vesicle Triangulator.bat`**

The first launch sets everything up on its own (it needs
[Miniforge](https://conda-forge.org/download/) — a free, one-time install; brand new to
this? see the [install-from-scratch guide](docs/INSTALL.md)); after that it opens
straight away. Step-by-step, including how to download the code:
**[getting started](docs/getting_started.md)**.

This is a **public** repository, so nothing here needs a GitHub account.

<details>
<summary><b>Prefer the command line?</b> — conda or pip</summary>

```bash
# conda (its Python includes the GUI toolkit, and OpenCV comes from conda-forge):
conda env create -f environment.yml
conda activate vesicle_triangulator
vesicle-triangulate-gui

# or plain pip, from a clone (needs a Python that already has tkinter):
pip install -e .
```

Requires Python ≥ 3.9, `numpy`, `opencv-python`, `pillow`, `pandas`, `openpyxl` and `matplotlib`.

</details>

## Example data

`examples/` holds sample input from the lab's own imaging, enough to try the pipeline
end to end.

## Vendored geometry

The triangulation uses two Isom Lab modules, `compGeometry` and `convexHull3D_2_1`,
vendored under `src/vesicle_triangulator/_vendor/` so the tool installs as one unit.

`convexHull3D_2_1` is the variant this tool imports; it differs substantially from the
canonical `convexHull3D_2_0` used elsewhere in the lab, so it is vendored exactly rather
than substituted. Note that neither module was ever staged alongside the script on the
website — the published copy could not run without them.

## Layout

```
src/vesicle_triangulator/    the application (gui.py)
launchers/     double-click launchers (macOS .command, Windows .bat)
examples/      sample input
docs/          install and getting-started guides
tests/         packaging smoke tests
```

## Provenance

Extracted from the script previously staged on the Isom Lab website. The analysis code
is unchanged; packaging added a `main()` entry point, declared the dependencies the
script actually imports (the staged `3rd_party_requirements.txt` listed only `cv2` and
`numpy`), and relicensed the file header from MPL-2.0 to MIT to match the rest of the
lab's tools.

The version used for the associated manuscript is preserved at the
[`nature-code-2026`](https://github.com/dangerisom/Isom-Lab/tree/nature-code-2026) tag
of the website repository.

## License

MIT © Daniel G. Isom (Isom Lab)
