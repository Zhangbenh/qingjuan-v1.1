"""Old ZIP import and photo-recognition HTTP routes stay in the codebase but are closed.

Set the matching flag to True to restore the previous HTTP behavior without rewriting handlers.
"""

LEGACY_IMPORT_HTTP_ENABLED = False
LEGACY_RECOGNITION_HTTP_ENABLED = False

DISABLED_IMPORT_OPERATIONS = frozenset({"A55", "A69", "A70", "A71", "A72"})
DISABLED_RECOGNITION_OPERATIONS = frozenset({"A62", "A63", "A64", "A65", "A66"})
