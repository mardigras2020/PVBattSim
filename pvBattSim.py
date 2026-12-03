import csv
import json
from collections import defaultdict, OrderedDict
from datetime import datetime
from pathlib import Path


def load_simdata(path):
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)


def parse_records(records):
    # Build per-measurement time series of cumulative counters
    series = defaultdict(list)  # meas_key -> list of (dt, value)
    for r in records:
        t_str = r.get('_time')
        t_num = r.get('time')
        meas = r.get('_measurement', '')
        raw_val = None
        if 'mean_value' in r:
            raw_val = r.get('mean_value')
        elif '_value' in r:
            raw_val = r.get('_value')
        elif 'max_value' in r:
            raw_val = r.get('max_value')
        try:
            val = float(raw_val) if raw_val is not None else None
        except Exception:
            val = None
        if val is None:
            continue

        if t_str:
            if t_str.endswith('Z'):
                dt = datetime.fromisoformat(t_str.replace('Z', '+00:00')).replace(tzinfo=None)
            else:
                dt = datetime.fromisoformat(t_str).replace(tzinfo=None)
        elif t_num is not None:
            try:
                dt = datetime.utcfromtimestamp(float(t_num) / 1000.0)
            except Exception:
                continue
        else:
            continue

        # only keep measurements we care about
        if '2_8_0' in meas:
            series['gen'].append((dt, val))
        elif '1_8_0' in meas:
            series['cons'].append((dt, val))

    # compute deltas for each measurement series and assign to interval start time
    times = defaultdict(lambda: {'gen': 0.0, 'cons': 0.0})
    for key in ('gen', 'cons'):
        items = sorted(series.get(key, []), key=lambda x: x[0])
        for i in range(1, len(items)):
            dt_prev, val_prev = items[i - 1]
            dt_curr, val_curr = items[i]
            delta = val_curr - val_prev
            if delta < 0:
                # counter reset or bad data; treat as zero
                delta = 0.0
            # delta is energy (kWh) over interval [dt_prev, dt_curr)
            if key == 'gen':
                times[dt_prev]['gen'] += delta
            else:
                times[dt_prev]['cons'] += delta

    ordered = OrderedDict()
    for dt in sorted(times.keys()):
        ordered[dt] = times[dt]
    return ordered


def simulate_battery(times_dict, capacity_kwh=5.5, initial_soc=0.0, charge_efficiency=0.9, discharge_efficiency=0.9, max_charge_kwh_per_hour=2, max_discharge_kwh_per_hour=0.8):
    """
    Simulate battery over intervals given in `times_dict`.

    Parameters:
    - times_dict: ordered mapping dt -> {'gen': kWh, 'cons': kWh} per interval starting at dt
    - capacity_kwh: battery capacity in kWh
    - initial_soc: initial state of charge in kWh
    - charge_efficiency: fraction of PV energy stored (0-1)
    - discharge_efficiency: fraction of battery energy delivered to load (0-1)
    - max_charge_kwh_per_hour: maximum kWh that can be stored per hour (None = unlimited)
    - max_discharge_kwh_per_hour: maximum kWh that can be delivered to load per hour (None = unlimited)
    """
    soc = float(initial_soc)
    day_stats = defaultdict(lambda: {'gen': 0.0, 'cons': 0.0, 'grid_import': 0.0, 'battery_used': 0.0, 'start_soc': None, 'end_soc': None})
    hourly_stats = OrderedDict()
    total_energy_from_battery = 0.0
    items = list(times_dict.items())
    if not items:
        return day_stats, hourly_stats, soc, total_energy_from_battery

    for i in range(len(items) - 1):
        t, data = items[i]
        t_next, _ = items[i + 1]
        # data['gen'] and data['cons'] are already kWh for the interval [t, t_next)
        gen_kwh = data['gen']
        cons_kwh = data['cons']
        day = t.date().isoformat()
        if day_stats[day]['start_soc'] is None:
            day_stats[day]['start_soc'] = soc
        day_stats[day]['gen'] += gen_kwh
        day_stats[day]['cons'] += cons_kwh

        # record start SOC for this interval
        start_soc = soc

        # compute interval duration in hours to scale per-hour limits
        interval_hours = (t_next - t).total_seconds() / 3600.0 if t_next and t_next > t else 1.0

        # PV charges battery first (apply charge efficiency and max charge rate)
        available_pv = gen_kwh
        charge_space = max(0.0, capacity_kwh - soc)
        if charge_space > 0 and available_pv > 0 and charge_efficiency > 0:
            # max storable energy this interval (kWh stored in battery)
            if max_charge_kwh_per_hour is not None:
                max_storable = max(0.0, max_charge_kwh_per_hour * interval_hours)
            else:
                max_storable = charge_space
            # PV energy required to achieve stored energy accounting for efficiency
            pv_needed = min(available_pv, max_storable / charge_efficiency)
            stored = pv_needed * charge_efficiency
            stored = min(stored, charge_space, max_storable)
            # adjust pv_needed if stored was clipped by max_storable/charge_space
            if charge_efficiency > 0:
                pv_needed = stored / charge_efficiency
            soc += stored
            available_pv -= pv_needed

        # consumption covered by remaining PV, then battery, else grid
        remaining_cons = cons_kwh
        used_pv_for_cons = min(available_pv, remaining_cons)
        remaining_cons -= used_pv_for_cons
        # battery can supply limited energy due to discharge efficiency and max discharge rate
        battery_used = 0.0
        if discharge_efficiency > 0 and soc > 0 and remaining_cons > 0:
            # maximum energy that can be delivered to load from battery this interval
            max_deliverable_from_soc = soc * discharge_efficiency
            max_discharge_interval = (max_discharge_kwh_per_hour * interval_hours) if max_discharge_kwh_per_hour is not None else float('inf')
            can_supply = min(remaining_cons, max_deliverable_from_soc, max_discharge_interval)
            if can_supply > 0:
                # energy removed from SOC to provide `can_supply` to load
                soc_decrease = can_supply / discharge_efficiency
                soc = max(0.0, soc - soc_decrease)
                battery_used = can_supply
        remaining_cons -= battery_used
        total_energy_from_battery += battery_used
        day_stats[day]['battery_used'] += battery_used

        grid_import = remaining_cons
        day_stats[day]['grid_import'] += grid_import

        end_soc = soc
        day_stats[day]['end_soc'] = end_soc

        # save hourly/interval stats keyed by interval start time
        hourly_stats[t] = {
            'gen': gen_kwh,
            'cons': cons_kwh,
            'grid_import': grid_import,
            'battery_used': battery_used,
            'start_soc': start_soc,
            'end_soc': end_soc,
            'interval_end': t_next,
        }

    # final timestamp has no following interval; still record its day end_soc
    last_day = items[-1][0].date().isoformat()
    if day_stats[last_day]['start_soc'] is None:
        day_stats[last_day]['start_soc'] = soc
    day_stats[last_day]['end_soc'] = soc

    return day_stats, hourly_stats, soc, total_energy_from_battery


def print_report(day_stats, final_soc, capacity_kwh=5.5):
    print("Daily report (kWh)")
    for day in sorted(day_stats.keys()):
        s = day_stats[day]
        start = s['start_soc'] if s['start_soc'] is not None else 0.0
        end = s['end_soc'] if s['end_soc'] is not None else start
        battery = s.get('battery_used', 0.0)
        print(f"{day}: generated={s['gen']:.3f}, consumed={s['cons']:.3f}, grid_import={s['grid_import']:.3f}, battery_used={battery:.3f}, start_soc={start:.3f}, end_soc={end:.3f}")
    print(f"Final battery SOC: {final_soc:.3f} kWh (capacity {capacity_kwh} kWh)")


def print_hourly_report(hourly_stats, final_soc, capacity_kwh=5.5):
    print("Hourly report (kWh) — interval start time")
    cumulative_batt = 0.0
    keys = sorted(hourly_stats.keys())
    for i, t in enumerate(keys):
        s = hourly_stats[t]
        ts = t.isoformat()
        cumulative_batt += s.get('battery_used', 0.0)
        print(f"{ts}: generated={s['gen']:.3f}, consumed={s['cons']:.3f}, grid_import={s['grid_import']:.3f}, battery_used={s.get('battery_used',0.0):.3f}, cumulative_battery_drawn={cumulative_batt:.3f}, start_soc={s['start_soc']:.3f}, end_soc={s['end_soc']:.3f}")
        # print a blank line after the last interval of each day
        next_date = keys[i + 1].date() if i + 1 < len(keys) else None
        if next_date != t.date():
            print()
    print(f"Final battery SOC: {final_soc:.3f} kWh (capacity {capacity_kwh} kWh)")


def write_hourly_csv(hourly_stats, out_path):
    out_path = Path(out_path)
    with out_path.open('w', newline='', encoding='utf-8') as csvfile:
        fieldnames = ['timestamp', 'interval_end', 'generated_kwh', 'consumed_kwh', 'grid_import_kwh', 'battery_used_kwh', 'cumulative_battery_drawn_kwh', 'start_soc_kwh', 'end_soc_kwh']
        writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
        writer.writeheader()
        cumulative = 0.0
        for t in sorted(hourly_stats.keys()):
            s = hourly_stats[t]
            cumulative += s.get('battery_used', 0.0)
            writer.writerow({
                'timestamp': t.isoformat(),
                'interval_end': s.get('interval_end').isoformat() if s.get('interval_end') is not None else '',
                'generated_kwh': f"{s.get('gen',0.0):.6f}",
                'consumed_kwh': f"{s.get('cons',0.0):.6f}",
                'grid_import_kwh': f"{s.get('grid_import',0.0):.6f}",
                'battery_used_kwh': f"{s.get('battery_used',0.0):.6f}",
                'cumulative_battery_drawn_kwh': f"{cumulative:.6f}",
                'start_soc_kwh': f"{s.get('start_soc',0.0):.6f}",
                'end_soc_kwh': f"{s.get('end_soc',0.0):.6f}",
            })


def write_daily_csv(day_stats, out_path):
    out_path = Path(out_path)
    with out_path.open('w', newline='', encoding='utf-8') as csvfile:
        fieldnames = ['day', 'generated_kwh', 'consumed_kwh', 'grid_import_kwh', 'battery_used_kwh', 'start_soc_kwh', 'end_soc_kwh']
        writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
        writer.writeheader()
        for day in sorted(day_stats.keys()):
            s = day_stats[day]
            writer.writerow({
                'day': day,
                'generated_kwh': f"{s.get('gen',0.0):.6f}",
                'consumed_kwh': f"{s.get('cons',0.0):.6f}",
                'grid_import_kwh': f"{s.get('grid_import',0.0):.6f}",
                'battery_used_kwh': f"{s.get('battery_used',0.0):.6f}",
                'start_soc_kwh': f"{s.get('start_soc',0.0):.6f}",
                'end_soc_kwh': f"{s.get('end_soc',0.0):.6f}",
            })


if __name__ == '__main__':
    # parameters for the simuation
    capacity_kwh = 7.5  # battery capacity in kWh
    data_path = Path(__file__).parent / 'SimData' / 'SimData.json'
    if not data_path.exists():
        print(f"Sim data not found: {data_path}")
        raise SystemExit(1)
    records = load_simdata(data_path)
    times = parse_records(records)
    day_stats, hourly_stats, final_soc, total_energy_from_battery = simulate_battery(times, capacity_kwh, initial_soc=0.0)
    # print hourly report by default
    # print_hourly_report(hourly_stats, final_soc, capacity_kwh)
    # print_report(day_stats, final_soc, capacity_kwh)
    print(f"Total energy drawn from battery: {total_energy_from_battery:.3f} kWh with capacity of {capacity_kwh:.1f} kWh")
    price_per_kwh = 0.25  # price per kWh (change as needed, e.g. 0.25 means 0.25 currency units/kWh)
    total_savings = total_energy_from_battery * price_per_kwh
    print(f"Estimated saving at {price_per_kwh:.2f} (32-7ct) per kWh: {total_savings:.2f} EUR")
    # print start and end date of the simulation
    if times:
        start_date = min(times.keys()).date().isoformat()
        end_date = max(times.keys()).date().isoformat()
        print(f"Simulation period: {start_date} to {end_date}")

    # write CSV exports
    out_dir = Path(__file__).parent
    hourly_csv = out_dir / 'hourly.csv'
    daily_csv = out_dir / 'daily.csv'
    write_hourly_csv(hourly_stats, hourly_csv)
    write_daily_csv(day_stats, daily_csv)
    # print(f"Wrote hourly CSV: {hourly_csv}")
    # print(f"Wrote daily CSV: {daily_csv}")
