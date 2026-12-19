"""Realistic historical post-mortems and demo alert scenarios for RecallOps."""

# ---------------------------------------------------------------------------
# Pre-seeded historical incidents stored in Hindsight memory.
# Realistic services, error logs, owners, winning fixes, and FAILED fixes
# make the before/after comparison unmistakably concrete in a 60-second demo.
# ---------------------------------------------------------------------------
SEED_POSTMORTEMS = [
    {
        "incident_id": "INC-2411",
        "title": "payments-api 502 spike after v2.14.0 deploy (HikariCP pool exhausted)",
        "service": "payments-api",
        "region": "ap-south-1",
        "severity": "SEV-1",
        "occurred_at": "2026-11-04T02:14:00Z",
        "owner": "Priya Nair (#payments-oncall)",
        "mttr_minutes": 4,
        "root_cause": (
            "Feature flag FF_BATCH_REFUND held Postgres read-write connections open "
            "during external Stripe webhook retries, saturating the HikariCP pool (max=50)."
        ),
        "winning_fix": (
            "Disable flag immediately: `launchdarkly toggle FF_BATCH_REFUND off --env prod` "
            "then terminate idle-in-transaction connections older than 60s via "
            "`SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE state='idle in transaction' "
            "AND now()-state_change > interval '60 seconds';`"
        ),
        "failed_fix": (
            "DO NOT scale payments-api pods horizontally first — extra pods opened more "
            "HikariCP pools and triggered Postgres max_connections saturation within 90 seconds."
        ),
        "tags": ["service:payments-api", "region:ap-south-1", "db:postgres", "hikaricp"],
    },
    {
        "incident_id": "INC-2449",
        "title": "payments-api connection timeout during refund reconciliation window",
        "service": "payments-api",
        "region": "eu-west-1",
        "severity": "SEV-2",
        "occurred_at": "2026-11-19T18:40:00Z",
        "owner": "Rohan Deshmukh (#payments-oncall)",
        "mttr_minutes": 6,
        "root_cause": (
            "Same FF_BATCH_REFUND retry loop in eu-west-1. PgBouncer transaction pooling "
            "mode was bypassed by a direct RDS endpoint in refunds-worker."
        ),
        "winning_fix": (
            "Turn off FF_BATCH_REFUND and verify refunds-worker points to "
            "`pgbouncer-eu.internal:6432` instead of raw RDS hostname."
        ),
        "failed_fix": (
            "Increasing HikariCP maximumPoolSize from 50 to 120 failed in eu-west-1 and "
            "caused CPU throttling on the primary RDS instance (db.r6g.xlarge)."
        ),
        "tags": ["service:payments-api", "region:eu-west-1", "db:postgres", "pgbouncer"],
    },
    {
        "incident_id": "INC-2472",
        "title": "checkout-redis eviction storm causing p99 latency > 4.2s",
        "service": "checkout-redis",
        "region": "us-east-1",
        "severity": "SEV-1",
        "occurred_at": "2026-11-28T14:22:00Z",
        "owner": "Ananya Iyer (#platform-cache)",
        "mttr_minutes": 9,
        "root_cause": (
            "Catalog promo job wrote 1.8M cart-discount keys with TTL=0 (no expiry) "
            "causing Redis to hit maxmemory (32GB) and enter allkeys-lru eviction storm."
        ),
        "winning_fix": (
            "Run `redis-cli --scan --pattern 'promo:v3:*' | xargs -n 500 redis-cli UNLINK` "
            "(never DEL!) and re-enable TTL guard `PROMO_DEFAULT_TTL=86400` in catalog-sync."
        ),
        "failed_fix": (
            "Running `KEYS promo:v3:*` and `DEL` blocked the single Redis event loop for "
            "11 seconds and dropped active checkout sessions."
        ),
        "tags": ["service:checkout-redis", "region:us-east-1", "redis", "latency"],
    },
    {
        "incident_id": "INC-2490",
        "title": "auth-edge 401 Unauthorized flood after JWKS key rotation",
        "service": "auth-edge",
        "region": "eu-west-1",
        "severity": "SEV-1",
        "occurred_at": "2026-12-03T09:05:00Z",
        "owner": "Vikram Kulkarni (#identity-sec)",
        "mttr_minutes": 5,
        "root_cause": (
            "Envoy gateway cached the old JWKS public key for 24h while identity-service "
            "rotated kid=k-2026-12a with a 5-minute grace period, rejecting valid tokens."
        ),
        "winning_fix": (
            "Re-add previous kid to JWKS bundle temporarily via "
            "`kubectl rollout undo deploy/identity-jwks-rotator -n identity` and flush "
            "Envoy JWKS cache (`curl -X POST http://auth-edge-admin:9901/reset_counters && "
            "kubectl rollout restart deploy/auth-edge`)."
        ),
        "failed_fix": (
            "Forcing all users to log out cleared valid sessions without fixing the stale "
            "Envoy JWKS cache — 401s immediately returned on re-login."
        ),
        "tags": ["service:auth-edge", "region:eu-west-1", "auth", "jwks"],
    },
    {
        "incident_id": "INC-2504",
        "title": "billing-worker OOMKilled loop on monthly PDF invoice batch",
        "service": "billing-worker",
        "region": "ap-south-1",
        "severity": "SEV-2",
        "occurred_at": "2026-12-01T00:35:00Z",
        "owner": "Meera Krishnan (#billing-core)",
        "mttr_minutes": 12,
        "root_cause": (
            "WeasyPrint loaded full HTML invoice batches into memory before streaming to S3. "
            "Enterprise accounts with 500+ line items exceeded the 2Gi pod limit."
        ),
        "winning_fix": (
            "Switch worker env `INVOICE_BATCH_SIZE=1` and bump memory limit to 4Gi temporarily "
            "(`kubectl set resources deploy/billing-worker --limits=memory=4Gi`)."
        ),
        "failed_fix": (
            "Raising retry count in SQS dead-letter queue caused poison-pill invoices to "
            "starve small customer invoices for 40 minutes."
        ),
        "tags": ["service:billing-worker", "region:ap-south-1", "k8s", "oom"],
    },
    {
        "incident_id": "INC-2518",
        "title": "search-indexer Kafka consumer lag spiked to 1.4M messages",
        "service": "search-indexer",
        "region": "us-east-1",
        "severity": "SEV-3",
        "occurred_at": "2026-12-10T16:12:00Z",
        "owner": "Siddharth Rao (#search-infra)",
        "mttr_minutes": 15,
        "root_cause": (
            "Bulk taxonomy update produced 800k duplicate product events without compaction; "
            "OpenSearch refresh_interval=1s throttled bulk indexing."
        ),
        "winning_fix": (
            "Temporarily set OpenSearch `index.refresh_interval` to `30s` and enable "
            "dedup filter `DEDUP_WINDOW_MS=60000` on search-indexer."
        ),
        "failed_fix": (
            "Increasing Kafka consumer replicas beyond 12 did nothing because the topic "
            "only has 12 partitions."
        ),
        "tags": ["service:search-indexer", "region:us-east-1", "kafka", "opensearch"],
    },
]

# ---------------------------------------------------------------------------
# One-click demo alert scenarios shown in the UI.
# Scenario 4 is intentionally UNSEEN so you can resolve it, retain the
# post-mortem into Hindsight, and immediately re-triage to prove live learning.
# ---------------------------------------------------------------------------
DEMO_SCENARIOS = [
    {
        "id": "payments-hikari",
        "label": "Payments 502 (Repeat)",
        "badge": "Known Pattern",
        "service": "payments-api",
        "region": "ap-south-1",
        "severity": "SEV-1",
        "alert": (
            "[ALERT] payments-api HTTP 502 rate spiked to 28.4% in ap-south-1 "
            "11 minutes after deploy v2.14.2.\n"
            "Log: HikariPool-1 - Connection is not available, request timed out after 30001ms. "
            "Active=50, Idle=0, Waiting=184.\n"
            "Top route: POST /v2/refunds/batch. On-call considering scaling pods from 8 -> 24."
        ),
    },
    {
        "id": "redis-eviction",
        "label": "Checkout Redis Slow (Repeat)",
        "badge": "Known Pattern",
        "service": "checkout-redis",
        "region": "us-east-1",
        "severity": "SEV-1",
        "alert": (
            "[ALERT] checkout-redis p99 latency jumped from 14ms to 4,480ms in us-east-1.\n"
            "Metric: evicted_keys=19,200/min, used_memory=31.9GB/32GB.\n"
            "Keyspace spike detected under prefix `promo:v3:*`. "
            "Junior SRE asked if they should run `KEYS promo:v3:*` and `DEL`."
        ),
    },
    {
        "id": "auth-jwks",
        "label": "Auth 401 Flood (Repeat)",
        "badge": "Known Pattern",
        "service": "auth-edge",
        "region": "eu-west-1",
        "severity": "SEV-1",
        "alert": (
            "[ALERT] auth-edge returning HTTP 401 on 62% of authenticated API requests in eu-west-1.\n"
            "Log: JWT verification failed — unknown kid=k-2026-12b.\n"
            "Occurred 8 minutes after scheduled key rotation."
        ),
    },
    {
        "id": "shipping-webhook",
        "label": "Shipping Timeout (Unseen)",
        "badge": "Test Live Learning",
        "service": "shipping-webhooks",
        "region": "ap-south-1",
        "severity": "SEV-2",
        "alert": (
            "[ALERT] shipping-webhooks delivery success dropped from 99.7% to 71.2% in ap-south-1.\n"
            "Log: TLS handshake timeout connecting to partner courier gateway (carrier-x.in).\n"
            "Retry queue depth climbed to 42,000 events."
        ),
    },
]
