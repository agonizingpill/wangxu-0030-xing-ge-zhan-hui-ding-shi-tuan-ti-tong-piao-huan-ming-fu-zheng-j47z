CREATE TABLE seat_transfers (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, pass text NOT NULL REFERENCES admission_passes(code),
    outgoing text NOT NULL REFERENCES attendees(code), incoming text NOT NULL REFERENCES attendees(code),
    comparison bigint NOT NULL REFERENCES admission_comparisons(id),
    proposer text NOT NULL, reviewer text, stage text NOT NULL DEFAULT 'proposed'
      CHECK(stage IN ('proposed','confirmed','withdrawn')),
    checked_reference text, CHECK(outgoing<>incoming), CHECK(reviewer IS NULL OR proposer<>reviewer)
);
CREATE UNIQUE INDEX one_open_transfer ON seat_transfers(pass) WHERE stage IN ('proposed','confirmed');
CREATE TABLE gate_entries (
    pass text PRIMARY KEY REFERENCES admission_passes(code), attendee text NOT NULL REFERENCES attendees(code),
    gate text NOT NULL, scanned_at timestamptz NOT NULL, scanner text NOT NULL
);
