# Third-Party Licenses & Notices

Gracie Blue is built on top of open-source libraries. Compiled binary
distributions bundle these libraries dynamically so their respective license
terms remain satisfied.

---

## PySide6 / Qt for Python
- **License:** GNU Lesser General Public License v3.0 (LGPL-3.0)
- **Website:** https://doc.qt.io/qtforpython-6/
- **Source Code:** https://code.qt.io/cgit/pyside/pyside-setup.git/
- **LGPLv3 Dynamic-Linking Notice:** Official Gracie Blue release packages
  distribute Qt and PySide6 as dynamically linked shared libraries (`.dll`,
  `.dylib`, `.so`) inside the application directory rather than statically
  linked into a single monolithic binary, allowing users to inspect or replace
  those shared libraries in accordance with the LGPLv3.
- **QtPdf / PDFium:** Built-in `PySide6.QtPdf` rendering support (backed by
  PDFium under Apache-2.0 / BSD-3-Clause terms) is included dynamically for
  direct PDF pattern page tracing.

## OpenCV (`opencv-python-headless`)
- **License:** Apache License 2.0 (Apache-2.0)
- **Website:** https://opencv.org/
- **Source Code:** https://github.com/opencv/opencv-python

## Pillow (Python Imaging Library Fork)
- **License:** MIT-CMU (Historical Permission Notice and Disclaimer / Pillow License)
- **Website:** https://python-pillow.org/
- **Source Code:** https://github.com/python-pillow/Pillow

## NumPy
- **License:** BSD 3-Clause License (BSD-3-Clause)
- **Website:** https://numpy.org/
- **Source Code:** https://github.com/numpy/numpy

## Shapely & GEOS
- **License:** BSD 3-Clause License (Shapely) and GNU Lesser General Public License v2.1 (GEOS)
- **Website:** https://shapely.readthedocs.io/
- **Source Code:** https://github.com/shapely/shapely

## Python Standard Library & CPython Runtime
- **License:** Python Software Foundation License v2 (PSF-2.0)
- **Website:** https://www.python.org/
