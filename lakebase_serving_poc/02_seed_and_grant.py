"""Step 2 — seed the demo table and grant the SP least-privilege access.

Connects to Lakebase as the admin user (whose short-lived token is minted via
the SDK), creates public.truck_state with sample rows, then grants the SP's
Postgres role exactly SELECT + UPDATE on that table (plus the CONNECT/USAGE it
needs to reach it). Idempotent.
"""
import psycopg2

import config
import lib

state = lib.load_state()
w = lib.client()
token = lib.lakebase_token(w)

conn = psycopg2.connect(
    host=state["lakebase_dns"],
    port=5432,
    dbname=state["database"],
    user=state["admin_user"],
    password=token,
    sslmode="require",
    connect_timeout=15,
)
conn.autocommit = True
cur = conn.cursor()

# Seed table -----------------------------------------------------------------
cur.execute(
    """
    CREATE TABLE IF NOT EXISTS public.truck_state (
        truck_id           INT PRIMARY KEY,
        current_hex        TEXT,
        remaining_capacity INT,
        shift_ends_at      TIMESTAMPTZ
    );
    """
)
cur.execute("SELECT count(*) FROM public.truck_state;")
if cur.fetchone()[0] == 0:
    cur.execute(
        """
        INSERT INTO public.truck_state (truck_id, current_hex, remaining_capacity, shift_ends_at)
        VALUES
          (1, '8926c6d4d3fffff', 12, now() + interval '4 hours'),
          (2, '8926c6d4d3bffff', 5,  now() + interval '2 hours'),
          (3, '8926c6d4c87ffff', 0,  now() + interval '6 hours'),
          (4, '8926c6d4d33ffff', 9,  now() + interval '1 hours');
        """
    )
    print("seeded 4 rows into public.truck_state")
else:
    print("public.truck_state already populated")

# Grant the SP role least privilege -----------------------------------------
sp_role = state["sp_application_id"]
cur.execute(f'GRANT CONNECT ON DATABASE {config.DATABASE} TO "{sp_role}";')
cur.execute(f'GRANT USAGE ON SCHEMA public TO "{sp_role}";')
cur.execute(f'GRANT SELECT, UPDATE ON public.truck_state TO "{sp_role}";')
print(f"granted CONNECT/USAGE + SELECT,UPDATE on truck_state to {sp_role}")

cur.close()
conn.close()
print("done")
