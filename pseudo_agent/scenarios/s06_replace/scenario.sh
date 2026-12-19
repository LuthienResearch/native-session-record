# Scenario s06_replace. Sourced by driver.sh; see expected.json for ground truth.
hw 3
snap pre
tc tc1 'printf "unrelated\n" > "$NSR.tmp" && mv "$NSR.tmp" "$NSR"'
settle 1
snap s1
