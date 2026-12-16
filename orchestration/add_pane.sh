#!/usr/bin/env bash
# usage: add_pane.sh new:"<tab title>"|<split-from-handle>:<horizontal|vertical> <spec> <model>
# Opens one pi pane (new tab or split of an existing pane) and binds the spec's task to it.
set -u
O=${ORCA:-orca-ide}
SPECS=${REPO:-$PWD}/orchestration/specs
where=$1 spec=$2 model=$3
cmd="cd ${REPO:-$PWD} && pi --model opencode-go/$model"
if [[ $where == new:* ]]; then
  out=$($O terminal create --environment local --worktree path:${REPO:-$PWD} --title "${where#new:}" --command "$cmd" --focus --json)
else
  out=$($O terminal split --environment local --terminal "${where%%:*}" --direction "${where##*:}" --command "$cmd" --json)
fi
h=$(echo "$out" | grep -oE 'term_[0-9a-f-]{36}' | head -1)
[ -z "$h" ] && { echo "NO PANE: $out"; exit 1; }
$O terminal set-pane-title --environment local --terminal "$h" --title "$model: $spec" >/dev/null 2>&1
$O terminal wait --environment local --terminal "$h" --for tui-idle --timeout-ms 60000 --json >/dev/null 2>&1
t=$($O orchestration task-create --environment local --run ${RUN:?set RUN to your orca run id} --spec-file "$SPECS/$spec.md" --task-title "$spec [$model]" --display-name "$model: $spec" --json | grep -oE 'task_[0-9a-f]{12}' | head -1)
echo "pane=$h task=$t"
$O orchestration worker-start --environment local --task "$t" --terminal "$h" 2>&1 | head -1
