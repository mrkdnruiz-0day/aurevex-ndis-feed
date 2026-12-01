import unittest
from datetime import datetime, timezone

from collect import ListingParser, refresh


class CollectorTest(unittest.TestCase):
    def test_normalises_and_deduplicates_official_headlines(self):
        parser = ListingParser("NDIA")
        parser.feed(
            '<a href="/news/1234-provider-news">Provider news and guidance</a>'
            '<h3><a href="https://ndis.gov.au/news/1234-provider-news/?track=1">'
            'Updated provider guidance &amp; advice</a></h3>'
            '<h3><a href="https://www.ndis.gov.au.example/news/1234-fake">Ignore this headline</a></h3>'
        )
        self.assertEqual(parser.articles(), [{
            "title": "Updated provider guidance & advice",
            "url": "https://www.ndis.gov.au/news/1234-provider-news",
            "source": "NDIA",
        }])

    def test_extracts_commission_card_and_its_explicit_date(self):
        parser = ListingParser("NDIS Commission")
        parser.feed(
            '<a href="/about-us/news-and-events/newsletters-and-alerts"><h3>Newsletters and alerts</h3></a>'
            '<a href="/media-centre/provider-update"><h3>New provider safeguards announced</h3>'
            '<time datetime="2026-12-01">1 December 2026</time></a>'
        )
        self.assertEqual(len(parser.articles()), 1)
        self.assertEqual(parser.articles()[0]["publishedAt"], "2026-12-01")

    def test_outage_retains_only_the_affected_publishers_previous_snapshot(self):
        previous = [{
            "name": "NDIA", "successAt": "2026-11-30T08:17:00.000Z",
            "items": [{"title": "Previous NDIA announcement"}],
        }]

        def collect(source):
            if source == "NDIA":
                raise OSError("Test outage")
            return [{"title": "New Commission announcement"}]

        ndia, commission = refresh(previous, collect, lambda: datetime(2026, 12, 1, tzinfo=timezone.utc))["sources"]
        self.assertFalse(ndia["available"])
        self.assertEqual(ndia["items"], previous[0]["items"])
        self.assertEqual(ndia["successAt"], previous[0]["successAt"])
        self.assertTrue(commission["available"])
        self.assertEqual(commission["successAt"], commission["checkedAt"])


if __name__ == "__main__":
    unittest.main()
