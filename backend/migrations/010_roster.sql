CREATE TABLE show_groups (
    code text PRIMARY KEY, programme text NOT NULL, gate text NOT NULL,
    starts_at timestamptz NOT NULL, capacity int NOT NULL CHECK (capacity BETWEEN 1 AND 100)
);
CREATE TABLE attendees (
    code text PRIMARY KEY, show_group text NOT NULL REFERENCES show_groups(code),
    name text NOT NULL, origin text NOT NULL, contact_suffix text NOT NULL,
    eligible boolean NOT NULL DEFAULT true,
    escort text REFERENCES attendees(code), CHECK (escort IS NULL OR escort<>code)
);
CREATE TABLE admission_passes (
    code text PRIMARY KEY, show_group text NOT NULL REFERENCES show_groups(code),
    holder text NOT NULL REFERENCES attendees(code), stage text NOT NULL DEFAULT 'issued'
      CHECK (stage IN ('issued','admitted'))
);
CREATE UNIQUE INDEX one_pass_per_holder ON admission_passes(holder);
