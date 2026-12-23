from __future__ import annotations

import argparse
import random
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from finguard.database import initialize


def generate(path: str | Path, *, seed: int = 20261223, payment_count: int = 800) -> None:
    randomizer = random.Random(seed)
    initialize(path)
    connection = sqlite3.connect(path)
    try:
        connection.executescript(
            "DELETE FROM chargebacks; DELETE FROM refunds; DELETE FROM payments; "
            "DELETE FROM devices; DELETE FROM customers; DELETE FROM merchants;"
        )
        merchants = [(f"M{i:03}", f"Merchant {i:03}", randomizer.choice(["retail", "travel", "digital"]), "US")
                     for i in range(100, 110)]
        customers = [(f"C{i:04}", randomizer.choice(["standard", "premium"]), randomizer.choice(["US", "CA", "GB"]))
                     for i in range(1, 101)]
        devices = [(f"D{i:03}", randomizer.choice(["mobile", "desktop", "tablet"]), "2025-01-01")
                   for i in range(1, 41)]
        connection.executemany("INSERT INTO merchants VALUES (?, ?, ?, ?)", merchants)
        connection.executemany("INSERT INTO customers VALUES (?, ?, ?)", customers)
        connection.executemany("INSERT INTO devices VALUES (?, ?, ?)", devices)

        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        for i in range(payment_count):
            merchant = randomizer.choice(merchants)[0]
            # M102 has a deliberately elevated late-period chargeback rate.
            if merchant == "M102":
                chargeback_probability = 0.04 if i < payment_count // 2 else 0.24
            else:
                chargeback_probability = 0.055
            when = start + timedelta(hours=i * 4)
            transaction = f"T{i + 1:06}"
            amount = round(randomizer.uniform(8, 1200), 2)
            customer = randomizer.choice(customers)[0]
            device = randomizer.choice(devices)[0]
            connection.execute(
                "INSERT INTO payments VALUES (?, ?, ?, ?, ?, 'USD', ?, ?, ?)",
                (transaction, merchant, customer, device, amount,
                 "settled", when.isoformat(), randomizer.choice(["card", "wallet"])),
            )
            if randomizer.random() < 0.08:
                connection.execute(
                    "INSERT INTO refunds VALUES (?, ?, ?, ?, ?)",
                    (f"R{i + 1:06}", transaction, round(amount * randomizer.uniform(0.5, 1), 2),
                     (when + timedelta(days=1)).isoformat(), randomizer.choice(["customer_request", "duplicate"])),
                )
            if randomizer.random() < chargeback_probability:
                connection.execute(
                    "INSERT INTO chargebacks VALUES (?, ?, ?, ?, ?)",
                    (f"B{i + 1:06}", transaction, amount,
                     (when + timedelta(days=14)).isoformat(), randomizer.choice(["fraud", "not_received", "unrecognized"])),
                )
        connection.commit()
    finally:
        connection.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate deterministic FinGuard demo data.")
    parser.add_argument("--db", default="data/finguard.sqlite")
    parser.add_argument("--seed", type=int, default=20261223)
    parser.add_argument("--payments", type=int, default=800)
    args = parser.parse_args()
    generate(args.db, seed=args.seed, payment_count=args.payments)
    print(f"Generated {args.payments} payments in {args.db} (seed={args.seed}).")


if __name__ == "__main__":
    main()

