<p align="center">
  <img src="src/printed_edges/assets/icon.png" alt="Printed Edges icon" width="128">
</p>

# Printed Edges

A desktop app for adding image-based painted/sprayed-edge bleed borders to book interior PDFs. When your book is printed, bound, and trimmed, the **top**, **fore-edge**, and **bottom** edges display your wraparound or per-edge artwork.

---

## Getting Started on Windows (No Coding Required)

You do **not** need Python or any developer tools to run Printed Edges on Windows.

1. Open the **[Releases](https://github.com/benland100/printed-edges/releases)** page on GitHub (or click **Releases** in the right-hand sidebar).
2. Under the latest release, click **`PrintedEdges.exe`** to download it.
3. Move `PrintedEdges.exe` anywhere convenient (for example, your **Desktop** or **Documents** folder) and double-click it to open the app.
   - *Tip: The first launch takes a few seconds while the standalone app unpacks itself.*

### If Windows Defender SmartScreen Pops Up

Because `PrintedEdges.exe` is an independent open-source app without a paid Microsoft code-signing certificate, Windows may show a blue **"Windows protected your PC"** warning the first time you run it:

1. Click **More info**.
2. Click **Run anyway**.

Windows will remember your choice for future launches.

---

## How to Use Printed Edges

1. **Open your Book PDF**: Click **Open Book PDF…** and select your book's interior PDF.
   - If your PDF already includes print bleed (`TrimBox`), Printed Edges detects it automatically. Otherwise, uncheck **PDF already includes bleed** to have bleed added outward.
2. **Enter Book Thickness & Bleed**:
   - Choose **Inches (`in`)** or **Millimeters (`mm`)** and enter the finished book block thickness (from your printer's spine-width calculator or caliper measurement).
   - Adjust **Color Inside Cut** (how far the edge color extends inward past the trim line so slight cutting shifts never leave white slivers).
3. **Choose Edge Artwork**:
   - **1 Wraparound Image**: Supply one continuous strip ordered **Top → Fore-edge → Bottom**.
   - **3 Separate Images**: Supply separate images for the Top, Fore-edge, and Bottom edges.
   - Use **Scaling**, **Crop Offset**, **Rotate 90°**, and **Flip H/V** while checking the live **3D Book Block Preview** (drag to rotate, scroll to zoom) and **Page Preview**.
4. **Export**: Pick a **Strip DPI** (300 DPI is standard for print) and click **Export Painted PDF…**.

---

## Installing on Linux (with `pip`)

Requires Python 3.11 or newer.

### Option A: Install directly from GitHub (recommended with `pipx` or a virtual environment)

Using `pipx` (keeps dependencies isolated and puts `printed-edges` on your `PATH`):

```bash
pipx install "git+https://github.com/benland100/printed-edges.git"
printed-edges
```

Or using a standard Python virtual environment:

```bash
python3 -m venv ~/.venvs/printed-edges
~/.venvs/printed-edges/bin/pip install "git+https://github.com/benland100/printed-edges.git"
~/.venvs/printed-edges/bin/printed-edges
```

### Option B: Install from a local clone or downloaded `.whl`

```bash
pip install .
# or from a GitHub Release wheel:
pip install printed_edges-*.whl
```

Then launch the app from any terminal:

```bash
printed-edges
```

> **Note for minimal Linux installs**: PySide6/Qt 6 uses standard system graphics libraries (on Debian/Ubuntu, if Qt fails to start, install `libegl1` and `libxcb-cursor0`).

---

## Features

- **1 Wraparound Image or 3 Separate Images**: Supply one continuous strip (Top → Fore-edge → Bottom) or separate images for each edge.
- **Flexible Fit & Crop Modes**: Scale Both (Stretch), Fit Width (Crop Height), or Fit Height (Crop Width), plus crop offset, 90° rotation, and horizontal/vertical flip.
- **Book Thickness & Sheet Caliper**: Enter total book thickness (`in` or `mm`) and automatically infer per-sheet thickness from page count.
- **Bleed & Nominal Cut Control**: Works with PDFs that already include bleed (with auto-detection from PDF `TrimBox`), or adds bleed outward. Color extends from the outermost edge to a configurable depth inside the nominal cut with 45° mitered corners.
- **Live Previews**:
  - Interactive rotatable **3D Book Block** preview showing true physical proportions and sheet-level quantization.
  - On-the-fly **Page Preview** with recto/verso mirroring and toggleable nominal cut & inward depth guides.

---

## Development & Publishing Releases

### Local Development

```bash
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest -v
printed-edges
```

### Building `PrintedEdges.exe` Locally on Windows

On Windows with Python 3.11+:

```bat
build_windows.bat
```

This creates a standalone executable at `dist\PrintedEdges.exe`.

### Publishing a GitHub Release

GitHub Actions (`.github/workflows/ci-release.yml`) automatically runs tests on Linux and Windows and builds `PrintedEdges.exe` on every push and pull request.

To publish a new Release with `PrintedEdges.exe` and Python `.whl`/`.tar.gz` packages attached:

```bash
git tag v0.1.0
git push origin v0.1.0
```

GitHub Actions will test, build, and automatically create the **v0.1.0** release on the **Releases** page.

## License

GPLv3 — see [LICENSE](LICENSE).
