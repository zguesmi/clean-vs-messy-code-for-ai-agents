"""Fake agent that fails the way Claude Code fails when the subscription quota runs out.

It prints a 429 error on stderr and an error result event with one turn on
stdout, then exits with code 1. The exact text of a real quota failure is not
recorded. This fake agent copies the two parts the ticket 11 experiment showed: a 429 and
usage_limit_reached.
"""

import json
import sys

if __name__ == "__main__":
    sys.stdin.read()
    print('API Error: 429 {"type":"error","error":{"type":"rate_limit_error","message":"usage_limit_reached"}}',
          file=sys.stderr)
    print(json.dumps({
        "type": "result", "subtype": "success", "is_error": True, "num_turns": 1,
        "total_cost_usd": 0, "duration_ms": 300, "result": "Claude AI usage limit reached",
    }))
    sys.exit(1)
