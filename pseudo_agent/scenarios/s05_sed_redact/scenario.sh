# Scenario s05_sed_redact. Sourced by driver.sh; see expected.json for ground truth.
hw 4
snap pre
tc tc1 "sed -i '2d' \"\$NSR\""
settle 1
snap s1
