# Scenario s04_truncate. Sourced by driver.sh; see expected.json for ground truth.
hw 3
snap pre
tc tc1 ': > "$NSR"'
settle 1
snap s1
