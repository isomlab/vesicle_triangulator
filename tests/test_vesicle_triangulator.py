"""Smoke tests: the package imports, the app class is intact, and main() is wired.

The GUI itself is not instantiated -- constructing a Tk root needs a display. These
tests cover the packaging seam that migration could break.
"""

import importlib
import inspect


def test_package_imports():
    import vesicle_triangulator

    assert vesicle_triangulator.__version__


def test_gui_module_and_entry_point():
    gui = importlib.import_module("vesicle_triangulator.gui")
    assert callable(gui.main)
    assert inspect.isclass(gui.ImageTriangulatorApp)


def test_dependencies_present():
    import cv2  # noqa: F401
    import numpy  # noqa: F401


def test_license_header_is_mit():
    """The source was MPL-2.0 when staged on the website; the repo is MIT."""
    from pathlib import Path

    src = (Path(__file__).resolve().parent.parent
           / "src" / "vesicle_triangulator" / "gui.py").read_text()
    assert "MIT License" in src
    assert "Mozilla Public" not in src
