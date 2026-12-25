#!/usr/bin/env python3
"""Compatibility entry point for the HTML slide deck builder."""
from build_deck import main, render_deck

__all__ = ["main", "render_deck"]

if __name__ == "__main__":
    raise SystemExit(main())
