#!/usr/bin/env bash
# Writes your stack's settings into frontend/dist/config.js and makes frontend.zip for
# "Amplify > Deploy without Git". Run in AWS CloudShell after `sam deploy`.
set -euo pipefail
cd "$(dirname "$0")/.."
STACK="${STACK:-sardi-saathi}"
out() { aws cloudformation describe-stacks --stack-name "$STACK" \
  --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" --output text; }
API=$(out ApiUrl); POOL=$(out UserPoolId); CLIENT=$(out UserPoolClientId); REGION=$(out Region)
cat > frontend/dist/config.js <<CFG
window.SARDI_CONFIG = {
  mode: 'cognito',
  apiUrl: '$API',
  region: '$REGION',
  userPoolId: '$POOL',
  userPoolClientId: '$CLIENT',
  banners: [],
};
CFG
cp frontend/dist/config.js frontend/public/config.js
rm -f frontend.zip
(cd frontend/dist && zip -qr ../../frontend.zip .)
echo "config.js written for $API"
echo "Created frontend.zip - download it and upload it in Amplify (Deploy without Git)."
