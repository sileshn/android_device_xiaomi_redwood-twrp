#!/bin/bash
#
# SPDX-License-Identifier: Apache-2.0
#
# Applies the patches in here to the TWRP source: patches/<project>/*.patch.
# repo sync drops them, so run this after each sync (twrp-setup does).

cd "$(dirname "$(readlink -f "$0")")" || exit 1
patches=$PWD
top=$(readlink -f "$patches/../../../..")
rc=0

while IFS= read -r patch; do
    project=$(dirname "${patch#./}")
    name=$(basename "$patch")
    if ! cd "$top/$project" 2> /dev/null; then
        echo "$project: not found in $top" >&2
        rc=1
        continue
    fi
    if git apply -R --check "$patches/$patch" 2> /dev/null; then
        echo "$project: $name is already applied"
    elif git -c commit.gpgsign=false am -q "$patches/$patch" > /dev/null 2>&1; then
        echo "$project: applied $name"
    else
        git am --abort 2> /dev/null
        echo "$project: $name doesn't apply, it needs an update for this source" >&2
        rc=1
    fi
done < <(find . -mindepth 2 -name '*.patch' | sort)

exit $rc
