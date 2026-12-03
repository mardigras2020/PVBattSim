# PV Battery Simulator

PV Battery Simulator estimates how a home battery can use solar generation to
cover household consumption. It includes a Python simulation, an InfluxDB data
exporter, and a browser-based dashboard for exploring energy data.

## Features

- Simulates battery charge and discharge over timestamped meter readings.
- Accounts for battery capacity, state of charge, charge/discharge efficiency,
  and per-hour charge/discharge limits.
- Reports solar generation, consumption, grid imports, battery usage, and
  estimated savings.
- Writes daily and interval-level results to CSV.
- Exports selected InfluxDB 1.x measurements to JSON.
- Provides a local HTML dashboard with day, month, and year views, adjustable
  battery capacity, maximum charge/discharge power, and electricity price,
  energy charts, and estimated battery cycles. Full-history charts compare
  monthly or yearly energy flows, estimated savings, and equivalent battery
  cycles.
- Processes dashboard data in the browser; the selected JSON file is not
  uploaded to a server.

## Requirements

- Python 3
- The `influxdb` Python package to export data from InfluxDB:

  ```sh
  python -m pip install influxdb
  ```

The simulator itself uses Python's standard library. The dashboard is a
standalone HTML file and needs no build step.

## Getting started

### 1. Prepare meter data

The repository does not include meter exports. Provide your own InfluxDB
credentials and energy data.

To export data, create a `credential.json` file in the project directory with
the following structure and your own values:

```json
{
  "INFLUX_HOST": "localhost",
  "INFLUX_USER": "your-user",
  "INFLUX_PASSWORD": "your-password",
  "INFLUX_DB": "your-database"
}
```

`credential.json` is ignored by Git. Alternatively, set the corresponding
`INFLUX_HOST`, `INFLUX_USER`, `INFLUX_PASSWORD`, and `INFLUX_DB` environment
variables; environment variables override values in the file.

Run the exporter:

```sh
python exportInfluxData.py
```

It writes `SimData/SimDataGrouped.json`. The measurements to export are
configured in `exportInfluxData.py` and must match the measurements in your
InfluxDB database.

### 2. Run the simulation

The simulator expects a JSON array of meter records at
`SimData/SimData.json`. The exporter writes the same record format to
`SimData/SimDataGrouped.json`, so copy or rename that file before running the
simulator:

```sh
python -c "from pathlib import Path; Path('SimData/SimData.json').write_bytes(Path('SimData/SimDataGrouped.json').read_bytes())"
python pvBattSim.py
```

Each record should include a `_measurement` identifying the meter and either a
`_time` timestamp or a `time` value in epoch milliseconds. The simulator uses
measurements containing `2_8_0` for generation and `1_8_0` for consumption. It
reads the first available value in this order: `mean_value`, `_value`,
`max_value`.

The current command-line defaults are a 7.5 kWh battery, 90% charge and
discharge efficiency, a 2.0 kWh/hour charge limit, a 0.8 kWh/hour discharge
limit, and an electricity price of €0.25/kWh. These values can be adjusted in
`pvBattSim.py`.

The simulation prints a summary and writes `daily.csv` and `hourly.csv` in the
project directory.

### 3. Explore data in the dashboard

Open `dashboard.html` in a browser and choose a JSON data file, such as
`SimData/SimDataGrouped.json`. Set the battery capacity, maximum charge and
discharge power, and electricity price, then select a day, month, or year to
view the charts and totals.

The dashboard defaults are 5.0 kWh capacity, 2 kW maximum charge power, and
0.8 kW maximum discharge power. Changing a battery parameter reruns the
simulation and updates its charts and totals.

## Generated and private files

The repository's `.gitignore` excludes `credential.json`, meter JSON files in
`SimData/`, generated CSV reports, and Python bytecode. Keep credentials and
personal energy data local; do not commit them.

## Release notes

### 1.0.1 — 2026-12-03

- Added dashboard controls for battery capacity, maximum charge power, and
  maximum discharge power, and wired them into the simulation.
- Set the dashboard's default battery capacity to 5.0 kWh.
- Moved the selected-period view and date controls below the full-history
  monthly/yearly charts, and placed selected-period details beneath those
  controls.
- Added consistent spacing between the history charts, period controls,
  statistics, and detailed charts.

### 1.0.0 — 2026-12-03

- Added the Python battery simulation and daily/hourly CSV exports.
- Added an InfluxDB 1.x JSON data exporter and a local dashboard for exploring
  energy usage and battery simulations.
- Moved InfluxDB credentials out of source code into an ignored local JSON
  file, with environment-variable overrides.
- Added full-history monthly and yearly charts for consumption flows, estimated
  savings, and equivalent battery cycles.
- Stacked grid imports, solar energy used by the home, and battery supply to
  show the consumption breakdown without double-counting total consumption.
- Displayed grid exports below zero in the full-history energy chart.
