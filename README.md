# Aurevex NDIS feed

This public repository collects headline metadata from [NDIA Latest news](https://www.ndis.gov.au/news/latest) and the [NDIS Quality and Safeguards Commission](https://www.ndiscommission.gov.au/about-us/news-and-events).

Clients can fetch the [version 1 JSON snapshot](https://raw.githubusercontent.com/mrkdnruiz-0day/aurevex-ndis-feed/main/feed/ndis-news.json) without authentication. Each publisher has up to 12 headlines with official URLs and publication dates when available. Each source includes its latest check, latest success, and availability. If a source fails, its previous articles and last successful timestamp are retained, and the workflow reports the failure after saving both source statuses.

GitHub Actions runs at 08:17 and 20:17 UTC, corresponding to evening and morning in Sydney. Use **Refresh official NDIS news** in Actions to run it manually on main. It uses GitHub's built-in repository token to commit the JSON snapshot.

Run collector tests with `python3 -B -m unittest discover -s tests`. To try a live refresh without changing the tracked snapshot, use `python3 -B collect.py /tmp/ndis-news.json`.
