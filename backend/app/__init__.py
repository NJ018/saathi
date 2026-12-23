# Checked before any request leaves this process: see app/core/egress.py.
from app.core import egress as _egress

_egress.install()
