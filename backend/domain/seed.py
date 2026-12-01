"""Reproduce an expository timed group with one companion and alternate."""
def seed(conn):
    with conn.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO show_groups(code,programme,gate,starts_at,capacity) VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
            [("GRP-RED", "Paper bridges exhibition", "GATE-EAST", "2026-12-08T10:00:00+08:00", 3),
             ("GRP-BLUE", "Instrument collection", "GATE-WEST", "2026-12-08T11:00:00+08:00", 4)],
        )
        cursor.executemany(
            "INSERT INTO attendees(code,show_group,name,origin,contact_suffix,escort) VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
            [
                ("VIS-ORI", "GRP-RED", "Yu Chao", "Ninth Studio", "0437", None),
                ("VIS-ESC", "GRP-RED", "Xu Nie", "North Studio", "7856", None),
                ("VIS-ALT", "GRP-RED", "Li Ma", "Ninth Studio", "0437", "VIS-ESC"),
                ("VIS-OUT", "GRP-BLUE", "Li Ma", "Ninth Studio", "0437", None),
            ],
        )
        cursor.executemany(
            "INSERT INTO admission_passes(code,show_group,holder) VALUES(%s,%s,%s) ON CONFLICT DO NOTHING",
            [("PASS-R1", "GRP-RED", "VIS-ORI"), ("PASS-R2", "GRP-RED", "VIS-ESC")],
        )
        # A finished session whose tickets and check-ins teach the reminder
        # model: a companion who scanned after opening counts as missing then.
        cursor.executemany(
            "INSERT INTO show_groups(code,programme,gate,starts_at,capacity) VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
            [("GRP-PAST", "Paper bridges opening", "GATE-EAST", "2026-11-24T10:00:00+08:00", 4)],
        )
        cursor.executemany(
            "INSERT INTO attendees(code,show_group,name,origin,contact_suffix,escort) VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
            [
                ("VIS-PAST-ESC", "GRP-PAST", "Xu Nie", "North Studio", "7856", None),
                ("VIS-PAST-LEAD", "GRP-PAST", "Qin Bai", "South Studio", "2214", None),
                ("VIS-PAST-GUEST", "GRP-PAST", "Qin Bai", "South Studio", "2214", "VIS-PAST-LEAD"),
            ],
        )
        cursor.executemany(
            "INSERT INTO admission_passes(code,show_group,holder) VALUES(%s,%s,%s) ON CONFLICT DO NOTHING",
            [("PASS-PAST-ESC", "GRP-PAST", "VIS-PAST-ESC"), ("PASS-PAST-LEAD", "GRP-PAST", "VIS-PAST-LEAD")],
        )
        cursor.executemany(
            "INSERT INTO gate_entries(pass,attendee,gate,scanned_at,scanner) VALUES(%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
            [
                ("PASS-PAST-ESC", "VIS-PAST-ESC", "GATE-EAST", "2026-11-24T10:04:00+08:00", "seed"),
                ("PASS-PAST-LEAD", "VIS-PAST-LEAD", "GATE-EAST", "2026-11-24T09:56:00+08:00", "seed"),
            ],
        )

        corpus = []
        for index in range(40):
            truth = index < 20
            flags = (index % 8 != 0, index % 7 != 0, index % 6 != 0) if truth else (
                index % 7 == 0, index % 6 == 0, index % 8 == 0,
            )
            corpus.append((f"PAIR-{index:02}", *flags, truth))
        cursor.executemany(
            "INSERT INTO linkage_history(code,name_agrees,origin_agrees,contact_agrees,same_person) "
            "VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING", corpus,
        )
