# coding=utf-8
"""Token 优化相关单元测试：AI 分析前去重、RSS 单源限流、翻译跳过目标语言。"""

import unittest
from datetime import datetime
from unittest.mock import MagicMock

from trendradar.ai.analyzer import AIAnalyzer
from trendradar.notification.dispatcher import NotificationDispatcher, _needs_translation


def _make_analyzer(**overrides) -> AIAnalyzer:
    """构造不依赖真实 API Key 的 AIAnalyzer 实例，用于测试 _prepare_news_content。"""
    analyzer = AIAnalyzer.__new__(AIAnalyzer)
    analyzer.max_news = overrides.get("max_news", 100)
    analyzer.max_rss_per_feed = overrides.get("max_rss_per_feed", 8)
    analyzer.dedup_enabled = overrides.get("dedup_enabled", True)
    analyzer.include_rss = overrides.get("include_rss", True)
    analyzer.include_web_search = overrides.get("include_web_search", False)
    analyzer.search_summary_max_chars = 300
    analyzer.include_rank_timeline = overrides.get("include_rank_timeline", False)
    analyzer.include_standalone = False
    analyzer.get_time_func = datetime.now
    return analyzer


class TestAIAnalyzerOptimization(unittest.TestCase):
    def test_dedup_merges_sources_and_reduces_count(self):
        analyzer = _make_analyzer(max_news=50, dedup_enabled=True)
        stats = [
            {
                "word": "北美",
                "titles": [
                    {
                        "title": "古巴宣布与美国断交，要求美外交人员立即撤离",
                        "source_name": "澎湃新闻",
                        "ranks": [2],
                        "first_time": "08:00",
                        "last_time": "08:00",
                        "count": 1,
                    },
                    {
                        "title": "古巴宣布与美国断交",
                        "source_name": "联合早报",
                        "ranks": [3],
                        "first_time": "08:00",
                        "last_time": "08:00",
                        "count": 1,
                    },
                    {
                        "title": "美国将中国晶片巨头长鑫科技移出涉军企业名单",
                        "source_name": "联合早报",
                        "ranks": [5],
                        "first_time": "08:00",
                        "last_time": "08:00",
                        "count": 1,
                    },
                ],
            }
        ]
        prepared = analyzer._prepare_news_content(stats)
        self.assertEqual(prepared.hotlist_total, 3)
        self.assertEqual(prepared.hotlist_analyzed, 2)
        self.assertIn("[澎湃新闻/联合早报] 古巴宣布与美国断交，要求美外交人员立即撤离", prepared.news_content)
        self.assertIn("**北美** (2条)", prepared.news_content)

    def test_rss_per_feed_cap_prevents_single_source_flood(self):
        analyzer = _make_analyzer(max_news=50, max_rss_per_feed=2, dedup_enabled=True)
        rss_stats = [
            {
                "word": "国际时政",
                "titles": [
                    {"title": "NYT Story Alpha about diplomatic summit in Europe", "source_name": "纽约时报国际", "time_display": "10:00"},
                    {"title": "NYT Story Beta about semiconductor export controls", "source_name": "纽约时报国际", "time_display": "10:05"},
                    {"title": "NYT Story Gamma about maritime trade routes in Asia", "source_name": "纽约时报国际", "time_display": "10:10"},
                    {"title": "BBC Story Delta about central bank inflation outlook", "source_name": "BBC World", "time_display": "10:15"},
                ],
            }
        ]
        prepared = analyzer._prepare_news_content([], rss_stats=rss_stats)
        self.assertEqual(prepared.rss_total, 4)
        self.assertEqual(prepared.rss_analyzed, 3)
        self.assertNotIn("NYT Story Gamma", prepared.rss_content)
        self.assertIn("BBC Story Delta", prepared.rss_content)

    def test_cross_dedup_between_hotlist_and_rss(self):
        analyzer = _make_analyzer(max_news=50, dedup_enabled=True)
        stats = [
            {
                "word": "AI",
                "titles": [
                    {
                        "title": "Show HN: Stem Fission, a new music source separation model",
                        "source_name": "Hacker News",
                        "ranks": [1],
                        "first_time": "08:00",
                        "last_time": "08:00",
                        "count": 1,
                    }
                ],
            }
        ]
        rss_stats = [
            {
                "word": "AI",
                "titles": [
                    {
                        "title": "Show HN: Stem Fission, a new music source separation model",
                        "source_name": "Hacker News RSS",
                        "time_display": "08:00",
                    }
                ],
            }
        ]
        prepared = analyzer._prepare_news_content(stats, rss_stats=rss_stats)
        self.assertEqual(prepared.hotlist_analyzed, 1)
        self.assertEqual(prepared.rss_analyzed, 0)
        self.assertIn("[Hacker News/Hacker News RSS]", prepared.news_content)
        self.assertEqual(prepared.rss_content, "")


class TestTranslationSkipOptimization(unittest.TestCase):
    def test_needs_translation_skips_chinese_and_repo_names(self):
        self.assertFalse(_needs_translation("12款国产Flash模型年终横评", "中文"))
        self.assertFalse(_needs_translation("OpenAI发布GPT-6.3新模型引发关注", "中文"))
        self.assertFalse(_needs_translation("NVIDIA / warp", "中文"))
        self.assertFalse(_needs_translation("Panniantong / Agent-Reach", "中文"))
        self.assertFalse(_needs_translation("   ", "中文"))

        self.assertTrue(_needs_translation("Show HN: Stem Fission, a new music separation model", "中文"))
        self.assertTrue(_needs_translation("Trump warns Cuba after US military strike", "中文"))
        # 目标语言为英文时不跳过中文标题
        self.assertTrue(_needs_translation("12款国产Flash模型年终横评", "English"))

    def test_dispatcher_only_sends_non_chinese_titles_to_translator(self):
        mock_translator = MagicMock()
        mock_translator.enabled = True
        mock_translator.target_language = "中文"
        mock_translator.scope = {"HOTLIST": True, "RSS": True, "STANDALONE": False}

        from trendradar.ai.translator import BatchTranslationResult, TranslationResult

        def fake_translate_batch(texts):
            return BatchTranslationResult(
                results=[
                    TranslationResult(original_text=t, translated_text=f"译:{t}", success=True)
                    for t in texts
                ],
                success_count=len(texts),
                fail_count=0,
                total_count=len(texts),
            )

        mock_translator.translate_batch.side_effect = fake_translate_batch

        dispatcher = NotificationDispatcher.__new__(NotificationDispatcher)
        dispatcher.translator = mock_translator
        dispatcher.config = {"AI_TRANSLATION": {"BATCH_SIZE": 100, "BATCH_INTERVAL": 0}, "DEBUG": False}

        report_data = {
            "stats": [
                {
                    "word": "科技",
                    "titles": [
                        {"title": "台积电被曝敲定2027年涨价方案"},
                        {"title": "NVIDIA / warp"},
                        {"title": "OpenAI unveils new safety case methodology"},
                    ],
                }
            ],
            "new_titles": [],
        }

        translated_rd, _, _, _ = dispatcher.translate_content(
            report_data=report_data,
            display_regions={"HOTLIST": True, "RSS": True, "STANDALONE": False},
        )

        # 仅应把 1 条英文标题发给 LLM
        mock_translator.translate_batch.assert_called_once_with(
            ["OpenAI unveils new safety case methodology"]
        )
        titles = [item["title"] for item in translated_rd["stats"][0]["titles"]]
        self.assertEqual(
            titles,
            [
                "台积电被曝敲定2027年涨价方案",
                "NVIDIA / warp",
                "译:OpenAI unveils new safety case methodology",
            ],
        )

    def test_translate_content_dedups_repeated_rss_titles(self):
        mock_translator = MagicMock()
        mock_translator.enabled = True
        mock_translator.target_language = "中文"
        mock_translator.scope = {"HOTLIST": False, "RSS": True, "STANDALONE": False}

        from trendradar.ai.translator import BatchTranslationResult, TranslationResult

        def fake_translate_batch(texts):
            return BatchTranslationResult(
                results=[
                    TranslationResult(original_text=t, translated_text=f"译:{t}", success=True)
                    for t in texts
                ],
                success_count=len(texts),
                fail_count=0,
                total_count=len(texts),
            )

        mock_translator.translate_batch.side_effect = fake_translate_batch

        dispatcher = NotificationDispatcher.__new__(NotificationDispatcher)
        dispatcher.translator = mock_translator
        dispatcher.config = {"AI_TRANSLATION": {"BATCH_SIZE": 30, "BATCH_INTERVAL": 0}, "DEBUG": False}

        rss_items = [
            {"word": "政治", "titles": [{"title": "Trump warns Cuba leaders"}]},
            {"word": "军事", "titles": [{"title": "Trump warns Cuba leaders"}, {"title": "Oil prices rise"}]},
        ]
        rss_new_items = [
            {"word": "政治", "titles": [{"title": "Trump warns Cuba leaders"}]},
        ]

        _, out_rss, out_new, _ = dispatcher.translate_content(
            report_data={"stats": [], "new_titles": []},
            rss_items=rss_items,
            rss_new_items=rss_new_items,
            display_regions={"HOTLIST": True, "RSS": True, "NEW_ITEMS": True, "STANDALONE": False},
        )

        # 重复标题只发给 AI 翻译一次
        mock_translator.translate_batch.assert_called_once_with(
            ["Trump warns Cuba leaders", "Oil prices rise"]
        )
        self.assertEqual(out_rss[0]["titles"][0]["title"], "译:Trump warns Cuba leaders")
        self.assertEqual(out_rss[1]["titles"][0]["title"], "译:Trump warns Cuba leaders")
        self.assertEqual(out_rss[1]["titles"][1]["title"], "译:Oil prices rise")
        self.assertEqual(out_new[0]["titles"][0]["title"], "译:Trump warns Cuba leaders")

    def test_translate_content_retries_failed_batch(self):
        mock_translator = MagicMock()
        mock_translator.enabled = True
        mock_translator.target_language = "中文"
        mock_translator.scope = {"HOTLIST": False, "RSS": True, "STANDALONE": False}

        from trendradar.ai.translator import BatchTranslationResult, TranslationResult

        calls = {"n": 0}

        def flaky_batch(texts):
            calls["n"] += 1
            if calls["n"] == 1:
                return BatchTranslationResult(
                    results=[TranslationResult(original_text=t, error="timeout") for t in texts],
                    success_count=0,
                    fail_count=len(texts),
                    total_count=len(texts),
                )
            return BatchTranslationResult(
                results=[
                    TranslationResult(original_text=t, translated_text=f"译:{t}", success=True)
                    for t in texts
                ],
                success_count=len(texts),
                fail_count=0,
                total_count=len(texts),
            )

        mock_translator.translate_batch.side_effect = flaky_batch

        dispatcher = NotificationDispatcher.__new__(NotificationDispatcher)
        dispatcher.translator = mock_translator
        dispatcher.config = {"AI_TRANSLATION": {"BATCH_SIZE": 30, "BATCH_INTERVAL": 0}, "DEBUG": False}

        rss_items = [{"word": "AI", "titles": [{"title": "DeepSeek releases new model"}]}]
        with unittest.mock.patch("trendradar.notification.dispatcher.time.sleep"):
            _, out_rss, _, _ = dispatcher.translate_content(
                report_data={"stats": [], "new_titles": []},
                rss_items=rss_items,
                display_regions={"RSS": True},
            )

        self.assertEqual(calls["n"], 2)
        self.assertEqual(out_rss[0]["titles"][0]["title"], "译:DeepSeek releases new model")

    def test_parse_batch_response_formats(self):
        from trendradar.ai.translator import AITranslator

        tr = AITranslator.__new__(AITranslator)
        resp = "**[1]** 第一条译文\n2. 第二条译文\n3) 第三条译文"
        parsed, count = tr._parse_batch_response(resp, 3)
        self.assertEqual(count, 3)
        self.assertEqual(parsed, ["第一条译文", "第二条译文", "第三条译文"])


if __name__ == "__main__":
    unittest.main()
