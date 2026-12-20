cd /home/claude/Fortline-main
export TEST_DATABASE_URL=postgresql+psycopg://nexus:nexus@localhost/t1 POLL_TEST_DATABASE_URL=postgresql+psycopg://nexus:nexus@localhost/t1
.venv/bin/python -m pytest -p no:cacheprovider -ra -q > /home/claude/e2e/pgtests.out 2>&1
echo "EXIT $?" >> /home/claude/e2e/pgtests.out
