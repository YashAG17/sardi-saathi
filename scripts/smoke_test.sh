#!/usr/bin/env bash
# Quick check that the live API works. Usage: bash scripts/smoke_test.sh <ApiUrl>
set -euo pipefail
API="${1:?Give your API URL}"; API="${API%/}"
echo "1) Public stats (expect numbers):"; curl -sS "$API/public/stats"; echo
echo "2) Report without login (expect Unauthorized):"
curl -sS -X POST "$API/citizen/reports" -H 'Content-Type: application/json' \
  -d '{"text":"teen log hain, kambal chahiye","pin":"302017"}'; echo
echo "3) Admin route without login (expect Unauthorized):"; curl -sS "$API/admin/cases"; echo
