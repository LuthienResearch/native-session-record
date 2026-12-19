# Scenario s09a_double_fork. Sourced by driver.sh; see expected.json for ground truth.
hw 3
snap pre
tc tc1 "sh -c '( sleep 1; : > \"\$NSR\" ) >/dev/null 2>&1 &'"
settle 3
snap s1
