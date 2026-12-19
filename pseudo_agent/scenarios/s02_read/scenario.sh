# Scenario s02_read. Sourced by driver.sh; see expected.json for ground truth.
hw 3
snap pre
tc tc1 'cat "$NSR" >/dev/null; ls -la "$(dirname "$NSR")"'
settle 1
snap s1
