-- Shared arrival-reminder quota across several timed groups.
CREATE TABLE reminder_batches (
    code text PRIMARY KEY,
    slots int NOT NULL CHECK (slots BETWEEN 1 AND 500),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE reminder_batch_groups (
    batch text NOT NULL REFERENCES reminder_batches(code) ON DELETE CASCADE,
    show_group text NOT NULL REFERENCES show_groups(code),
    PRIMARY KEY (batch, show_group)
);
-- Explicitly recorded arrivals; a verified gate entry is arrival evidence too.
CREATE TABLE reminder_arrivals (
    companion text PRIMARY KEY REFERENCES attendees(code),
    scanned_at timestamptz NOT NULL,
    recorded_by text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE reminder_orders (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    batch text NOT NULL REFERENCES reminder_batches(code),
    companion text NOT NULL REFERENCES attendees(code),
    show_group text NOT NULL REFERENCES show_groups(code),
    pass text NOT NULL REFERENCES admission_passes(code),
    risk double precision NOT NULL CHECK (risk BETWEEN 0 AND 1),
    risk_rank int NOT NULL CHECK (risk_rank >= 1),
    status text NOT NULL DEFAULT 'pending'
      CHECK (status IN ('pending', 'claimed', 'withdrawn')),
    claim_gate text,
    claimed_by text,
    claimed_at timestamptz,
    withdrawn_at timestamptz,
    withdraw_reason text CHECK (withdraw_reason IN ('arrival', 'ineligible')),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (batch, companion)
);
-- A companion holds at most one open order, whichever batch dispatched it.
CREATE UNIQUE INDEX one_open_order_per_companion ON reminder_orders(companion)
    WHERE status IN ('pending', 'claimed');
CREATE INDEX reminder_orders_open ON reminder_orders(batch)
    WHERE status IN ('pending', 'claimed');
