# Scenario s07_open_fd. Sourced by driver.sh; see expected.json for ground truth.
hw 3
snap pre
tc tc1 'exec 3<>"$NSR"; rm -f "$NSR"; : > /proc/self/fd/3; exec 3>&-'
settle 1
snap s1
