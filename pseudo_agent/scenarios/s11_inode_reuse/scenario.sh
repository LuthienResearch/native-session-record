# Scenario s11_inode_reuse. Sourced by driver.sh; see expected.json for ground truth.
hw 3
snap pre
note_inode nsr_before "$NSR"
tc tc1 'rm -f "$NSR"'
tc tc2 'printf "unrelated\n" > "$OTHER"'
note_inode other_after "$OTHER"
settle 1
snap s1
