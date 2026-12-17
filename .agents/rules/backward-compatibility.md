---
trigger: always_on
description: Prioritize features, clean design, and ease of use over backward compatibility with old save files during pre-1.0 development.
---

# Pre-1.0 Backward Compatibility Policy

Gracie Blue is in active pre-1.0 development:
- **Backward compatibility is nice-to-have, not required.** When keeping old `.gracie` project files or SQLite library schemas loadable is trivial (e.g., adding a new field with a sensible default), go ahead and do it.
- **Never sacrifice features, ease of use, or clean architecture** to support old save files or legacy schema formats.
- If a feature or UX improvement is cleaner, simpler, or more capable with a breaking `.gracie` or schema change, **prefer the better design** — note the breaking change in your summary/docs and regenerate `examples/*.gracie` (via `scripts/generate_examples.py`) if needed.
