"""The title a student sees comes from the file name, minus the download counter a browser adds."""
from __future__ import annotations

from app.api.student import derived_title


def test_a_download_counter_is_stripped():
    assert derived_title("17-same-style-5.txt") == "same-style-5"
    assert derived_title("4-walkthrough-lecture.pdf") == "walkthrough-lecture"
    assert derived_title("12_محاضرة القلب.docx") == "محاضرة القلب"


def test_a_normal_name_is_left_exactly_as_it_is():
    assert derived_title("same-style-5.txt") == "same-style-5"
    assert derived_title("محاضرة فسيولوجي - القلب.pdf") == "محاضرة فسيولوجي - القلب"
    assert derived_title("2024-lecture.pdf") == "2024-lecture"      # a year is not a download counter


def test_a_name_that_is_only_a_counter_keeps_something_readable():
    assert derived_title("17-.txt") == "محاضرة"
    assert derived_title("") == "محاضرة"
