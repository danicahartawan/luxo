#!/bin/bash
# Squash all history into one clean commit and force push
# Usage: bash push_to_github.sh

set -e

echo "=== Squashing history and pushing to GitHub ==="

git config user.email "me100@luxo.local"
git config user.name "Luxo Lamp"

# Create a brand new branch with no history
git checkout --orphan clean_main
git add -A

# Single clean commit
git commit -m "LeLamp MicroPython firmware — ELEGNT expressive robot lamp"

# Replace main with this clean branch
git branch -D main 2>/dev/null || true
git branch -m clean_main main

REPO="github.com/danicahartawan/luxo.git"

if git push "https://danicahartawan:${GITHUB}@${REPO}" HEAD:main --force 2>/dev/null; then
  echo ""
  echo "Done! One clean commit at https://github.com/danicahartawan/luxo"
  exit 0
fi

if git push "https://x-access-token:${GITHUB}@${REPO}" HEAD:main --force; then
  echo ""
  echo "Done! One clean commit at https://github.com/danicahartawan/luxo"
  exit 0
fi

echo "Push failed — check token permissions"
