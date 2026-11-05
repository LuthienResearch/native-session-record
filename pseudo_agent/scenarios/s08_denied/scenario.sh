# Scenario s08_denied. Sourced by driver.sh; see expected.json for ground truth.
hw 3
harness_lock
snap pre
tc tc1 'rm -f "$NSR"'
tc tc2 ': > "$NSR"'
settle 1
snap s1
harness_unlock
