"""전체 파이프라인 테스트.  실행:  python3 -m unittest discover -s tests -v"""
from __future__ import annotations

import json
import tempfile
import threading
import time
import unittest
from pathlib import Path

from src import providers, runner
from src.config import ConfigError, load_config
from src.io_files import FileError, read_rows, write_rows
from src.providers import ProviderError
from src.runner import RateLimiter, extract_json, normalize_output, run_batch
from src.validate import validate

REPO = Path(__file__).resolve().parent.parent


def cfg():
    return load_config(REPO / "config.yaml")


class TestConfig(unittest.TestCase):
    def test_loads(self):
        c = cfg()
        self.assertEqual(c.provider, "mock")
        self.assertEqual(c.columns["raw_name"], "상품명")
        self.assertGreater(len(c.banned_phrases), 0)

    def test_missing_file(self):
        with self.assertRaises(ConfigError):
            load_config("없는설정.yaml")

    def test_bad_provider(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "c.yaml"
            p.write_text("provider: badname\ncolumns:\n  raw_name: 상품명\n", encoding="utf-8")
            with self.assertRaises(ConfigError) as cm:
                load_config(p)
            self.assertIn("badname", str(cm.exception))

    def test_missing_raw_name(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "c.yaml"
            p.write_text("provider: mock\ncolumns:\n  category: 카테고리\n", encoding="utf-8")
            with self.assertRaises(ConfigError):
                load_config(p)

    def test_api_key_error_mentions_env(self):
        c = cfg()
        c.provider = "gemini"
        import os
        saved = os.environ.pop("GEMINI_API_KEY", None)
        try:
            with self.assertRaises(ConfigError) as cm:
                c.api_key()
            self.assertIn("GEMINI_API_KEY", str(cm.exception))
        finally:
            if saved:
                os.environ["GEMINI_API_KEY"] = saved

    def test_pricing(self):
        c = cfg()
        c.pricing.input_per_1m_usd = 1.0
        c.pricing.output_per_1m_usd = 2.0
        self.assertTrue(c.pricing.enabled)
        self.assertAlmostEqual(c.pricing.cost_usd(1_000_000, 500_000), 2.0)


class TestFileIO(unittest.TestCase):
    def test_round_trip_csv_and_xlsx(self):
        hdr = ["상품명", "카테고리"]
        rows = [{"상품명": "머그컵", "카테고리": "주방"}, {"상품명": "의자", "카테고리": "가구"}]
        with tempfile.TemporaryDirectory() as d:
            for ext in (".csv", ".xlsx"):
                p = Path(d) / f"t{ext}"
                write_rows(p, hdr, rows)
                h, r = read_rows(p)
                self.assertEqual(h, hdr, ext)
                self.assertEqual(r, rows, ext)

    def test_cp949(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "k.csv"
            p.write_bytes("상품명,카테고리\n한글,주방\n".encode("cp949"))
            _, r = read_rows(p)
            self.assertEqual(r[0]["상품명"], "한글")

    def test_blank_rows_skipped_in_xlsx(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "t.xlsx"
            write_rows(p, ["상품명"], [{"상품명": "가"}, {"상품명": ""}, {"상품명": "나"}])
            _, r = read_rows(p)
            self.assertEqual([x["상품명"] for x in r], ["가", "나"])

    def test_unsupported_and_missing(self):
        with self.assertRaises(FileError):
            read_rows("없는파일.csv")
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.pdf"
            p.write_text("x")
            with self.assertRaises(FileError):
                read_rows(p)

    def test_header_only_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "h.csv"
            p.write_text("상품명,카테고리\n", encoding="utf-8")
            with self.assertRaises(FileError):
                read_rows(p)

    def test_creates_parent_dir(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "깊은" / "폴더" / "r.csv"
            write_rows(p, ["상품명"], [{"상품명": "가"}])
            self.assertTrue(p.exists())


class TestJSONExtraction(unittest.TestCase):
    def test_plain(self):
        n, d, t = normalize_output(extract_json('{"product_name":"가","description":"나","tags":["다"]}'))
        self.assertEqual((n, d, t), ("가", "나", ["다"]))

    def test_code_fence(self):
        raw = '```json\n{"product_name":"가","description":"나","tags":["다"]}\n```'
        self.assertEqual(normalize_output(extract_json(raw))[0], "가")

    def test_prose_wrapper(self):
        raw = '네, 만들었습니다:\n{"product_name":"가","description":"나","tags":["다"]}\n감사합니다'
        self.assertEqual(normalize_output(extract_json(raw))[0], "가")

    def test_korean_keys_and_hash_tags(self):
        raw = '{"상품명":"가","상세설명":"나","태그":["#다"," 라 "]}'
        self.assertEqual(normalize_output(extract_json(raw))[2], ["다", "라"])

    def test_tags_as_string(self):
        raw = '{"product_name":"가","description":"나","tags":"다, 라\\n마"}'
        self.assertEqual(normalize_output(extract_json(raw))[2], ["다", "라", "마"])

    def test_empty_and_garbage(self):
        for bad in ("", "   ", "그냥 글입니다", "[1,2,3]"):
            with self.assertRaises(ValueError):
                extract_json(bad)


class TestValidate(unittest.TestCase):
    def setUp(self):
        self.c = cfg()
        self.tags = [f"태그{i}" for i in range(10)]
        self.desc = "가" * 400

    def test_clean_passes(self):
        self.assertEqual(validate(self.c, "스테인리스 텀블러 500ml 블랙", self.desc, self.tags), [])

    def test_length(self):
        w = validate(self.c, "가 " * 40, self.desc, self.tags)
        self.assertTrue(any("권장" in x or "상한" in x for x in w))

    def test_banned(self):
        w = validate(self.c, "최저가 텀블러 블랙", self.desc, self.tags)
        self.assertTrue(any("금지어" in x for x in w))

    def test_special_chars(self):
        w = validate(self.c, "텀블러 ★ 블랙", self.desc, self.tags)
        self.assertTrue(any("특수문자" in x for x in w))

    def test_allowed_special_chars_pass(self):
        self.assertEqual(validate(self.c, "텀블러 (500ml) 2개+1", self.desc, self.tags), [])

    def test_duplicate_word(self):
        w = validate(self.c, "텀블러 보온 텀블러 블랙", self.desc, self.tags)
        self.assertTrue(any("중복" in x for x in w))

    def test_no_spacing(self):
        w = validate(self.c, "스테인리스텀블러보온병블랙500", self.desc, self.tags)
        self.assertTrue(any("띄어쓰기" in x for x in w))

    def test_bullet_hyphen_is_ok(self):
        d = "설명입니다\n- 항목1\n- 항목2\n" + "가" * 350
        self.assertEqual(validate(self.c, "텀블러 블랙 500ml", d, self.tags), [])

    def test_real_markdown_flagged(self):
        d = "## 제목\n**굵게**\n" + "가" * 350
        w = validate(self.c, "텀블러 블랙 500ml", d, self.tags)
        self.assertTrue(any("마크다운" in x for x in w))

    def test_html_flagged(self):
        w = validate(self.c, "텀블러 블랙 500ml", "<b>굵게</b>" + "가" * 350, self.tags)
        self.assertTrue(any("HTML" in x for x in w))

    def test_tag_count_and_dupes(self):
        w = validate(self.c, "텀블러 블랙 500ml", self.desc, ["가", "가"])
        self.assertTrue(any("개" in x for x in w))
        self.assertTrue(any("중복" in x for x in w))

    def test_empty_all(self):
        w = validate(self.c, "", "", [])
        self.assertEqual(len(w), 3)


class TestRateLimiter(unittest.TestCase):
    def test_fast_when_under_limit(self):
        rl = RateLimiter(60)
        t = time.monotonic()
        for _ in range(10):
            rl.acquire()
        self.assertLess(time.monotonic() - t, 0.5)

    def test_thread_safe_count(self):
        rl = RateLimiter(1000)
        def go():
            for _ in range(50):
                rl.acquire()
        ts = [threading.Thread(target=go) for _ in range(4)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertEqual(len(rl._hits), 200)


class TestRunBatch(unittest.TestCase):
    def setUp(self):
        self.c = cfg()
        self.items = [{"raw_name": f"상품{i}", "category": "주방"} for i in range(4)]
        self._orig = providers.CALLERS.copy()

    def tearDown(self):
        providers.CALLERS.clear()
        providers.CALLERS.update(self._orig)

    def _run(self, d):
        return run_batch(self.c, self.items, "", Path(d) / "ck.jsonl", log=lambda m: None)

    def test_mock_all_succeed(self):
        with tempfile.TemporaryDirectory() as d:
            recs, st = self._run(d)
        self.assertEqual(len(recs), 4)
        self.assertEqual(st.failed, 0)
        self.assertTrue(all(r["상태"] == "성공" for r in recs))
        self.assertGreater(st.out_tokens, 0)

    def test_order_preserved(self):
        with tempfile.TemporaryDirectory() as d:
            recs, _ = self._run(d)
        self.assertEqual([r["_index"] for r in sorted(recs, key=lambda x: x["_index"])], [0, 1, 2, 3])

    def test_retry_then_succeed(self):
        calls = {"n": 0}
        real = providers.call_mock

        def flaky(model, key, system, user):
            calls["n"] += 1
            if calls["n"] <= 2:
                raise ProviderError("일시적 429", retryable=True, status=429)
            return real(model, key, system, user)

        providers.CALLERS["mock"] = flaky
        self.c.rate_limit.workers = 1
        self.c.rate_limit.max_retries = 5
        with tempfile.TemporaryDirectory() as d:
            recs, st = self._run(d)
        self.assertEqual(st.failed, 0)
        self.assertGreater(calls["n"], 4)

    def test_non_retryable_fails_fast(self):
        calls = {"n": 0}

        def dead(model, key, system, user):
            calls["n"] += 1
            raise ProviderError("키 오류", retryable=False, status=401)

        providers.CALLERS["mock"] = dead
        with tempfile.TemporaryDirectory() as d:
            recs, st = self._run(d)
        self.assertEqual(st.failed, 4)
        self.assertEqual(calls["n"], 4)          # 재시도 없이 1회씩
        self.assertTrue(all(r["상태"] == "실패" for r in recs))
        self.assertTrue(all("키 오류" in r["오류"] for r in recs))

    def test_checkpoint_resume_skips_work(self):
        with tempfile.TemporaryDirectory() as d:
            ck = Path(d) / "ck.jsonl"
            run_batch(self.c, self.items, "", ck, log=lambda m: None)
            calls = {"n": 0}

            def counting(model, key, system, user):
                calls["n"] += 1
                return providers.call_mock(model, key, system, user)

            providers.CALLERS["mock"] = counting
            recs, st = run_batch(self.c, self.items, "", ck, log=lambda m: None)
        self.assertEqual(calls["n"], 0)          # API 재호출 없음
        self.assertEqual(st.skipped, 4)
        self.assertEqual(len(recs), 4)

    def test_checkpoint_invalidated_when_input_changes(self):
        with tempfile.TemporaryDirectory() as d:
            ck = Path(d) / "ck.jsonl"
            run_batch(self.c, self.items, "", ck, log=lambda m: None)
            changed = [dict(i) for i in self.items]
            changed[0]["raw_name"] = "완전히 다른 상품"
            _, st = run_batch(self.c, changed, "", ck, log=lambda m: None)
        self.assertEqual(st.skipped, 3)          # 1건은 다시 생성

    def test_corrupt_checkpoint_line_ignored(self):
        with tempfile.TemporaryDirectory() as d:
            ck = Path(d) / "ck.jsonl"
            ck.write_text("깨진 줄\n{not json\n", encoding="utf-8")
            recs, st = run_batch(self.c, self.items, "", ck, log=lambda m: None)
        self.assertEqual(st.failed, 0)
        self.assertEqual(len(recs), 4)

    def test_bad_json_response_recorded_as_failure(self):
        def junk(model, key, system, user):
            return providers.Result(text="JSON 아님", in_tokens=1, out_tokens=1)

        providers.CALLERS["mock"] = junk
        self.c.rate_limit.max_retries = 2
        with tempfile.TemporaryDirectory() as d:
            recs, st = self._run(d)
        self.assertEqual(st.failed, 4)
        self.assertTrue(all("JSON" in r["오류"] or "해석" in r["오류"] for r in recs))


class TestProviderErrors(unittest.TestCase):
    def test_status_classification(self):
        class R:
            def __init__(self, sc):
                self.status_code = sc
                self.text = "본문"

        for sc, retryable in ((429, True), (500, True), (503, True), (401, False), (404, False), (400, False)):
            with self.assertRaises(ProviderError) as cm:
                providers._check(R(sc), "test")
            self.assertEqual(cm.exception.retryable, retryable, f"status={sc}")

    def test_unknown_provider(self):
        with self.assertRaises(ProviderError):
            providers.generate("없는공급자", "m", "k", "s", "u")

    def test_mock_output_is_valid_json_and_passes_validation(self):
        from src.prompts import SYSTEM_PROMPT, build_user_prompt
        c = cfg()
        item = {"raw_name": "스테인리스 텀블러", "category": "주방용품 > 컵/텀블러", "brand": "데일리웨어"}
        res = providers.call_mock("mock", "", SYSTEM_PROMPT, build_user_prompt(c, item))
        obj = json.loads(res.text)
        n, d, t = normalize_output(obj)
        self.assertEqual(validate(c, n, d, t), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
