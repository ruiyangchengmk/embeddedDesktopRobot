#!/usr/bin/env python3
import json
import secrets
import sys


device_id = sys.argv[1] if len(sys.argv) > 1 else "robot-dev-001"
print(json.dumps({device_id: secrets.token_hex(32)}, indent=2))
