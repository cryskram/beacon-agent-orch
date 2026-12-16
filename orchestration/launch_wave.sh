#!/usr/bin/env bash
# usage: launch_wave.sh "<tab title>" spec1:model1 [spec2:model2 ...]  (max 4; 2x2 grid of pi panes in one tab)
set -u
O=${ORCA:-orca-ide}
RUN=${RUN:?set RUN to your orca run id}
WT=path:${REPO:-$PWD}
SPECS=${REPO:-$PWD}/orchestration/specs
title=$1; shift
handle() { grep -oE 'term_[0-9a-f-]{36}' | head -1; }
cmd() { echo "cd ${REPO:-$PWD} && pi --model opencode-go/$1"; }

pairs=("$@"); n=${#pairs[@]}
m() { echo "${pairs[$1]#*:}"; }
declare -a H
H[0]=$($O terminal create --environment local --worktree "$WT" --title "$title" --command "$(cmd "$(m 0)")" --focus --json | handle)
[ "$n" -gt 1 ] && H[1]=$($O terminal split --environment local --terminal "${H[0]}" --direction horizontal --command "$(cmd "$(m 1)")" --json | handle)
[ "$n" -gt 2 ] && H[2]=$($O terminal split --environment local --terminal "${H[0]}" --direction vertical --command "$(cmd "$(m 2)")" --json | handle)
[ "$n" -gt 3 ] && H[3]=$($O terminal split --environment local --terminal "${H[1]}" --direction vertical --command "$(cmd "$(m 3)")" --json | handle)

for i in $(seq 0 $((n-1))); do
  spec=${pairs[$i]%%:*}; model=$(m $i); h=${H[$i]}
  [ -z "$h" ] && { echo "$spec: NO PANE HANDLE"; continue; }
  $O terminal set-pane-title --environment local --terminal "$h" --title "$model: $spec" >/dev/null 2>&1
  $O terminal wait --environment local --terminal "$h" --for tui-idle --timeout-ms 60000 --json >/dev/null 2>&1
  tid=$($O orchestration task-create --environment local --run $RUN --spec-file "$SPECS/$spec.md" --task-title "$spec [$model]" --display-name "$model: $spec" --json | grep -oE 'task_[0-9a-f]{12}' | head -1)
  echo "$spec model=$model pane=$h task=$tid"
  $O orchestration worker-start --environment local --task "$tid" --terminal "$h" 2>&1 | head -2
done
