"""Only licences that allow commercial use may enter the library."""
from app.knowledge import licences


def test_commercial_use_licences_are_allowed_and_nc_nd_are_refused():
    assert licences.is_allowed("cc-by-4.0") and licences.is_allowed("cc0") and licences.is_allowed("public-domain")
    assert not licences.is_allowed("cc-by-nc-sa") and not licences.is_allowed("cc-by-nd")
    assert "تجاري" in licences.refusal("cc-by-nc")


def test_share_alike_is_flagged_so_the_credit_line_says_so():
    assert licences.needs_share_alike("cc-by-sa-4.0") and not licences.needs_share_alike("cc-by-4.0")
    line = licences.credit_line(title="كتاب", authors="مؤلف", publisher="ناشر", year=2024, licence="cc-by-sa-4.0", url="https://x.org")
    assert "المشاركة بالمثل" in line and "https://x.org" in line and "2024" in line
