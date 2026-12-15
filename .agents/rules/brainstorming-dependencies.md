---
trigger: always_on
description: Proactively suggest worthwhile ideas that require new dependencies during brainstorming, paired with a quick pros/cons analysis.
---

# Brainstorming & New Dependencies

When brainstorming features, UX improvements, or architectural approaches:
- **Do not self-censor promising ideas** just because they fall outside the current dependencies (`PySide6`, `Pillow`, standard library / SQLite). If an external library or tool would unlock a meaningfully better capability, accuracy improvement, or cleaner workflow, bring it up explicitly.
- **Pair every dependency suggestion with a concise Advantages vs. Drawbacks analysis** covering:
  - **Advantages:** What concrete user-facing capability, quality boost, or engineering simplification it enables compared to a pure-Python/Qt/Pillow fallback.
  - **Drawbacks:** Impact on 3-OS PyInstaller bundle size (`Windows`/`macOS`/`Linux`), prebuilt binary wheel availability (Python 3.13 across all 3 platforms), license compatibility with **GNU GPLv3 (`GPL-3.0-or-later`)**, and runtime/maintenance complexity.
- **Wait for explicit user approval** before adding the dependency to `pyproject.toml`, updating `uv.lock`, or importing it into production code.
