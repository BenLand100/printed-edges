"""Application entry point for Printed Edges."""

from __future__ import annotations

from pathlib import Path
import sys

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from printed_edges.ui.main_window import MainWindow


def _find_icon_path() -> Path | None:
    """Locate the bundled application icon in both source/wheel and PyInstaller builds."""
    candidates: list[Path] = []
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        meipass = Path(getattr(sys, "_MEIPASS"))
        candidates.append(meipass / "printed_edges" / "assets" / "icon.png")
        candidates.append(meipass / "assets" / "icon.png")
    candidates.append(Path(__file__).resolve().parent / "assets" / "icon.png")

    for path in candidates:
        if path.is_file():
            return path
    return None


def main() -> int:
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "printed-edges.app"
            )
        except Exception:  # noqa: BLE001
            pass

    app = QApplication(sys.argv)
    app.setApplicationName("Printed Edges")
    app.setDesktopFileName("printed-edges")
    app.setStyle("Fusion")

    icon_path = _find_icon_path()
    if icon_path is not None:
        app.setWindowIcon(QIcon(str(icon_path)))

    window = MainWindow()
    window.show()

    if len(sys.argv) > 1:
        arg_path = Path(sys.argv[1])
        if arg_path.is_file() and arg_path.suffix.lower() == ".peproj":
            window.load_project_file(str(arg_path))

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
