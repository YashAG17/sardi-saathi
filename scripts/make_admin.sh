#!/usr/bin/env bash
# Makes an existing account a coordinator (admin). Run in AWS CloudShell AFTER the person
# has signed up on the website and verified their email.
#   bash scripts/make_admin.sh your_username      (the username you picked at sign-up)
set -euo pipefail
EMAIL="${1:?Give the username of the account to make admin}"
STACK="${STACK:-sardi-saathi}"
POOL=$(aws cloudformation describe-stacks --stack-name "$STACK" \
  --query "Stacks[0].Outputs[?OutputKey=='UserPoolId'].OutputValue" --output text)
aws cognito-idp admin-add-user-to-group --user-pool-id "$POOL" --username "$EMAIL" --group-name admin
echo "$EMAIL is now an admin. Log out and log in again on the website to see the Admin portal."
