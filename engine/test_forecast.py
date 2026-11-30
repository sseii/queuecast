"""API 키 없이 실행: python -m unittest test_forecast -v (engine 폴더에서)."""
import csv
import io
import json
import os
import tempfile
import time
import unittest
from datetime import datetime
from unittest import mock

import feel
import forecast
import kopis
from common import KST, ApiError

REPLAY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "analysis", "replay_input.csv")
GUIDE = "화요일 ~ 금요일(19:30), 토요일 ~ 일요일(14:00,18:30), HOL(15:00)"


def _num(v):
    return float(v) if v not in ("", None) else None


def replay(day):
    """replay_input.csv에서 그날의 날씨(kma.to_hourly 형식)와 공연장명·시작 시각."""
    with open(REPLAY, encoding="utf-8-sig") as f:
        rows = [r for r in csv.DictReader(f) if r["date"] == day]
    weather = {day: {f"{int(r['hour']):02d}:00": {"temp": _num(r["temp"]), "humidity": _num(r["humidity"]),
                                                   "wind": _num(r["wind"])} for r in rows}}
    return weather, rows[0]["venue"], rows[0]["start_time"]


def build_one(day, guide, weather, venue_name):
    detail = {"id": "PFTEST", "title": "test", "venue": kopis.venue_code(venue_name), "from": day, "to": day,
              "time_guide": guide}
    now = datetime.fromisoformat(day + "T05:30:00").replace(tzinfo=KST)
    data = forecast.build([detail], weather, now, None)
    assert len(data["shows"]) == 1
    return data["shows"][0]


class LevelTest(unittest.TestCase):
    def test_summer_boundaries(self):
        self.assertEqual(feel.level(32.9, "summer"), "safe")
        self.assertEqual(feel.level(33, "summer"), "caution")
        self.assertEqual(feel.level(35, "summer"), "warning")
        self.assertEqual(feel.level(38, "summer"), "danger")

    def test_winter_boundaries(self):
        self.assertEqual(feel.level(-9.9, "winter"), "safe")
        self.assertEqual(feel.level(-10, "winter"), "caution")
        self.assertEqual(feel.level(-25, "winter"), "warning")

    def test_none(self):
        self.assertIsNone(feel.level(None, "summer"))

    def test_season(self):
        self.assertEqual(feel.season(5), "summer")
        self.assertEqual(feel.season(9), "summer")
        self.assertEqual(feel.season(10), "winter")
        self.assertEqual(feel.season(4), "winter")


class WinterFormulaTest(unittest.TestCase):
    def test_warm_returns_temp(self):
        self.assertEqual(feel.winter_feel(10.5, 5.0), 10.5)

    def test_calm_returns_temp(self):
        self.assertEqual(feel.winter_feel(-5.0, 1.2), -5.0)

    def test_applies_formula(self):
        self.assertEqual(feel.winter_feel(-5.0, 1.3), round(feel.winter_feel(-5.0, 1.3), 1))
        self.assertLess(feel.winter_feel(-5.0, 5.0), -5.0)

    def test_missing(self):
        self.assertIsNone(feel.winter_feel(None, 3.0))
        self.assertIsNone(feel.summer_feel(30.0, None))


class StartTimeTest(unittest.TestCase):
    def test_weekday_range(self):
        self.assertEqual(forecast.start_time(GUIDE, "2026-12-02"), "19:30")   # 수

    def test_weekend_earliest(self):
        self.assertEqual(forecast.start_time(GUIDE, "2026-12-05"), "14:00")   # 토

    def test_holiday(self):
        self.assertEqual(forecast.start_time(GUIDE, "2026-12-25"), "15:00")   # 금, 성탄절

    def test_no_show_day(self):
        self.assertIsNone(forecast.start_time(GUIDE, "2026-11-30"))           # 월

    def test_comma_list(self):
        self.assertEqual(forecast.start_time("토요일, 일요일(17:00)", "2026-12-06"), "17:00")

    def test_none(self):
        self.assertIsNone(forecast.start_time(None, "2026-12-02"))

    def test_unparsable(self):
        self.assertIsNone(forecast.start_time("추후 공지", "2026-12-02"))

    def test_day_type(self):
        self.assertEqual(forecast.day_type("2026-12-25"), "weekend")
        self.assertEqual(forecast.day_type("2026-12-05"), "weekend")
        self.assertEqual(forecast.day_type("2026-12-02"), "weekday")


class ReplayTest(unittest.TestCase):
    def test_2025_07_26_kspo(self):
        weather, venue, st = replay("2025-07-26")
        self.assertEqual(st, "18:00")
        s = build_one("2025-07-26", "토요일(18:00)", weather, venue)
        self.assertEqual(s["venue"], "KSPO DOME")
        self.assertEqual(s["day_type"], "weekend")
        self.assertEqual(s["wait_window"], {"start": "14:00", "end": "18:00"})
        self.assertEqual(s["season"], "summer")
        self.assertEqual(len(s["hourly"]), 5)
        self.assertEqual(s["risk"]["level"], "warning")
        self.assertEqual(s["recommended_arrival"], "16:30")
        self.assertTrue(s["forecast_available"])

    def test_2025_02_07_olympic_hall(self):
        weather, venue, st = replay("2025-02-07")
        self.assertEqual(st, "20:00")
        s = build_one("2025-02-07", "금요일(20:00)", weather, venue)
        self.assertEqual(s["venue"], "올림픽홀")
        self.assertEqual(s["day_type"], "weekday")
        self.assertEqual(s["wait_window"], {"start": "18:00", "end": "20:00"})
        self.assertEqual(s["season"], "winter")
        self.assertEqual(s["risk"]["level"], "caution")
        self.assertEqual(s["recommended_arrival"], "18:30")
        self.assertEqual(s["expected_audience"], 3000)
        self.assertEqual(s["scale"], "small")
        self.assertEqual(s["exposed_people"], 3000)   # caution → 객석 수

    def test_2025_07_26_kspo_audience(self):
        weather, venue, _ = replay("2025-07-26")
        s = build_one("2025-07-26", "토요일(18:00)", weather, venue)
        self.assertEqual((s["expected_audience"], s["scale"], s["exposed_people"]), (15000, "large", 15000))


class ScaleTest(unittest.TestCase):
    def test_boundaries(self):
        self.assertEqual(forecast.scale(4999), "small")
        self.assertEqual(forecast.scale(5000), "medium")
        self.assertEqual(forecast.scale(9999), "medium")
        self.assertEqual(forecast.scale(10000), "large")
        self.assertIsNone(forecast.scale(None))

    def test_venue_table(self):
        self.assertEqual(forecast.VENUE_AUDIENCE["핸드볼경기장"], 6500)
        self.assertEqual(forecast.scale(forecast.VENUE_AUDIENCE["핸드볼경기장"]), "medium")
        self.assertEqual(forecast.scale(forecast.VENUE_AUDIENCE["우리금융아트홀"]), "small")
        self.assertIsNone(forecast.VENUE_AUDIENCE["기타"])


def w(temp, hum=50.0, wind=2.0):
    return {"temp": temp, "humidity": hum, "wind": wind}


class FillTest(unittest.TestCase):
    DAY = "2026-11-29"            # 일요일, "일요일(17:00)" → 대기 13:00~17:00
    NOW = datetime(2026, 11, 26, 5, 30, tzinfo=KST)

    def show(self, hours):
        detail = {"id": "F", "venue": "KSPO DOME", "from": self.DAY, "to": self.DAY, "time_guide": "일요일(17:00)"}
        return forecast.build([detail], {self.DAY: hours}, self.NOW, None)["shows"][0]

    def test_interpolate_3_hourly(self):
        s = self.show({"12:00": w(3.0, 40.0, 1.0), "15:00": w(6.0, 70.0, 4.0), "18:00": w(0.0, 70.0, 4.0)})
        self.assertEqual([h["time"] for h in s["hourly"]], ["13:00", "14:00", "15:00", "16:00", "17:00"])
        self.assertEqual([h["filled"] for h in s["hourly"]], [True, True, False, True, True])
        h13 = s["hourly"][0]
        self.assertEqual((h13["temp"], h13["humidity"], h13["wind"]), (4.0, 50, 2.0))
        self.assertEqual(s["hourly"][4]["temp"], 2.0)                         # 15시 6℃ → 18시 0℃의 2/3
        self.assertEqual(h13["feel"], feel.feel(4.0, 50.0, 2.0, "winter"))   # 채운 값으로 체감 계산
        self.assertEqual(s["data_status"], "ok")
        self.assertTrue(s["forecast_available"])

    def test_partial_when_no_after_value(self):
        s = self.show({"12:00": w(3.0), "15:00": w(6.0)})
        self.assertEqual([h["time"] for h in s["hourly"]], ["13:00", "14:00", "15:00"])
        self.assertEqual(s["data_status"], "partial")

    def test_ok_when_full(self):
        s = self.show({f"{h:02d}:00": w(5.0) for h in range(13, 18)})
        self.assertEqual(s["data_status"], "ok")
        self.assertFalse(any(h["filled"] for h in s["hourly"]))

    def test_partial_when_no_start_time(self):
        s = build_one("2026-12-05", "추후 공지", {}, "올림픽공원 (올림픽홀)")
        self.assertEqual(s["data_status"], "partial")


class KopisTest(unittest.TestCase):
    def test_in_park(self):
        self.assertTrue(forecast.in_park({"facility": "올림픽공원 (KSPO DOME(체조경기장))"}))
        self.assertTrue(forecast.in_park({"facility": "올림픽공원 (뮤즈라이브)"}))
        self.assertFalse(forecast.in_park({"facility": "샤롯데씨어터"}))
        self.assertFalse(forecast.in_park({"facility": None}))

    def test_keep_venue(self):
        self.assertTrue(forecast.keep_venue({"facility": "올림픽공원 (올림픽홀)", "venue": "올림픽홀"}))
        self.assertFalse(forecast.keep_venue({"facility": "올림픽공원 (뮤즈라이브)", "venue": "기타"}))
        self.assertFalse(forecast.keep_venue({"facility": "다른 공원 (KSPO DOME)", "venue": "KSPO DOME"}))

    def test_call_gap(self):
        stamps = []
        with mock.patch.object(forecast, "get", side_effect=lambda *a, **k: stamps.append(time.monotonic())):
            for _ in range(3):
                forecast._kopis_get("u", {}, "test")
        gaps = [b - a for a, b in zip(stamps, stamps[1:])]
        self.assertTrue(all(g >= forecast.KOPIS_GAP_S - 0.01 for g in gaps), gaps)


class ParkingFacilityTest(unittest.TestCase):
    def test_parking_from_analysis(self):
        self.assertEqual(forecast.parking_eta("KSPO DOME", "weekend"), "13:00")
        self.assertIsNone(forecast.parking_eta("KSPO DOME", "weekday"))     # eta null
        self.assertIsNone(forecast.parking_eta("기타", "weekend"))           # 표에 없음
        self.assertIsNone(forecast.parking_eta("KSPO DOME", "weekend", table={}))

    def test_parking_in_show(self):
        weather, venue, _ = replay("2025-07-26")
        s = build_one("2025-07-26", "토요일(18:00)", weather, venue)
        self.assertEqual(s["parking_full_eta"], "13:00")

    def test_facilities_sorted_and_limited(self):
        data = {"venues": {"A": {"lat": 37.5, "lng": 127.0}},
                "facilities": [{"type": "화장실", "place": f"p{i}", "detail": "", "lat": 37.5 + i * 0.001, "lng": 127.0}
                               for i in (4, 1, 3, 2, 5)]
                + [{"type": "음수대", "place": "w", "detail": "d", "lat": 37.5, "lng": 127.001}]}
        out = forecast.nearest_facilities("A", data)
        self.assertEqual([(f["type"], f["place"]) for f in out],
                         [("음수대", "w"), ("화장실", "p1"), ("화장실", "p2"), ("화장실", "p3")])
        self.assertEqual(set(out[0]), {"type", "place", "detail", "lat", "lng", "distance_m"})
        self.assertAlmostEqual(out[1]["distance_m"], 111, delta=1)          # 위도 0.001도 ≈ 111m

    def test_facilities_real_file(self):
        out = forecast.nearest_facilities("KSPO DOME")
        for t in forecast.FACILITY_TYPES:
            ds = [f["distance_m"] for f in out if f["type"] == t]
            self.assertTrue(1 <= len(ds) <= 3, t)
            self.assertEqual(ds, sorted(ds))
        self.assertEqual(forecast.nearest_facilities("기타"), [])


class StaleTest(unittest.TestCase):
    OLD = {"generated_at": "2026-11-25T05:30:00+09:00", "stale": False, "shows": [{"id": "OLD"}]}

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "forecast.json")

    def tearDown(self):
        self.dir.cleanup()

    def write_old(self):
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.OLD, f)

    def read(self):
        with open(self.path, encoding="utf-8") as f:
            return json.load(f)

    def run_main(self, side_effect=None, return_value=None):
        err = io.StringIO()
        with mock.patch.object(forecast, "run", side_effect=side_effect, return_value=return_value), \
                mock.patch("sys.stderr", err):
            code = forecast.main([], out_path=self.path)
        return code, err.getvalue()

    def test_api_error_keeps_old_file(self):
        self.write_old()
        code, log = self.run_main(side_effect=ApiError("기상청 단기예보 HTTP 500"))
        self.assertEqual(code, 1)
        self.assertEqual(self.read(), dict(self.OLD, stale=True))
        self.assertEqual(os.listdir(self.dir.name), ["forecast.json"])        # 임시 파일 안 남음

    def test_other_error_hides_message(self):
        self.write_old()
        code, log = self.run_main(side_effect=RuntimeError("https://x/?serviceKey=SECRET"))
        self.assertEqual(code, 1)
        self.assertTrue(self.read()["stale"])
        self.assertNotIn("SECRET", log)
        self.assertNotIn("http", log)

    def test_no_old_file_writes_nothing(self):
        code, _ = self.run_main(side_effect=ApiError("x"))
        self.assertEqual(code, 1)
        self.assertEqual(os.listdir(self.dir.name), [])

    def test_success_writes_stale_false(self):
        self.write_old()
        now = datetime(2026, 11, 25, 5, 30, tzinfo=KST)
        code, _ = self.run_main(return_value=forecast.build([], {}, now, None))
        self.assertEqual(code, 0)
        self.assertFalse(self.read()["stale"])
        self.assertEqual(self.read()["shows"], [])


class WeatherOnlyTest(unittest.TestCase):
    """--weather-only: 오늘 공연만 기상 갱신, KOPIS 호출 없음."""
    TODAY, TOMORROW = "2026-11-28", "2026-11-29"            # 토, 일
    NOW = datetime(2026, 11, 28, 14, 30, tzinfo=KST)

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "forecast.json")
        details = [{"id": "T", "venue": "KSPO DOME", "from": self.TODAY, "to": self.TOMORROW,
                    "time_guide": "토요일(18:00), 일요일(17:00)"}]
        old_weather = {self.TODAY: {f"{h:02d}:00": w(5.0) for h in range(14, 19)},
                       self.TOMORROW: {f"{h:02d}:00": w(4.0) for h in range(13, 18)}}
        old_now = datetime(2026, 11, 28, 5, 30, tzinfo=KST)
        self.old = forecast.build(details, old_weather, old_now, "2026-11-28T05:00:00+09:00")

    def tearDown(self):
        self.dir.cleanup()

    def write(self, data):
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)

    def read(self):
        with open(self.path, encoding="utf-8") as f:
            return json.load(f)

    def run_main(self, kma_result=None, kma_error=None, now=None):
        fetch = mock.Mock(side_effect=kma_error, return_value=kma_result)
        no_kopis = mock.Mock(side_effect=AssertionError("KOPIS 호출 금지"))
        with mock.patch.object(forecast.kma, "fetch_hourly", fetch), \
                mock.patch.object(forecast.kopis, "fetch_list", no_kopis), \
                mock.patch.object(forecast.kopis, "fetch_detail", no_kopis), \
                mock.patch.object(forecast, "now_kst", return_value=now or self.NOW), \
                mock.patch("sys.stderr", io.StringIO()) as err:
            code = forecast.main(["--weather-only"], out_path=self.path)
        return code, fetch, no_kopis, err.getvalue()

    def test_refresh_today_only(self):
        self.write(self.old)
        # 14:00 발표라 15시부터만 있음, 기온이 확 내려감
        kma_result = {"base_date": "20261128", "base_time": "1400",
                      "hourly": {self.TODAY: {f"{h:02d}:00": w(-12.0, 50.0, 6.0) for h in range(15, 19)}}}
        code, fetch, no_kopis, _ = self.run_main(kma_result)
        self.assertEqual(code, 0)
        fetch.assert_called_once()
        no_kopis.assert_not_called()
        new = self.read()
        self.assertEqual(new["weather_base"], "2026-11-28T14:00:00+09:00")
        self.assertEqual(new["generated_at"], "2026-11-28T14:30:00+09:00")
        self.assertFalse(new["stale"])
        today, tomorrow = new["shows"]
        self.assertEqual(today["hourly"][0]["temp"], 5.0)            # 지난 14시는 기존 값 유지
        self.assertEqual(today["hourly"][1]["temp"], -12.0)          # 15시부터 새 값
        self.assertEqual(today["risk"]["level"], "caution")
        self.assertEqual(today["recommended_arrival"], "16:30")
        self.assertEqual(today["exposed_people"], 15000)
        self.assertEqual(today["data_status"], "ok")
        self.assertEqual(today["facilities"], self.old["shows"][0]["facilities"])   # 기상 외 필드는 그대로
        self.assertEqual(tomorrow, self.old["shows"][1])                            # 내일 공연은 손대지 않음

    def test_no_show_today(self):
        self.write(self.old)
        before = os.stat(self.path).st_mtime_ns, self.read()
        code, fetch, no_kopis, log = self.run_main(now=datetime(2026, 11, 27, 14, 30, tzinfo=KST))
        self.assertEqual(code, 0)
        fetch.assert_not_called()
        no_kopis.assert_not_called()
        self.assertIn("오늘 공연 없음", log)
        self.assertEqual((os.stat(self.path).st_mtime_ns, self.read()), before)

    def test_kma_failure_marks_stale(self):
        self.write(self.old)
        code, _, no_kopis, _ = self.run_main(kma_error=ApiError("기상청 단기예보 22 LIMITED_NUMBER_OF_SERVICE_REQUESTS_EXCEEDS_ERROR"))
        self.assertEqual(code, 1)
        no_kopis.assert_not_called()
        self.assertEqual(self.read(), dict(self.old, stale=True))

    def test_no_existing_file(self):
        code, fetch, _, log = self.run_main()
        self.assertEqual(code, 1)
        fetch.assert_not_called()
        self.assertEqual(os.listdir(self.dir.name), [])
        self.assertIn("기존 forecast.json", log)


class DetailFallbackTest(unittest.TestCase):
    """KOPIS 상세조회가 실패하면 직전 forecast.json의 같은 공연으로 대신한다."""
    NOW = datetime(2026, 11, 29, 11, 30, tzinfo=KST)                  # 일요일, 14:00 회차 시작 전
    LISTED = {"id": "PF293285", "title": "최현우 30주년 기념 공연: LEGACY", "from": "2026-11-20", "to": "2026-12-31",
              "facility": "올림픽공원"}

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "forecast.json")

    def tearDown(self):
        self.dir.cleanup()

    def write_prev(self):
        details = [{"id": "PF293285", "title": "최현우 30주년 기념 공연: LEGACY", "genre": "서커스/마술",
                    "venue": "우리금융아트홀", "from": "2026-11-20", "to": "2026-12-31",
                    "time_guide": "수요일(19:30), 일요일(14:00)"}]
        prev = forecast.build(details, {}, datetime(2026, 11, 29, 5, 30, tzinfo=KST), None)
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(prev, f, ensure_ascii=False)
        return prev

    def run_engine(self):
        kma_result = {"base_date": "20261129", "base_time": "1400", "hourly": {}}
        with mock.patch.object(forecast.kopis, "fetch_list", return_value=[dict(self.LISTED)]), \
                mock.patch.object(forecast.kopis, "fetch_detail", side_effect=ApiError("KOPIS 공연상세 HTTP 400")) as fd, \
                mock.patch.object(forecast.kma, "fetch_hourly", return_value=kma_result), \
                mock.patch.object(forecast, "now_kst", return_value=self.NOW), \
                mock.patch.object(forecast.time, "sleep"), \
                mock.patch("sys.stderr", io.StringIO()) as err:
            data = forecast.run(self.path)
        return data, fd, err.getvalue()

    def test_uses_previous_on_failure(self):
        prev = self.write_prev()
        data, fd, log = self.run_engine()
        self.assertEqual(fd.call_count, 4)                               # 2·5·10초 간격으로 총 4번 시도
        self.assertEqual([(s["date"], s["start_time"]) for s in data["shows"]],
                         [("2026-11-29", "14:00"), ("2026-12-02", "19:30"), ("2026-12-06", "14:00"),
                          ("2026-12-09", "19:30"), ("2026-12-13", "14:00")])                   # 14일 범위의 수·일
        s = data["shows"][0]
        self.assertEqual((s["venue"], s["genre"], s["expected_audience"]), ("우리금융아트홀", "서커스/마술", 1200))
        self.assertEqual(s["facilities"], prev["shows"][0]["facilities"])
        self.assertIn("직전 forecast.json 값으로 대체", log)

    def test_skip_when_no_previous(self):
        data, _, log = self.run_engine()
        self.assertEqual(data["shows"], [])
        self.assertIn("직전 파일에도 없음", log)

    def test_detail_from_previous_guide(self):
        prev = [{"id": "X", "date": "2026-12-02", "start_time": "19:30", "venue": "올림픽홀", "genre": "대중음악"},
                {"id": "X", "date": "2026-11-29", "start_time": "14:00", "venue": "올림픽홀", "genre": "대중음악"},
                {"id": "X", "date": "2026-11-30", "start_time": None, "venue": "올림픽홀", "genre": "대중음악"}]
        det = forecast.detail_from_previous({"id": "X", "from": "2026-11-29", "to": "2026-12-02"}, prev)
        self.assertEqual(det["time_guide"], "수요일(19:30), 일요일(14:00)")
        self.assertTrue(forecast.keep_venue(det))
        self.assertIsNone(forecast.detail_from_previous({"id": "X"}, None))


class ListRangeTest(unittest.TestCase):
    """목록은 오늘~14일 뒤, 날씨는 3일 뒤까지 (#44)."""
    NOW = datetime(2026, 11, 30, 5, 30, tzinfo=KST)                     # 월
    DAYS = {"d3": "2026-12-03", "d4": "2026-12-04", "d14": "2026-12-14", "d15": "2026-12-15"}

    def build(self):
        details = [{"id": k, "title": k, "genre": "대중음악", "venue": "KSPO DOME", "from": d, "to": d,
                    "time_guide": f"{forecast.WEEKDAYS[forecast._d(d).weekday()]}요일(18:00)"}
                   for k, d in self.DAYS.items()]
        weather = {d: {f"{h:02d}:00": w(-12.0, 50.0, 6.0) for h in range(10, 19)} for d in self.DAYS.values()}
        return {s["id"]: s for s in forecast.build(details, weather, self.NOW, "2026-11-30T05:00:00+09:00")["shows"]}

    def test_constants(self):
        self.assertEqual((forecast.FORECAST_DAYS, forecast.LIST_DAYS), (3, 14))

    def test_day3_has_weather(self):
        s = self.build()["d3"]
        self.assertTrue(s["forecast_available"])
        self.assertEqual(s["data_status"], "ok")
        self.assertEqual(s["risk"]["level"], "caution")
        self.assertTrue(s["hourly"])
        self.assertIsNotNone(s["recommended_arrival"])

    def test_day4_and_day14_before_forecast(self):
        shows = self.build()
        for k in ("d4", "d14"):
            s = shows[k]
            self.assertFalse(s["forecast_available"], k)
            self.assertIsNone(s["data_status"], k)                              # partial 아님
            self.assertEqual(s["hourly"], [], k)
            self.assertEqual(s["risk"], {"level": None, "peak_feel": None, "peak_time": None}, k)
            self.assertIsNone(s["recommended_arrival"], k)
            self.assertIsNone(s["exposed_people"], k)
            # 공연 정보는 정상
            self.assertEqual(s["start_time"], "18:00", k)
            self.assertIsNotNone(s["wait_window"]["start"], k)
            self.assertEqual((s["expected_audience"], s["scale"]), (15000, "large"), k)
            self.assertTrue(s["facilities"], k)
            self.assertIn("parking_full_eta", s)

    def test_day15_excluded(self):
        self.assertNotIn("d15", self.build())

    def test_weather_only_leaves_far_shows(self):
        data = forecast.build([{"id": "T", "venue": "KSPO DOME", "from": "2026-11-30", "to": "2026-11-30",
                                "time_guide": "월요일(19:00)"},
                               {"id": "F", "venue": "KSPO DOME", "from": "2026-12-10", "to": "2026-12-10",
                                "time_guide": "목요일(19:00)"}], {}, self.NOW, None)
        new = forecast.refresh_weather(data, {"2026-11-30": {f"{h:02d}:00": w(5.0) for h in range(17, 20)}},
                                       datetime(2026, 11, 30, 14, 30, tzinfo=KST), "2026-11-30T14:00:00+09:00")
        self.assertEqual(new["shows"][1], data["shows"][1])                     # 10일 뒤 공연은 그대로
        self.assertTrue(new["shows"][0]["forecast_available"])


class ListFallbackTest(unittest.TestCase):
    """KOPIS 목록 조회가 실패하면 직전 forecast.json의 공연 목록으로 기상만 다시 계산 (#39)."""
    NOW = datetime(2026, 11, 29, 15, 0, tzinfo=KST)

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "forecast.json")

    def tearDown(self):
        self.dir.cleanup()

    def write_prev(self, shows=True):
        details = [{"id": "M", "title": "최현우", "genre": "서커스/마술", "venue": "우리금융아트홀",
                    "from": "2026-11-29", "to": "2026-12-02", "time_guide": "수요일(19:30), 일요일(14:00)"},
                   {"id": "K", "title": "조용필", "genre": "대중음악", "venue": "KSPO DOME",
                    "from": "2026-11-29", "to": "2026-11-29", "time_guide": "일요일(17:00)"}]
        prev = forecast.build(details if shows else [], {}, datetime(2026, 11, 29, 5, 30, tzinfo=KST),
                              "2026-11-29T05:00:00+09:00")
        prev["stale"] = True                          # 직전이 stale이었어도 이번에 기상을 받으면 false
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(prev, f, ensure_ascii=False)
        return prev

    def run_main(self, kma_error=None):
        kma_result = {"base_date": "20261129", "base_time": "1400",
                      "hourly": {"2026-11-29": {f"{h:02d}:00": w(-12.0, 50.0, 6.0) for h in range(13, 18)}}}
        list_fail = mock.Mock(side_effect=ApiError("KOPIS 공연목록 연결 실패 (ConnectTimeout)"))
        with mock.patch.object(forecast.kopis, "fetch_list", list_fail), \
                mock.patch.object(forecast.kopis, "fetch_detail", side_effect=AssertionError("상세 호출 안 함")), \
                mock.patch.object(forecast.kma, "fetch_hourly", side_effect=kma_error, return_value=kma_result), \
                mock.patch.object(forecast, "now_kst", return_value=self.NOW), \
                mock.patch.object(forecast.time, "sleep"), \
                mock.patch("sys.stderr", io.StringIO()) as err:
            code = forecast.main([], out_path=self.path)
        data = None
        if os.path.exists(self.path):
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
        return code, list_fail, data, err.getvalue()

    def test_uses_previous_list(self):
        self.write_prev()
        code, list_fail, data, log = self.run_main()
        self.assertEqual(code, 0)
        self.assertEqual(list_fail.call_count, 4)                        # 2·5·10초 간격 4번 시도 후 대체
        self.assertFalse(data["stale"])
        self.assertEqual(data["weather_base"], "2026-11-29T14:00:00+09:00")
        # 14:00 최현우는 시작 지남 → 제외, 17:00 조용필은 새 기상값으로 다시 계산
        self.assertEqual([(s["id"], s["date"], s["start_time"]) for s in data["shows"]],
                         [("K", "2026-11-29", "17:00"), ("M", "2026-12-02", "19:30")])
        k = data["shows"][0]
        self.assertEqual((k["venue"], k["genre"], k["risk"]["level"]), ("KSPO DOME", "대중음악", "caution"))
        self.assertIn("직전 공연 목록 사용", log)

    def test_kma_failure_still_stale(self):
        prev = self.write_prev()
        code, _, data, _ = self.run_main(kma_error=ApiError("기상청 단기예보 HTTP 500"))
        self.assertEqual(code, 1)
        self.assertEqual(data, prev)                                     # stale=true 그대로, 손대지 않음

    def test_no_previous_shows_is_failure(self):
        self.write_prev(shows=False)
        code, _, data, log = self.run_main()
        self.assertEqual(code, 1)
        self.assertTrue(data["stale"])
        self.assertNotIn("직전 공연 목록 사용", log)

    def test_no_previous_file_writes_nothing(self):
        code, _, data, _ = self.run_main()
        self.assertEqual(code, 1)
        self.assertIsNone(data)

    def test_kopis_timeout_tuple(self):
        seen = {}
        with mock.patch.object(forecast, "get", side_effect=lambda u, p, l, t: seen.setdefault("t", t)):
            forecast._kopis_get("u", {}, "test")
        self.assertEqual(seen["t"], (10, 30))


class PastShowTest(unittest.TestCase):
    """시작 시각이 지난 공연은 shows에서 뺀다 (#37)."""
    DAY = "2026-11-29"                                                  # 일요일
    DETAILS = [{"id": "M", "venue": "우리금융아트홀", "from": "2026-11-29", "to": "2026-12-02",
                "time_guide": "수요일(19:30), 일요일(14:00)"}]

    def shows_at(self, h, m):
        now = datetime(2026, 11, 29, h, m, tzinfo=KST)
        return [(s["date"], s["start_time"]) for s in forecast.build(self.DETAILS, {}, now, None)["shows"]]

    def test_one_minute_before_included(self):
        self.assertIn((self.DAY, "14:00"), self.shows_at(13, 59))

    def test_at_or_after_start_excluded(self):
        self.assertEqual(self.shows_at(14, 0), [("2026-12-02", "19:30")])
        self.assertEqual(self.shows_at(15, 43), [("2026-12-02", "19:30")])

    def test_is_past_null_start(self):
        now = datetime(2026, 11, 29, 15, 0, tzinfo=KST)
        self.assertFalse(forecast.is_past({"date": "2026-11-29", "start_time": None}, now))   # 오늘은 남김
        self.assertTrue(forecast.is_past({"date": "2026-11-28", "start_time": None}, now))    # 어제는 제외
        self.assertFalse(forecast.is_past({"date": "2026-11-29", "start_time": "15:01"}, now))
        self.assertTrue(forecast.is_past({"date": "2026-11-29", "start_time": "15:00"}, now))

    def test_unparsable_today_kept(self):
        now = datetime(2026, 11, 29, 23, 0, tzinfo=KST)
        details = [{"id": "U", "venue": "올림픽홀", "from": "2026-11-29", "to": "2026-11-29", "time_guide": "추후 공지"}]
        self.assertEqual([s["id"] for s in forecast.build(details, {}, now, None)["shows"]], ["U"])

    def test_replay_not_affected(self):
        import replay
        data = replay.build(replay.read_csv(), datetime(2026, 11, 29, 15, 0, tzinfo=KST))
        self.assertEqual([s["date"] for s in data["shows"]], ["2025-02-07", "2025-07-26"])


class WeatherOnlyPastTest(unittest.TestCase):
    """--weather-only도 지난 공연을 뺀다."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "forecast.json")
        details = [{"id": "M", "venue": "우리금융아트홀", "from": "2026-11-29", "to": "2026-12-02",
                    "time_guide": "수요일(19:30), 일요일(14:00)"},
                   {"id": "K", "venue": "KSPO DOME", "from": "2026-11-29", "to": "2026-11-29",
                    "time_guide": "일요일(17:00)"}]
        old = forecast.build(details, {}, datetime(2026, 11, 29, 5, 30, tzinfo=KST), "2026-11-29T05:00:00+09:00")
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(old, f, ensure_ascii=False)

    def tearDown(self):
        self.dir.cleanup()

    def run_at(self, h, m):
        kma_result = {"base_date": "20261129", "base_time": "1400", "hourly": {}}
        with mock.patch.object(forecast.kma, "fetch_hourly", return_value=kma_result) as fetch, \
                mock.patch.object(forecast, "now_kst", return_value=datetime(2026, 11, 29, h, m, tzinfo=KST)), \
                mock.patch("sys.stderr", io.StringIO()):
            code = forecast.main(["--weather-only"], out_path=self.path)
        with open(self.path, encoding="utf-8") as f:
            return code, fetch, json.load(f)

    def test_drops_past_and_refreshes_remaining(self):
        code, fetch, data = self.run_at(14, 30)                         # 14:00 회차는 지남, 17:00은 남음
        self.assertEqual(code, 0)
        fetch.assert_called_once()
        self.assertEqual([(s["id"], s["date"], s["start_time"]) for s in data["shows"]],
                         [("K", "2026-11-29", "17:00"), ("M", "2026-12-02", "19:30")])
        self.assertEqual(data["weather_base"], "2026-11-29T14:00:00+09:00")

    def test_no_today_left_saves_without_weather(self):
        code, fetch, data = self.run_at(17, 30)                         # 오늘 회차 모두 시작함
        self.assertEqual(code, 0)
        fetch.assert_not_called()
        self.assertEqual([(s["id"], s["date"]) for s in data["shows"]], [("M", "2026-12-02")])
        self.assertEqual(data["weather_base"], "2026-11-29T05:00:00+09:00")   # 예보는 그대로
        self.assertEqual(data["generated_at"], "2026-11-29T17:30:00+09:00")


class BuildTest(unittest.TestCase):
    def test_no_weather(self):
        s = build_one("2026-12-05", GUIDE, {}, "올림픽공원 (올림픽홀)")
        self.assertFalse(s["forecast_available"])
        self.assertEqual(s["risk"], {"level": None, "peak_feel": None, "peak_time": None})
        self.assertEqual(s["hourly"], [])
        self.assertIsNone(s["recommended_arrival"])
        self.assertEqual(s["wait_window"], {"start": "10:00", "end": "14:00"})

    def test_unparsable_start(self):
        s = build_one("2026-12-05", "추후 공지", {}, "올림픽공원 (올림픽홀)")
        self.assertIsNone(s["start_time"])
        self.assertEqual(s["wait_window"], {"start": None, "end": None})

    def test_exposed_people(self):
        weather, venue, _ = replay("2025-02-07")
        with mock.patch.dict(forecast.VENUE_AUDIENCE, {"올림픽홀": 9000}):
            s = build_one("2025-02-07", "금요일(20:00)", weather, venue)
        self.assertEqual(s["risk"]["level"], "caution")
        self.assertEqual(s["expected_audience"], 9000)
        self.assertEqual(s["exposed_people"], 9000)

    def test_range_and_sort(self):
        details = [{"id": "B", "venue": "올림픽홀", "from": "2026-11-20", "to": "2026-12-31", "time_guide": GUIDE},
                   {"id": "A", "venue": "KSPO DOME", "from": "2026-11-26", "to": "2026-11-26",
                    "time_guide": "목요일(18:00)"}]
        now = datetime(2026, 11, 25, 5, 30, tzinfo=KST)
        data = forecast.build(details, {}, now, None)
        keys = [(s["date"], s["id"]) for s in data["shows"]]
        # B: 11/25(수)부터 목록 범위 끝 12/09(14일 뒤)까지(월요일 휴연), A: 11/26(목) 18:00 이 B 19:30 보다 먼저
        self.assertEqual(keys[:5], [("2026-11-25", "B"), ("2026-11-26", "A"), ("2026-11-26", "B"),
                                    ("2026-11-27", "B"), ("2026-11-28", "B")])
        self.assertEqual(keys[-1], ("2026-12-09", "B"))
        self.assertNotIn("2026-11-30", [d for d, _ in keys])                # 월요일
        self.assertIsNone(data["weather_base"])

    def test_genre(self):
        details = [{"id": "G", "title": "마술쇼", "genre": "서커스/마술", "venue": "우리금융아트홀",
                    "from": "2026-11-28", "to": "2026-11-28", "time_guide": "토요일(15:00)"},
                   {"id": "N", "venue": "기타", "from": "2026-11-28", "to": "2026-11-28", "time_guide": "토요일(18:00)"}]
        now = datetime(2026, 11, 25, 5, 30, tzinfo=KST)
        shows = forecast.build(details, {}, now, None)["shows"]
        self.assertTrue(all("genre" in s for s in shows))
        self.assertEqual([s["genre"] for s in shows], ["서커스/마술", None])   # 없으면 키는 두고 null

    def test_skip_no_show_day(self):
        details = [{"id": "W", "venue": "기타", "from": "2026-11-20", "to": "2026-12-31",
                    "time_guide": "토요일 ~ 일요일(15:00)"},
                   {"id": "U", "venue": "기타", "from": "2026-11-25", "to": "2026-11-25", "time_guide": "추후 공지"}]
        now = datetime(2026, 11, 25, 5, 30, tzinfo=KST)
        keys = [(s["date"], s["id"], s["start_time"]) for s in forecast.build(details, {}, now, None)["shows"]]
        # W는 14일 안의 토·일만, 해석 못 하는 U는 null로 남긴다
        self.assertEqual(keys, [("2026-11-25", "U", None), ("2026-11-28", "W", "15:00"), ("2026-11-29", "W", "15:00"),
                                ("2026-12-05", "W", "15:00"), ("2026-12-06", "W", "15:00")])


if __name__ == "__main__":
    unittest.main()
