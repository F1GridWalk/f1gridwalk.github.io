#!/bin/bash
# Pages の反映を見張る。失敗（タイムアウト等）なら空コミットで再実行（最大3回）。
cd /home/claude/f1gridwalk.github.io
R=F1GridWalk/f1gridwalk.github.io
for try in 1 2 3; do
  sha=$(git rev-parse HEAD | cut -c1-8)
  for i in $(seq 1 90); do
    line=$(gh api "repos/$R/actions/runs?per_page=10" --jq ".workflow_runs[]|select(.name==\"pages build and deployment\" and (.head_sha|startswith(\"$sha\")))|[.status,.conclusion]|@tsv" 2>/dev/null | head -1)
    st=$(echo "$line"|cut -f1); co=$(echo "$line"|cut -f2)
    if [ "$st" = "completed" ]; then
      echo "$(date +%H:%M:%S) latest: $sha completed $co"
      if [ "$co" = "success" ]; then echo DONE; exit 0; fi
      break
    fi
    sleep 20
  done
  echo "$(date +%H:%M:%S) retry $try"
  git pull -q --rebase && git -c user.name=Claude -c user.email=noreply@anthropic.com commit -q --allow-empty -m "Pages の再実行

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: ${CLAUDE_SESSION_URL:-}" && git push -q
done
echo "FAILED"
