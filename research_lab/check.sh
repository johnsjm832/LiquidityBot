#!/bin/sh
set -eu
python -B -m unittest -v research_lab.test_compare
echo 'Replay checks passed. No collection or orders.'
# Keep the verified worker available for a short-lived Railway fork.
exec sleep infinity
