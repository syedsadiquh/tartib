"""Seed data: the default values themselves and the idempotent writer.

Import the modules directly (``scheduler.seed.defaults``, ``scheduler.seed.seeder``).
This package's ``__init__`` stays empty on purpose: the seeder imports the settings
models, which import the defaults, and re-exporting here would create a cycle.
"""
