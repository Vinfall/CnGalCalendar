#!/usr/bin/env python3

# Documentation
# CnGal: https://api.cngal.org/swagger/index.html
# ical:  https://allenporter.github.io/ical/ical.html#quickstart
# Dateparser: https://dateparser.readthedocs.io/en/latest/settings.html#handling-incomplete-dates

# /// script
# requires-python = ">=3.12"
# dependencies = [
#   "certifi>=2026.11.20",
#   "dateparser>=1.5.1",
#   "ical>=14.3.1",
#   "requests>=2.34.2",
# ]
# ///

import csv
import json
import os
import re
import sys
from datetime import datetime, timedelta
from re import Match
from typing import TYPE_CHECKING, Any, Literal

import dateparser
import requests
from ical.calendar import Calendar
from ical.calendar_stream import IcsCalendarStream
from ical.event import Event

if TYPE_CHECKING:
    from ty_extensions._internal import Unknown

# Output files
_OUTPUT_FOLDER = "output/"
_CSV_FILE = "cngal-release.txt"
_JSON_FILE = "cngal-release.json"
_ICS_FILE = "cngal-calendar.ics"

# Date format
# Mid year
_MID_YEAR = "-09-15"
_YEAR_ONLY_REGEX = "^(\\d{4})$"
_YYYYMM_ONLY_REGEX = "^(\\d{4}-\\d{2})$"

_TO_REPLACE = (
    # Regular time string
    # Time span first
    ("q1-q2", "4月"),
    ("q2-q3", "7月"),
    ("q3-q4", "10月"),
    # Keyword second
    ("spring|春(季|节)?", "3月"),
    ("summer|夏(季)?", "6月"),
    ("fall|秋(季)?", "9月"),
    ("winter|冬(季)?", "12月"),
    ("q1(季度)?", "2月"),
    ("q2(季度)?", "5月"),
    ("q3(季度)?", "8月"),
    ("q4(季度)?", "11月"),
    # Alias third
    ("年第一季度", "年2月"),
    ("年第二季度", "年5月"),
    ("年第三季度", "年8月"),
    ("年第四季度", "年11月"),
    ("第一季度", "年2月"),  # 2026第三季度 -> 2026年8月
    ("第二季度", "年5月"),
    ("第三季度", "年8月"),
    ("第四季度", "年11月"),
    ("年初", "年1月"),
    ("年[底内末]", "年12月"),
    ("上旬", "10日"),
    ("中旬", "20日"),
    ("下旬", "28日"),
    ("月[底内末]", "月"),
    # Annotation last
    ("号", "日"),
    # ("年", "."),
    # ("月", "."),
    # ("日", "."),
    # Stop words
    ("已下架", ""),  # index/4722
    ("即将", ""),
    ("预[计定期]", ""),
    ("发[售布].*?$", ""),
    ("推出.*?$", ""),
    ("宣布.*?$", ""),
    ("[Ww]ishlist.*?$", ""),
    ("TB[AD]|tb[ad]", ""),
)
# Convert time string like `2024年8月` to partial/full YYYY-MM-DD
_TO_REPLACE_ISO = (
    (r"(\d+)年(\d{1,2})月(\d{1,2})日", r"\1-\2-\3"),  # 年月日
    (r"(\d+)年(\d{1,2})月", r"\1-\2"),  # 年月
    (r"(\d+)年", r"\1"),  # 年
)

# Exclude outdated ID, not meant to be misused as personal blocklist
_INDEX_FILTER: list[int] = [0]


# curl -X 'GET' 'https://api.cngal.org/api/home/ListUpcomingGames'  -H 'accept: application/json'
def get_list() -> list[dict[str, Any]]:
    api_url = "https://api.cngal.org"
    api_upcoming = "/api/home/ListUpcomingGames"
    headers: dict[str, str] = {"Content-Type": "application/json; charset=utf-8"}
    url = api_url + api_upcoming

    response = requests.get(url, headers=headers, timeout=30)

    if response.status_code == 200:
        print("Request successful")
        if response.text == "":
            print("Empty response")
            sys.exit()
        return response.json()
    else:
        print("Request failed")
        print(response)
        sys.exit()


# Process & Write results to JSON & CSV
def process_json(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    base_url = "https://www.cngal.org/"
    processed_results: list[dict[str, Any]] = []
    for result in results:
        # Extract index from url
        url = base_url + result["url"]
        index: str | Any | Literal[0] = (
            match.group(1) if (match := re.search(r"index/(\d+)", url)) else 0
        )

        # Skip deprecated index
        if int(index) in _INDEX_FILTER:
            continue

        # Build new json
        processed_result: dict[str, Any] = {
            "url": url,
            "index": index,
            "title": result["name"],
            "released": result["publishTime"],
            "raw_date": result["publishTime"],
            "intro": result["briefIntroduction"],
        }
        # strip space
        processed_result["released"] = re.sub(
            r"\s+",
            "",
            processed_result["released"],
        )
        # parse ambiguous date, e.g. `预计2024年发售`, `2022年底`
        for pair in _TO_REPLACE:
            processed_result["released"] = re.sub(
                pair[0], pair[1], processed_result["released"].lower()
            )
        for pair in _TO_REPLACE_ISO:
            processed_result["released"] = re.sub(
                pair[0], pair[1], processed_result["released"]
            )
        # Format date string to ISO date
        if processed_result["released"] != "":
            date_parts: list[str] = processed_result["released"].split("-")
            if len(date_parts) == 2:
                processed_result["released"] = f"{date_parts[0]}-{date_parts[1]:0>2}"
            elif len(date_parts) == 3:
                processed_result["released"] = (
                    f"{date_parts[0]}-{date_parts[1]:0>2}-{date_parts[2]:0>2}"
                )

        # Ignore release without valid date
        if processed_result["released"]:
            processed_results.append(processed_result)

    # Save raw results to JSON file
    with open(
        f"{_OUTPUT_FOLDER + _JSON_FILE}",
        "w",
        encoding="utf-8",
    ) as file:
        json.dump(processed_results, file, ensure_ascii=False, indent=2)

    # Save compact results to CSV file
    with open(
        _OUTPUT_FOLDER + _CSV_FILE, mode="w", newline="", encoding="utf-8"
    ) as csv_file:
        fields_to_save: list[str] = ["index", "title", "raw_date"]
        # Use semi-column separator to avoid mismatches
        writer: csv.DictWriter[str] = csv.DictWriter(
            csv_file, fieldnames=fields_to_save, delimiter=";"
        )

        writer.writeheader()
        for result in processed_results:
            # Compact fields
            selected_data: dict[str | Unknown, Any] = {
                field: result[field] for field in fields_to_save
            }
            writer.writerow(selected_data)

    return processed_results


# Function borrowed from SteamWishlistCalendar
# https://github.com/icue/SteamWishlistCalendar/blob/166cc44fec28b01771ac39def0a340940d2a5bf3/swc.py#L34-L52
def last_day_of_next_month(dt: datetime) -> datetime:
    """
    Return the datetime of the last day of the next month.

    Args:
    dt: A datetime.datetime object.

    Returns:
    A datetime.datetime object.

    """
    year = dt.year
    next_next_month = dt.month + 2
    if next_next_month > 12:
        next_next_month -= 12
        year = dt.year + 1

    # Subtract 1 day from the first day of the next next month, to get the last day of next month.
    return datetime(year, next_next_month, 1) - timedelta(days=1)  # noqa: DTZ001


# Make calendar
def make_calendar(processed_results: list[dict[str, Any]]) -> None:
    cal = Calendar(prodid="CnGalCalendar")
    now: datetime = datetime.now()  # noqa: DTZ005

    for result in processed_results:
        intro: str | None = result.get("intro")
        description_suffix: str = ""
        description: str = f"{result['url']}\n{intro}" if intro else result["url"]
        index: int = result["index"]
        title: str = result["title"]
        release_date: str | Any = result["released"]

        # Parse date to better fit into reality
        # Match release date like `2026`
        year_only_match: Match[str] | None = re.match(_YEAR_ONLY_REGEX, release_date)
        if year_only_match:
            year: str | Any = year_only_match.group(1)
            # If Sep 15 of this year passed, use the end of year
            mid_release_date = datetime.strptime(  # noqa: DTZ007
                year + _MID_YEAR, "%Y-%m-%d"
            ).date()
            release_date: str | Any = year + (
                _MID_YEAR if mid_release_date > now.date() else "-12-31"
            )
            description_suffix = f'\n发售日估算自 "{result["raw_date"]}"'
        # Complete remaining release date like `2026-04`
        yyyymm_only_match: Match[str] | None = re.match(
            _YYYYMM_ONLY_REGEX, release_date
        )
        if yyyymm_only_match:
            release_date = dateparser.parse(
                release_date,
                settings={
                    # Set time zone to UTC+8
                    "TIMEZONE": "Asia/Shanghai",
                    "PREFER_DAY_OF_MONTH": "last",
                    "PREFER_DATES_FROM": "future",
                },
            )
            while release_date.date() < now.date():
                # If the estimated release date has already passed,
                # pick the earliest upcoming last-of-a-month date
                release_date: datetime = last_day_of_next_month(release_date)
                # Only show estimation message in above cases
                description_suffix = f'\n发售日估算自 "{result["raw_date"]}"'

        # Ensure release_date is a datetime object
        if isinstance(release_date, str):
            release_date: datetime = datetime.strptime(release_date, "%Y-%m-%d")  # noqa: DTZ007

        event = Event(
            uid=index,
            summary=title,
            description=description + description_suffix,
            start=release_date,
            last_modified=now,
            dtstamp=now,
            categories=["cngal"],
        )
        cal.events.append(event)

    with open(_OUTPUT_FOLDER + _ICS_FILE, "w", encoding="utf-8") as f:
        f.write(IcsCalendarStream.calendar_to_ics(cal))


os.makedirs(_OUTPUT_FOLDER, exist_ok=True)
j: list[dict[str, Any]] = get_list()
events: list[dict[str, Any]] = process_json(j)
make_calendar(events)
