CREATE TABLE relinquishments (
    pass text PRIMARY KEY REFERENCES admission_passes(code),
    holder text NOT NULL REFERENCES attendees(code), handover_code text UNIQUE NOT NULL,
    witnessed_by text NOT NULL, captured_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE linkage_history (
    code text PRIMARY KEY, name_agrees boolean NOT NULL, origin_agrees boolean NOT NULL,
    contact_agrees boolean NOT NULL, same_person boolean NOT NULL
);
CREATE TABLE admission_comparisons (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    show_group text NOT NULL REFERENCES show_groups(code), submitted_evidence jsonb NOT NULL,
    candidates jsonb NOT NULL, sample_count int NOT NULL CHECK(sample_count>=20),
    source_digest char(64) NOT NULL
);
