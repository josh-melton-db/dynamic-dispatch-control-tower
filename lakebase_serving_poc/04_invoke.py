"""Step 4 — invoke the endpoint and prove predict() read Lakebase as the SP."""
import json

import config
import lib

w = lib.client()


def call(records, label):
    resp = w.serving_endpoints.query(name=config.ENDPOINT_NAME, dataframe_records=records)
    print(f"\n=== {label} ===")
    for row in resp.predictions:
        payload = row["result"] if isinstance(row, dict) else row
        print(json.dumps(json.loads(payload), indent=2, default=str))


# 1. Candidate lookup by hex (mirrors the solver's spatial query)
call([{"current_hex": "8926c6d4d3fffff"}], "candidate lookup: hex 8926c6d4d3fffff")

# 2. No filter -> full table (proves a live read of all rows)
call([{}], "full truck_state read")
