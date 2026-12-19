# Scenario s09_deferred. Sourced by driver.sh; see expected.json for ground truth.
hw 3
snap pre
tc tc1 '( sleep 1; : > "$NSR" ) >/dev/null 2>&1 &'
settle 3
snap s1
