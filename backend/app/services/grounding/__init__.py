"""Grounding layer: turns stored visual evidence into bounded, honest answer inputs.

Not a model. It decides WHICH evidence may support an answer (session-scoped,
fresh vs historical, bounded), detects changes, and treats OCR text as
untrusted data. Providers (deterministic or a real local model) consume it.
"""
