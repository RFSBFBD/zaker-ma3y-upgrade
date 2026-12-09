"""Medical knowledge layer: approved reference sources, retrieval over them, and per-sentence attribution.

The rule this package exists to enforce: a medical answer is only allowed to state what is written in the
student's own content or in a published, licensed, credited reference source, and every sentence must carry
the reference it came from. Anything else abstains with a plain sentence instead of guessing.
"""
