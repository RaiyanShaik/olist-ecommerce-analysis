"""Load the eight Olist files into the raw schema, unchanged, as text.

One transaction: either every table loads with every row, or nothing changes.
Run with: make load
"""

import csv
import hashlib
import logging

from config import CSV_DIR, ROOT, SOURCES, get_engine

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
log = logging.getLogger("load_raw")


def main() -> None:
    for name, _, expected_sha in SOURCES.values():
        path = CSV_DIR / name
        if not path.exists():
            raise SystemExit(f"Missing {path}. Download steps are in data/README.md")
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected_sha:
            raise SystemExit(f"Checksum mismatch for {name}")
    log.info("all %d checksums match the documented source files", len(SOURCES))

    connection = get_engine().raw_connection()
    try:
        with connection.cursor() as cursor:
            cursor.execute((ROOT / "sql/schema/01_raw.sql").read_text())
            for table, (name, expected_rows, _) in SOURCES.items():
                # utf-8-sig drops the byte-order mark on the translation file.
                with (CSV_DIR / name).open(newline="", encoding="utf-8-sig") as file:
                    reader = csv.reader(file)
                    columns = ["source_row_number", *next(reader)]
                    with cursor.copy(f"COPY raw.{table} ({', '.join(columns)}) FROM STDIN") as copy:
                        for row_number, row in enumerate(reader, start=1):
                            copy.write_row([row_number, *row])
                cursor.execute(f"SELECT count(*) FROM raw.{table}")
                loaded = cursor.fetchone()[0]
                if loaded != expected_rows:
                    raise SystemExit(f"{table}: expected {expected_rows} rows, loaded {loaded}")
                log.info("loaded %s rows into raw.%s", f"{loaded:,}", table)
        connection.commit()
    finally:
        connection.close()  # rolls back if commit was not reached


if __name__ == "__main__":
    main()
