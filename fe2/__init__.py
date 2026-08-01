"""Prototype 2. An append-only action log, and everything else derived from it.

Prototype 1's post-mortem is in AUTOPSY.md; the design this implements is in
DESIGN-actionlog.md. The short version: state that is both stored and
computable will drift, so nothing here stores what it can fold.
"""
