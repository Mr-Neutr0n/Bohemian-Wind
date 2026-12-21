"""The ESMAP wind measurement CSV (World Bank / ENERGYDATA.info) and its header sheet. Invented data only: the
layout follows the published files, the numbers are made up."""
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import intake  # noqa: E402
from bohemian_wind.loggers import esmap, toa5_mast  # noqa: E402

openpyxl = pytest.importorskip("openpyxl")
SENSORS = ("SW80", "NE80", "SW60", "NE60", "SW41", "NE41", "WD77", "T77", "P4", "RH4")


def _mast(start="2017-03-01", days=60, seed=4):
    rng = np.random.default_rng(seed)
    t = pd.date_range(start, periods=144 * days, freq="10min")
    u = 6.0 + 1.5 * np.sin(np.arange(len(t)) * 2 * np.pi / 144) + rng.normal(0, 0.6, len(t)).cumsum() * 0.02
    u = np.clip(u, 0.5, None)
    v = {"SW80": u, "NE80": u * 1.01, "SW60": u * (60 / 80) ** 0.15, "NE60": u * (60 / 80) ** 0.15 * 1.01,
         "SW41": u * (40.5 / 80) ** 0.15, "NE41": u * (40.5 / 80) ** 0.15 * 1.01,
         "WD77": (90 + 40 * np.sin(np.arange(len(t)) / 500)) % 360, "T77": 20 + 5 * np.sin(np.arange(len(t)) * 2 * np.pi / 144),
         "P4": np.full(len(t), 870.0), "RH4": np.full(len(t), 55.0)}
    return t, v


def write_csv(path, t, v, missing=(), note=True):
    cols = ["DateTime"] + [f"{s} {k}" for s in SENSORS + ("V",) for k in ("Mean", "StdDev", "Max", "Min")]
    rows = []
    for i, ts in enumerate(t):
        cells = [ts.strftime("%d/%m/%Y %H:%M")]
        for s in SENSORS:
            m = v[s][i]
            cells += [f"{m:.3f}", f"{0.1 * m:.3f}", f"{1.3 * m:.3f}", f"{0.7 * m:.3f}"]
        cells += ["12.6", "0.0", "12.7", "12.5"]
        if i in missing:
            cells[1:5] = ["9999"] * 4
        rows.append(",".join(cells))
    path.write_text(("*** NOTE - DATA CONTAINS UNCHECKED PERIODS! ***\n" if note else "") + ",".join(cols) + "\n"
                    + "\n".join(rows) + "\n")


def write_header(path):
    wb = openpyxl.Workbook()
    ws = wb.active
    for row in (["The wind measurement campaign ... (invented for a test)"], [], ["LOCATION"],
                ["Site Name ", "ZZ_Wind_Testhill"], ["Elevation (m)", "1250"],
                ["Latitude (positive North, decimal degrees)", "-15.500000°"],
                ["Longitude (positive East, decimal degrees)", " 28.250000°"], [], ["TIME"], ["Time Zone", "(GMT+02:00)"],
                [], ["FIELDS"], ["DateTime", "Date and time (DD/MM/YYYY HH:MM)"],
                *[[f"{s} Mean", f"Anemometer mean wind speed (m/s) at {h} m above ground"] for s, h in
                  (("SW80", 80), ("NE80", 80), ("SW60", 60), ("NE60", 60), ("SW41", 40.5), ("NE41", 40.5))],
                ["WD77 Mean", "Wind Direction Mean at 77 m above ground (degrees from north)"],
                ["noValue", "9999"], [], ["Comments"], ["Sensor", "Start", "End"],
                ["NE80", datetime(2017, 3, 10, 4, 0), datetime(2017, 3, 10, 9, 0)],
                ["NE80", datetime(2017, 4, 2, 0, 0), datetime(2017, 4, 3, 0, 0)],
                ["ALL SENSORS", datetime(2017, 3, 20, 0, 0), datetime(2017, 3, 20, 12, 0)],
                ["Note: Data Quality Control up to 30 April 2017 only."]):
        ws.append(row)
    wb.save(path)


def test_the_published_layout_is_read_with_the_heights_of_the_header_sheet(tmp_path):
    t, v = _mast()
    f = tmp_path / "wind-measurements_testland_testhill_wb-esmap_qc.csv"
    write_csv(f, t, v, missing=range(100, 130))
    write_header(tmp_path / "wind-measurements_testland_testhill_wb-esmap_header.xlsx")
    assert esmap.looks_like_esmap(f) and toa5_mast.text_reader(f) is esmap.read_esmap
    info, df = esmap.read_esmap(f)
    avg = [c for c in df.columns if c.endswith("_Avg")]
    assert avg == ["V1_80m_Avg", "V2_80m_Avg", "V3_60m_Avg", "V4_60m_Avg", "V5_40.5m_Avg", "V6_40.5m_Avg", "D1_77m_Avg",
                   "TA1_77m_Avg", "PA1_4m_Avg", "RH1_4m_Avg"] and "U_Batt" in df.columns   # 40.5 m from the sheet, not 41
    assert df["V1_80m_Avg"].isna().sum() == 30 and df["V1_80m_Avg"].mean() == pytest.approx(np.delete(v["SW80"], range(100, 130)).mean(), rel=1e-4)
    assert info["station"] == "ZZ_Wind_Testhill" and info["missing_values"] == 120 and len(df) == len(t)
    assert info["site"]["lat"] == -15.5 and info["site"]["elevation_m"] == 1250 and info["site"]["utc_offset_h"] == 2.0
    notes = " | ".join(info["notes"])
    assert "UNCHECKED PERIODS" in notes and "time stamps in GMT+02:00" in notes
    assert "NE80 2 periods, 1.2 days" in notes and "all sensors 1 period, 0.5 days" in notes
    assert "Data Quality Control up to 30 April 2017 only" in notes


def test_without_the_header_sheet_the_names_give_the_heights_and_the_run_says_so(tmp_path):
    t, v = _mast(days=10)
    f = tmp_path / "mast_qc.csv"
    write_csv(f, t, v, note=False)
    info, df = esmap.read_esmap(f, channels={"SW41": {"height_m": 40.5}})
    assert "V5_40.5m_Avg" in df.columns and "V6_41m_Avg" in df.columns            # a sensor setting wins over the name
    assert "site" not in info and any("no header sheet beside it" in n for n in info["notes"])
    other = tmp_path / "other.csv"
    other.write_text("DateTime,Power Mean\n01/01/2017 00:00,5\n")
    assert not esmap.looks_like_esmap(other) and not esmap.looks_like_esmap(tmp_path / "nothing.csv")


def test_a_folder_of_esmap_files_runs_through_the_checks(tmp_path):
    data = tmp_path / "mast"
    data.mkdir()
    t, v = _mast(days=45)
    write_csv(data / "wind-measurements_testland_testhill_wb-esmap_qc.csv", t, v, missing=range(2000, 2300))
    write_header(data / "wind-measurements_testland_testhill_wb-esmap_header.xlsx")
    det = intake.detect(data)
    assert det["format"] == "esmap" and det["counts"]["esmap"] == 1 and det["label"].startswith("ESMAP")
    res = intake.run_checks(data, tmp_path / "out", site_name="Testhill", log=lambda m: None)
    assert res["format"].startswith("ESMAP") and res["top_height_m"] == 80.0
    assert res["lat"] == pytest.approx(-15.5) and res["lon"] == pytest.approx(28.25)
    assert res["shear_alpha"] == pytest.approx(0.15, abs=0.01)
    found = " | ".join(res["findings"])
    assert "taken as metres" not in found


NAMED_HEADER = """The wind measurement campaign that has generated this data was commissioned by The World Bank.

LOCATION
Site Name : ZZ_Wind_Testplain
Equipment : 80 m Square Guyed Lattice Tower
Elevation (m) : 900
Latitude (positive North,decimal degrees) : 9.5
Longitude (positive East,decimal degrees) : 41.25

TIME
Time Zone : UTC+0:00
10 minute averaged data, computed from at least 1 Hz observations

SENSOR SUMMARY
Sensor manufacturer;Height;Orientation;Sensor Type;Model;Start Date;End Date;Serial Number;Slope;Offset
Maker;80m;0°;anemometer;A;20190101;20190201;1;0.046;0.24
Maker;80m;0°;anemometer;A;20190201;-;1;0.0461;0.25
Maker;80m;180°;anemometer;A;20190101;-;2;0.046;0.24
Maker;78m;180°;wind_vane;B;20190101;-;3;1;0
Maker;60m;0°;anemometer;A;20190101;-;4;0.046;0.24
Maker;40m;0°;anemometer;A;20190101;-;5;0.046;0.24
Maker;10m;0°;thermometer;C;20190101;-;6;55;-86

FIELDS
time : Date and Time according to ISO8601 (YYYY-MM-DD hh:mm)
"""


def write_named(path, t, u, blank=()):
    sens = [("a40", (40 / 80) ** 0.15), ("a60", (60 / 80) ** 0.15), ("a80T0deg", 1.0), ("a80T180deg", 1.01)]
    cols = ["time"] + [f"{s}_wind_speed_{k}" for s, _ in sens for k in ("min", "max", "mean", "stddev", "Gust")] \
        + [f"{s}_turbulence_intensity" for s, _ in sens] + ["d78_wind_direction_mean", "d78_wind_direction_stddev",
                                                            "d78_wind_direction_GustDir", "t10_temperature_mean", "Comments"]
    rows = []
    for i, ts in enumerate(t):
        cells = [ts.strftime("%Y-%m-%d %H:%M")]
        for _, k in sens:
            m = u[i] * k
            cells += [f"{0.7 * m:.4f}", f"{1.3 * m:.4f}", f"{m:.4f}", f"{0.1 * m:.4f}", f"{1.25 * m:.4f}"]
        cells += ["0.1"] * 4 + ["95.0", "4.0", "97.0", "21.5", ""]
        if i in blank:
            cells[11:16] = ["nan"] * 5
            cells[-1] = "a80T0deg_wind_speed (flat line);"
        rows.append(",".join(cells))
    path.write_text(",".join(cols) + "\n" + "\n".join(rows) + "\n", encoding="utf-8")


def test_the_named_column_mast_layout_is_read_with_its_text_header(tmp_path):
    t, v = _mast(start="2019-01-01", days=40)
    f = tmp_path / "wind-measurements_testland_testplain_wb-esmap_qc.csv"
    write_named(f, t, v["SW80"], blank=range(50, 80))
    (tmp_path / "wind-measurements_testland_testplain_wb-esmap_header.csv").write_text(NAMED_HEADER, encoding="utf-8-sig")
    assert esmap.looks_like_esmap(f) and toa5_mast.text_reader(f) is esmap.read_esmap
    assert not esmap.looks_like_esmap(tmp_path / "wind-measurements_testland_testplain_wb-esmap_header.csv")
    info, df = esmap.read_esmap(f)
    assert [c for c in df.columns if c.endswith("_Avg")] == ["V1_40m_Avg", "V2_60m_Avg", "V3_80m_Avg", "V4_80m_Avg",
                                                              "D1_78m_Avg", "TA1_10m_Avg"]
    assert not [c for c in df.columns if "Gust" in c or "turbulence" in c]          # worked out by the publisher: left out
    assert len(df) == len(t) and df["V3_80m_Avg"].isna().sum() == 30
    assert df["V3_80m_Avg"].mean() == pytest.approx(np.delete(v["SW80"], range(50, 80)).mean(), rel=1e-4)
    assert df["V3_80m_Max"].iloc[0] == pytest.approx(1.3 * v["SW80"][0], rel=1e-3)
    booms = {m["esmap_column"]: m.get("boom_deg") for m in info["column_map"]}
    assert booms["a80T0deg"] == 0.0 and booms["a80T180deg"] == 180.0 and booms["a60"] is None
    assert info["station"] == "ZZ_Wind_Testplain" and info["site"] == {"lat": 9.5, "lon": 41.25, "elevation_m": 900.0,
                                                                        "elevation_in_m": True, "utc_offset_h": 0.0}
    notes = " | ".join(info["notes"])
    assert "remark on 30 of" in notes and "time stamps in UTC+0:00" in notes and "more than one calibration period" in notes
    assert "the header lists" not in notes                                           # 40, 60 and 80 m on both sides


def test_a_folder_with_the_named_layout_runs_through_the_checks(tmp_path):
    data = tmp_path / "mast"
    data.mkdir()
    t, v = _mast(start="2019-01-01", days=45)
    write_named(data / "wind-measurements_testland_testplain_wb-esmap_qc.csv", t, v["SW80"])
    (data / "wind-measurements_testland_testplain_wb-esmap_header.csv").write_text(NAMED_HEADER, encoding="utf-8-sig")
    det = intake.detect(data)
    assert det["format"] == "esmap" and det["counts"]["esmap"] == 1
    res = intake.run_checks(data, tmp_path / "out", site_name="Testplain", log=lambda m: None)
    assert res["top_height_m"] == 80.0 and res["lat"] == pytest.approx(9.5) and res["lon"] == pytest.approx(41.25)
    assert res["shear_alpha"] == pytest.approx(0.15, abs=0.01)


def test_the_lidar_layout_is_read_and_a_height_the_header_does_not_list_is_said(tmp_path):
    t = pd.date_range("2020-01-01 00:10", periods=300, freq="10min")
    u = 6.0 + np.sin(np.arange(300) / 20)
    heights = (40, 80, 120)
    cols = ["Timestamp (end of interval)", "Int Temp (\xb0C)", "Vbatt (V)"]
    for h in heights:
        cols += [f"{h}m Wind Speed (m/s)", f"{h}m Wind Speed Dispersion (m/s)", f"{h}m Wind Speed min (m/s)",
                 f"{h}m Wind Speed max (m/s)", f"{h}m Wind Direction (\xb0)", f"{h}m Z-wind (m/s)", f"{h}m CNR (dB)",
                 f"{h}m Data Availability (%)"]
    rows = []
    for i, ts in enumerate(t):
        cells = [ts.strftime("%Y-%m-%d %H:%M:%S"), "30.1", "12.4"]
        for h in heights:
            m = u[i] * (h / 80) ** 0.2
            cells += ([f"{m:.2f}", "0.80", f"{0.6 * m:.2f}", f"{1.4 * m:.2f}", "110.5", "0.02", "-18.0", "97"]
                      if not (h == 120 and i < 100) else ["NaN"] * 7 + ["0"])
        rows.append(",".join(cells))
    f = tmp_path / "wind-measurements_testland_testlidar_wb-esmap_qc.csv"
    f.write_bytes((",".join(cols) + "\n" + "\n".join(rows) + "\n").encode("latin-1"))    # as published: not UTF-8
    (tmp_path / "wind-measurements_testland_testlidar_wb-esmap_header.csv").write_bytes((
        "Commissioned by The World Bank\n\nLOCATION,\nSite Name,Testlidar\nEquipment,LiDAR\nElevation (m),1500\n"
        "\"Latitude (positive North, decimal degrees)\",9.75\n\"Longitude (positive East, decimal degrees)\",39.5\n,\n"
        "TIME,\nTime Zone,UTC+0\n,\nSENSOR SUMMARY,\nSensor manufacturer,Measurement Heights,Orientation,Sensor Type,"
        "Model,Start Date,End Date,Serial Number,Slope,Offset\nMaker,40,+12.6,LiDAR,Profiler,01/01/20,-,X1,0,0\n,80\n,\n"
        "FIELDS,\nXm Wind Direction (\xb0),Mean wind Direction\n").encode("latin-1"))
    assert esmap.looks_like_esmap(f)
    info, df = esmap.read_esmap(f)
    assert [c for c in df.columns if c.endswith("_Avg")] == ["V1_40m_Avg", "D1_40m_Avg", "V2_80m_Avg", "D2_80m_Avg",
                                                              "V3_120m_Avg", "D3_120m_Avg"]
    assert "V2_80m_Std" in df.columns and not [c for c in df.columns if "CNR" in c or "Z-wind" in c]
    assert {"V2_80m_Avail", "D2_80m_Avail", "V3_120m_Avail"} <= set(df.columns)              # carried for the checks
    assert df["V3_120m_Avail"].iloc[0] == 0 and df["V2_80m_Avail"].iloc[0] == 97
    assert df["V2_80m_Avg"].mean() == pytest.approx(np.round(u, 2).mean(), rel=1e-6) and df["V3_120m_Avg"].isna().sum() == 100
    assert info["model"] == "ESMAP LiDAR profile CSV" and info["site"]["lat"] == 9.75 and info["site"]["utc_offset_h"] == 0.0
    notes = " | ".join(info["notes"])
    assert "marks the END of its ten minutes" in notes
    assert "the header lists wind speed at 40, 80 m; the data columns give 40, 80, 120 m" in notes


def test_the_other_spellings_of_the_named_layout_lose_no_anemometer(tmp_path):
    """Seen in the published campaigns: two makes of cup at one height (a80T, a80V), booms with decimals, a boom the
    file calls "nan", humidity without "relative", 9999 for a missing value and day-first time stamps."""
    t = pd.date_range("2018-03-10", periods=144 * 20, freq="10min")                 # runs past day 12: day and month cannot swap
    u = 5.0 + np.sin(np.arange(len(t)) / 30)
    names = ["a20T245.0deg", "a60Tnandeg", "a80T", "a80V"]
    cols = ["time"] + [f"{s}_wind_speed_{k}" for s in names for k in ("mean", "stddev")] + [
        "a80T_turbulence_intensity", "a80T_vertical_wind_speed_mean", "a80T_met_wind_speed_mean", "d78.5_wind_direction_mean",
        "h5_humidity_mean", "t76_temperature_mean", "t76_temperature_internal_upper", "v1_voltage_internal_mean"]
    rows = []
    for i, ts in enumerate(t):
        cells = [ts.strftime("%d/%m/%Y %H:%M")]
        for k in (0.8, 0.95, 1.0, 1.02):
            cells += [f"{u[i] * k:.3f}", "0.500"] if i >= 40 else ["9999", "9999"]
        rows.append(",".join(cells + ["0.1", "-0.2", "77.0", "270.0", "60.0", "25.0", "31.0", "12.1"]))
    f = tmp_path / "wind-measurements_testland_testridge_wb-esmap-qc.csv"
    f.write_text(",".join(cols) + "\n" + "\n".join(rows) + "\n")
    info, df = esmap.read_esmap(f)
    assert [c for c in df.columns if c.endswith("_Avg")] == ["V1_20m_Avg", "V2_60m_Avg", "V3_80m_Avg", "V4_80m_Avg",
                                                              "D1_78.5m_Avg", "RH1_5m_Avg", "TA1_76m_Avg"]
    assert len(df) == len(t) and info["bad_lines"] == 0 and df.index[-1] == t[-1]    # every day-first stamp read
    assert df["V3_80m_Avg"].isna().sum() == 40 and df["V3_80m_Avg"].max() < 7        # 9999 is a gap, never a wind speed
    assert df["V4_80m_Avg"].mean() == pytest.approx((u[40:] * 1.02).mean(), rel=1e-3)
    marks = {m["esmap_column"]: m for m in info["column_map"]}
    assert marks["a20T245.0deg"]["boom_deg"] == 245.0 and marks["a80T"]["mark"] == "T" and marks["a80V"]["mark"] == "V"
    assert marks["a60Tnandeg"].get("mark") == "Tnandeg"
    notes = " | ".join(info["notes"])
    assert "met_wind_speed_mean" in notes and "vertical_wind_speed_mean" in notes and "temperature_internal_upper" in notes


def test_a_lidar_file_with_run_together_column_names_is_read(tmp_path):
    t = pd.date_range("2017-06-04 10:50", periods=50, freq="10min")
    cols = ["Timestamp", "IntTemp", "Vbatt"] + [f"{h}m{w}" for h in (40, 100) for w in (
        "WindSpeed", "WindSpeedDispersion", "WindSpeedmax", "WindSpeedmin", "WindDirection", "Zwind", "CNR", "DataAvailability")]
    rows = [",".join([ts.strftime("%Y-%m-%d %H:%M:%S"), "33.4", "NaN", "9.35", "0.57", "10.10", "8.24", "163.4", "0.08",
                      "-15.2", "76.0", "10.86", "0.22", "11.30", "10.53", "159.8", "0.08", "-13.0", "76.0"]) for ts in t]
    f = tmp_path / "wind-measurements_testland_testcoast_wb-esmap_qc.csv"
    f.write_text(",".join(cols) + "\n" + "\n".join(rows) + "\n")
    assert esmap.looks_like_esmap(f)
    info, df = esmap.read_esmap(f)
    assert list(df.columns) == ["V1_40m_Avg", "V1_40m_Std", "V1_40m_Max", "V1_40m_Min", "D1_40m_Avg",
                                "V2_100m_Avg", "V2_100m_Std", "V2_100m_Max", "V2_100m_Min", "D2_100m_Avg",
                                "V1_40m_Avail", "D1_40m_Avail", "V2_100m_Avail", "D2_100m_Avail"]       # availability for the checks
    assert df["V2_100m_Avg"].mean() == pytest.approx(10.86) and df["V1_40m_Max"].iloc[0] == 10.10 and len(df) == 50
    assert any("does not say whether a time stamp marks the start or the end" in n for n in info["notes"])
    (tmp_path / "wind-measurements_testland_testcoast_wb-esmap_header.csv").write_text(
        "LOCATION,,,\nSite Name,Testcoast,,\nElevation (m),5,,\n,,,\nTIME,,,\nTime Zone,UTC+0,,\n,,,\nSENSOR SUMMARY,,,\n"
        "Sensor manufacturer,Height,Orientation,Sensor Type,Model\nMaker, 7 m,+18,LiDAR,Profiler\n,,,\nFIELDS,,,\n"
        "Timestamp,Date and Time according to ISO8601 (YYYY-MM-DD hh:mm:ss) (end of interval),,\n")
    info, _ = esmap.read_esmap(f)
    notes = " | ".join(info["notes"])                 # the 7 m is where the device stands: never read as a measuring height
    assert "the header lists" not in notes and "marks the END of its ten minutes" in notes and info["station"] == "Testcoast"


def test_lidar_records_the_instrument_rated_poor_are_left_out_at_their_height_and_said(tmp_path):
    data = tmp_path / "lidar"
    data.mkdir()
    n = 144 * 40
    t = pd.date_range("2020-01-01 00:10", periods=n, freq="10min")
    rng = np.random.default_rng(3)
    u = np.clip(6.5 + 1.5 * np.sin(np.arange(n) / 70) + rng.normal(0, 0.6, n), 0.5, None)
    poor = np.zeros(n, bool)
    poor[1000:1300] = True                                   # fog: 300 records rated poor at 120 m, reading high
    heights = (40, 80, 120)
    cols = ["Timestamp (end of interval)"]
    for h in heights:
        cols += [f"{h}m Wind Speed (m/s)", f"{h}m Wind Speed Dispersion (m/s)", f"{h}m Wind Direction (\xb0)",
                 f"{h}m Data Availability (%)"]
    rows = []
    for i, ts in enumerate(t):
        cells = [ts.strftime("%Y-%m-%d %H:%M:%S")]
        for h in heights:
            m = u[i] * (h / 80) ** 0.2
            bad = h == 120 and poor[i]
            cells += [f"{m * (2.0 if bad else 1.0):.3f}", "0.80", f"{(200 + i % 50):.1f}", "40" if bad else "98"]
        rows.append(",".join(cells))
    (data / "wind-measurements_testland_foglidar_wb-esmap_qc.csv").write_bytes(
        (",".join(cols) + "\n" + "\n".join(rows) + "\n").encode("latin-1"))
    res = intake.run_checks(data, tmp_path / "out", site_name="Foglidar", log=lambda m: None)
    assert res["top_height_m"] == 120.0
    by = {f["sensor"]: f for f in res["flags"]}
    top = next(k for k in by if "120" in k and "WS" in k)
    assert by[top]["availability"] == 300 and sum(f["availability"] for f in res["flags"]) == 600     # speed and direction at 120 m
    assert all(by[k]["availability"] == 0 for k in by if "120" not in k)
    good = np.round(u * 1.5 ** 0.2, 3)[~poor].mean()
    assert res["mean_ws"] == pytest.approx(good, rel=0.002)                                  # the poor records left out
    assert any("availability" in x and "80 %" in x for x in res["findings"])
