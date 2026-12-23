#!/usr/bin/env bash
# Confirms nothing tagged/labelled lab=<slug> remains after destroy. Runs in destroy.yml (and by
# hand during /new-lab step 6) with the destroy identity already authenticated. Never run it
# against anything but the sandbox account/project.
# Usage: tools/verify_teardown.sh aws <slug> <region> | gcp <slug> <project>
# Polls for up to 10 minutes: tagging and asset indexes lag deletes by a few minutes.
set -euo pipefail

cloud=${1:?cloud}
slug=${2:?slug}
where=${3:?region or project}
deadline=$((SECONDS + 600))

list() {
  case "$cloud" in
    aws)
      # Regional resources, plus global ones (IAM, CloudFront…) indexed in us-east-1.
      for region in "$where" us-east-1; do
        aws resourcegroupstaggingapi get-resources --region "$region" \
          --tag-filters "Key=lab,Values=$slug" \
          --query 'ResourceTagMappingList[].ResourceARN' --output text
      done | tr '\t' '\n' | sed '/^$/d' | sort -u
      ;;
    gcp)
      gcloud asset search-all-resources --scope="projects/$where" \
        --query="labels.lab=$slug" --format='value(name)'
      ;;
    *)
      echo "unknown cloud: $cloud" >&2
      exit 2
      ;;
  esac
}

while :; do
  remaining=$(list)
  if [ -z "$remaining" ]; then
    echo "teardown verified: no resources tagged lab=$slug in $cloud ($where)"
    exit 0
  fi
  if [ "$SECONDS" -ge "$deadline" ]; then
    echo "::error::resources still tagged lab=$slug after destroy:"
    echo "$remaining"
    exit 1
  fi
  sleep 30
done
