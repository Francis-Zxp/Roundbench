"""工作室窗外的轨道条件数据。所有 Open-Meteo 响应、超时和时钟推进均在本地模拟。"""
import io
import json
import os
from datetime import datetime, timedelta
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import council
import 设计预览 as preview

BUSAN = {'city': '부산', 'lat': 35.18, 'lon': 129.08}
SEOUL = {'city': '서울', 'lat': 37.57, 'lon': 126.98}


def response(payload):
    return io.BytesIO(json.dumps(payload, ensure_ascii=False).encode('utf-8'))


def forecast(code, temp=-2.5, day=0):
    return response({'current': {'weather_code': code, 'is_day': day, 'temperature_2m': temp}})


class WeatherTests(unittest.TestCase):
    def setUp(self):
        network = patch('urllib.request.urlopen')
        self.urlopen = network.start()
        self.addCleanup(network.stop)
        cache = patch.object(council, '_WEATHER_CACHE', {})
        cache.start()
        self.addCleanup(cache.stop)

    def assert_request(self, url, params):
        self.urlopen.assert_called_once()
        args, kwargs = self.urlopen.call_args
        request = args[0]
        parsed = urlsplit(request.full_url)
        self.assertEqual(parsed._replace(query='').geturl(), url)
        self.assertEqual(parse_qs(parsed.query), {k: [str(v)] for k, v in params.items()})
        self.assertEqual(request.get_header('User-agent'), 'WhiteHouse/4.2')
        self.assertIsNone(request.data)
        self.assertEqual(kwargs.get('timeout', args[1] if len(args) > 1 else None), 4)

    def test_wmo_codes(self):
        groups = {'clear': (0, 1), 'cloudy': (2, 3), 'fog': (45, 48),
                  'rain': (*range(51, 68), 80, 81, 82), 'snow': (*range(71, 78), 85, 86),
                  'thunder': (95, 96, 99), None: (-1, 50, 70, 100)}
        for kind, codes in groups.items():
            for code in codes:
                with self.subTest(code=code):
                    self.assertEqual(council.weather_kind(code), kind)

    def test_forecast_contract_and_request(self):
        self.urlopen.return_value = forecast(71)
        weather = council.get_weather(BUSAN)
        self.assertEqual(set(weather), {'kind', 'isDay', 'tempC', 'city', 'at'})
        self.assertEqual((weather['kind'], weather['tempC'], weather['city']), ('snow', -2.5, '부산'))
        self.assertIs(weather['isDay'], False)
        stamp = datetime.fromisoformat(weather['at'].replace('Z', '+00:00'))
        self.assertEqual(stamp.utcoffset(), timedelta(0))
        self.assert_request('https://api.open-meteo.com/v1/forecast',
                            {'latitude': 35.18, 'longitude': 129.08,
                             'current': 'weather_code,is_day,temperature_2m', 'timezone': 'auto'})

    def test_cache_hits_until_thirty_minutes(self):
        self.urlopen.side_effect = [forecast(95), forecast(0, 3.5, 1)]
        with patch('council.time.monotonic', return_value=100) as clock:
            first = council.get_weather(BUSAN)
            clock.return_value += 1799
            self.assertEqual(council.get_weather(BUSAN), first)
            self.urlopen.assert_called_once()
            clock.return_value += 1
            fresh = council.get_weather(BUSAN)
        self.assertEqual(self.urlopen.call_count, 2)
        self.assertEqual(fresh['kind'], 'clear')
        self.assertIs(fresh['isDay'], True)

    def test_timeout_falls_back_only_for_the_same_city(self):
        self.urlopen.side_effect = [forecast(45), TimeoutError(), TimeoutError()]
        with patch('council.time.monotonic', return_value=100) as clock:
            cached = council.get_weather(BUSAN)
            self.assertEqual(cached['kind'], 'fog')
            clock.return_value += 1801
            self.assertEqual(council.get_weather(BUSAN), cached)
            self.assertIsNone(council.get_weather(SEOUL))
        self.assertEqual(self.urlopen.call_count, 3)

    def test_missing_temperature_and_later_invalid_weather_code(self):
        self.urlopen.side_effect = [forecast(61, None, 1), forecast(None, 12, 1)]
        with patch('council.time.monotonic', return_value=100) as clock:
            rain = council.get_weather(BUSAN)
            self.assertEqual(rain['kind'], 'rain')
            self.assertIs(rain['isDay'], True)
            self.assertIsNone(rain['tempC'])
            self.assertIsNotNone(datetime.fromisoformat(rain['at'].replace('Z', '+00:00')).utcoffset())
            clock.return_value += 1801
            self.assertEqual(council.get_weather(BUSAN), rain)
        self.assertEqual(self.urlopen.call_count, 2)

    def test_empty_city_makes_no_requests(self):
        self.assertIsNone(council.geocode_city('  '))
        for location in (None, {}, {**BUSAN, 'city': ''}):
            with self.subTest(location=location):
                self.assertIsNone(council.get_weather(location))
        self.urlopen.assert_not_called()

    def test_save_city_geocodes_once_and_clear_is_offline(self):
        raw = {'_说明': '保留', 'panel': {'lang': 'ko'}}
        self.urlopen.return_value = response({'results': [{'name': '부산', 'latitude': 35.18, 'longitude': 129.08}]})
        with tempfile.TemporaryDirectory() as tmp, patch.object(council, 'CFG_PATH', os.path.join(tmp, 'config.json')):
            council.wjson(council.CFG_PATH, raw)
            self.assertEqual(council.save_weather_city('  Busan  ', 'ko'), '부산')
            saved = council.rjson_strict(council.CFG_PATH, 'config')
            self.assertEqual(saved, {'_说明': '保留', 'panel': {'lang': 'ko', 'weather': BUSAN}})
            self.assert_request('https://geocoding-api.open-meteo.com/v1/search',
                                {'name': 'Busan', 'count': 1, 'language': 'ko', 'format': 'json'})
            self.urlopen.reset_mock()
            self.assertEqual(council.save_weather_city('', 'ko'), '')
            self.assertIsNone(council.rjson_strict(council.CFG_PATH, 'config')['panel'].get('weather'))
        self.urlopen.assert_not_called()

    def test_geocoding_failure_preserves_saved_city(self):
        raw = {'panel': {'weather': BUSAN}}
        for result, code in [(response({}), 'city_not_found'), (TimeoutError(), 'geocoding_unavailable')]:
            with self.subTest(code=code), patch.object(council, 'rjson_strict', return_value=raw), \
                    patch.object(council, 'write_cfg') as write:
                self.urlopen.side_effect = [result]
                with self.assertRaises(council.WeatherCityError) as caught:
                    council.save_weather_city('Unknown city', 'en')
                self.assertEqual(caught.exception.code, code)
                write.assert_not_called()
                self.assertEqual(raw['panel']['weather'], BUSAN)

    def test_preview_reads_configured_city_and_refuses_save(self):
        handler = Mock(path='/api/weather')
        self.urlopen.return_value = forecast(81)
        with patch.object(preview, 'LIVE', Path('test-live')), patch.dict(os.environ, COUNCIL_PREVIEW_WEATHER=''), \
                patch.object(council, 'configured_weather', return_value=BUSAN) as read:
            preview.Preview.do_GET(handler)
            self.assertEqual(Path(read.call_args.args[0]), Path('test-live/config.json'))
            status, content_type, body = handler.send.call_args.args
            self.assertEqual(status, 200)
            self.assertIn('application/json', content_type)
            weather = json.loads(body)
            self.assertEqual((weather['city'], weather['kind']), ('부산', 'rain'))
            handler.path = '/api/weather/city'
            with patch.object(council, 'save_weather_city') as save:
                preview.Preview.do_POST(handler)
                self.assertEqual(handler.send.call_args.args[0], 403)
                save.assert_not_called()

    def test_preview_demo_weather_needs_no_city_or_network(self):
        with patch.object(council, 'configured_weather', return_value=None):
            for kind in ('clear', 'cloudy', 'rain', 'snow', 'fog', 'thunder'):
                with self.subTest(kind=kind), patch.dict(os.environ, COUNCIL_PREVIEW_WEATHER=kind):
                    weather = preview.preview_weather()
                    self.assertEqual(set(weather), {'kind', 'isDay', 'tempC', 'city', 'at'})
                    self.assertEqual(weather['kind'], kind)
            with patch.dict(os.environ, COUNCIL_PREVIEW_WEATHER=''):
                self.assertIsNone(preview.preview_weather())
        self.urlopen.assert_not_called()


if __name__ == '__main__':
    unittest.main()
