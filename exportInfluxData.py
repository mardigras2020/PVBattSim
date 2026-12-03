import os
import json
from influxdb import InfluxDBClient

#!/usr/bin/env python3
"""
exportInfluxData.py

Export specified measurements from InfluxDB 1.x to ./SimData/SimData.json

Configure connection and measurement list below.

Run from this directory with:
    python exportInfluxData.py

Configure credentials in credential.json or with INFLUX_HOST, INFLUX_USER,
INFLUX_PASSWORD, and INFLUX_DB environment variables.
"""


# --- Configuration ---
INFLUX_PORT = 8086
# Measurements to export (only these will be exported)
MEASUREMENTS = [
#    "smartmeter/haus/zaehler_1_8_1",
#    "smartmeter/haus/zaehler_1_8_2",
#    "smartmeter/heizung/zaehler_1_8_1",
#    "smartmeter/heizung/zaehler_1_8_2",
#    "smartmeter/heizung/zaehler_2_8_0",
#    "smartmeter/kaskadeHaus/zaehler_1_8_0",
#    "smartmeter/kaskadeHaus/zaehler_2_8_0",
    "smartmeter/kaskadeHeizung/zaehler_1_8_0",
    "smartmeter/kaskadeHeizung/zaehler_2_8_0",
]

OUTPUT_DIR = "./SimData"
OUTPUT_PATH = os.path.join(OUTPUT_DIR, "SimDataGrouped.json")
CREDENTIALS_PATH = os.path.join(os.path.dirname(__file__), "credential.json")
# ----------------------

def main():
    required_settings = ("INFLUX_HOST", "INFLUX_USER", "INFLUX_PASSWORD", "INFLUX_DB")
    config = {}
    if os.path.exists(CREDENTIALS_PATH):
        with open(CREDENTIALS_PATH, "r", encoding="utf-8") as credentials_file:
            config = json.load(credentials_file)
        if not isinstance(config, dict):
            raise SystemExit("credential.json must contain a JSON object")

    config.update({
        name: os.environ[name]
        for name in required_settings
        if os.environ.get(name)
    })
    missing_settings = [
        name for name in required_settings
        if not isinstance(config.get(name), str) or not config[name]
    ]
    if missing_settings:
        raise SystemExit(
            "Missing required credential settings: " + ", ".join(missing_settings)
        )

    os.makedirs(OUTPUT_DIR, exist_ok=True)

    client = InfluxDBClient(
        host=config["INFLUX_HOST"],
        port=INFLUX_PORT,
        username=config["INFLUX_USER"],
        password=config["INFLUX_PASSWORD"],
        database=config["INFLUX_DB"],
        timeout=30,
        retries=3,
    )

    exported = []
    for meas in MEASUREMENTS:
        # Query all points for the measurement; epoch in ms for numeric time
        query = f'SELECT * FROM "longterm"."{meas}" ORDER BY time ASC'
        try:
            result = client.query(query, epoch="ms")
        except Exception as e:
            # skip measurement on error
            print(f"Error querying {meas}: {e}")
            continue

        # result.get_points() yields dicts with fields + tags + time
        points = list(result.get_points())
        for p in points:
            # add measurement name explicitly
            p["_measurement"] = meas
            exported.append(p)

    client.close()

    # Write JSON array to file
    with open(OUTPUT_PATH, "w", encoding="utf-8") as fh:
        json.dump(exported, fh, ensure_ascii=False, indent=2)

    print(f"Exported {len(exported)} points from {len(MEASUREMENTS)} measurements to {OUTPUT_PATH}")

if __name__ == "__main__":
    main()