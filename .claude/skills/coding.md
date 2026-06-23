# Code Style & Syntax Standards

# When to Activate
    Writing new Python code
    Reviewing Python code
    Refactoring existing Python code
    Designing Python packages/modules

## 1. Style & Formatting (PEP 8)

- **4 spaces** per indent, never tabs.
- **79 chars** max line length (72 for docstrings/comments).
- **2 blank lines** around top-level definitions; **1** between methods.
- **Import order**: stdlib → third-party → local, separated by blank lines. No wildcard imports.
---

## 2. Naming Conventions
| Construct       | Convention          | Example              |
|-----------------|---------------------|----------------------|
| Module          | `snake_case`        | `data_utils.py`      |
| Class           | `PascalCase`        | `UserProfile`        |
| Exception       | `PascalCase + Error`| `ValidationError`    |
| Function/Method | `snake_case`        | `calculate_total()`  |
| Variable        | `snake_case`        | `user_count`         |
| Constant        | `UPPER_SNAKE_CASE`  | `MAX_RETRIES = 3`    |
| Private         | `_leading_underscore`| `_internal_cache`   |
| Dunder          | `__name__`          | `__init__`, `__str__`|

---

## 3. Type Hints (PEP 484/526/604)
Always annotate function signatures. Use `from __future__ import annotations` for forward refs.

## 4. Docstrings (Google Style)
Always add Docstring in the start of the function
---

## 5. Code Comments
Comment the **WHY**, not the **WHAT**. Use `TODO`/`FIXME`/`HACK`/`NOTE` with ticket refs.
Don't comment self-documenting code — let good names speak.
---

## 6. Comprehensions & Generators
use Comprehensions & Generators where it is useful but avoid it where logic is more complex
# If logic is complex, use a plain loop instead
---
