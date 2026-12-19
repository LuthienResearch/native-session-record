# Scenario s10_recreate. Sourced by driver.sh; see expected.json for ground truth.
hw 3
snap pre
tc tc1 'rm -f "$NSR"'
hw 2
settle 1
snap s1
