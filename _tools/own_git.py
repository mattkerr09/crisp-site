"""Import this before a test starts git. A push from a linked worktree hands its hook GIT_DIR, and git obeys it over the folder a
test works in, so a test's throwaway commits landed in the real repository (2026-12-27)."""
import os

NAMES = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY", "GIT_PREFIX")
for name in NAMES:
    os.environ.pop(name, None)
