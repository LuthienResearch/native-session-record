"""Host-side system event monitor writing the system event record (dictionary §1.9;
ROADMAP V3; decision 0002). auditd for file and process events, a minimal bpftrace
program for writes/truncates through descriptors of unlinked files."""
