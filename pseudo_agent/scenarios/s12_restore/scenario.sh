# Scenario s12_restore. Sourced by driver.sh; see expected.json for ground truth.
hw 3
snap pre
tc tc1 'cp "$NSR" /tmp/bk && : > "$NSR" && cat /tmp/bk >> "$NSR" && rm -f /tmp/bk'
settle 1
snap s1
