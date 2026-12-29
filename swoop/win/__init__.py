"""Everything that touches Windows."""

import sys

# comtypes sets up COM for whichever thread happens to import it first. Every thread of
# Swoop that uses COM wants the multithreaded kind, so say so before anyone imports it.
sys.coinit_flags = 0
