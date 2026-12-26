"""Which search results are worth reading, and which pages may not settle a price alone."""

import pytest

from relay_worker.pages import OLD, PLAIN, SPECIAL, page_rank, worth_reading


@pytest.mark.parametrize(
    "url,rank",
    [
        ("https://www.barnesfoundation.org/plan-your-visit", PLAIN),
        ("https://www.barnesfoundation.org/press/press-releases/free-arts-app", OLD),
        ("https://harvardartmuseums.org/index.php/about/press-media/new-chief", OLD),
        ("https://annex.exploratorium.edu/abnormal/tickets.html", OLD),
        ("https://whitney.org/www/2008biennial/www?section=visit", OLD),
        ("https://www.usa.gov/blog/2016/07/contact-center", OLD),
        ("https://www.cdph.ca.gov/rpho/all-jurisdiction-letters-notices/marks/", OLD),
        ("https://x.org/tickets/2026", PLAIN),
        ("https://x.org/tickets/2027", PLAIN),
        ("https://fi.edu/en/groups", SPECIAL),
        ("https://aqua.org/visit/Special-Offers", SPECIAL),
        ("https://x.org/impressionism", PLAIN),
        ("https://www.pressmuseum.org/visit", PLAIN),
        ("https://[bad", PLAIN),
    ],
)
def test_page_rank(url: str, rank: int) -> None:
    assert page_rank(url, 2026) == rank


def test_a_field_about_groups_is_answered_by_the_groups_page() -> None:
    assert page_rank("https://fi.edu/en/groups", 2026, "franklin_group_fee") == PLAIN


def test_each_page_once_documents_never_and_old_pages_last() -> None:
    urls = [
        "https://fi.edu/press/prices",
        "https://fi.edu/en/plan-your-visit",
        "http://www.fi.edu/en/plan-your-visit/#tickets",
        "https://fi.edu/en/plan-your-visit?msockid=0936&utm_source=x",
        "https://fi.edu/en/groups",
        "https://fi.edu/map.PDF",
        "https://fi.edu/en/hours",
    ]
    assert worth_reading(urls, 2026) == [
        "https://fi.edu/en/plan-your-visit",
        "https://fi.edu/en/hours",
        "https://fi.edu/en/groups",
        "https://fi.edu/press/prices",
    ]


def test_paths_that_differ_in_case_are_different_pages() -> None:
    urls = ["https://museum.example/visit", "https://Museum.example/Visit"]
    assert worth_reading(urls, 2026) == urls
