"""Public observations only. No ticker requests, keys or portfolio details."""
import csv
from datetime import date, datetime
import io
import json
from math import isfinite
from xml.etree import ElementTree

import httpx

CBOE = ("VXN","VIX","VVIX","VIX9D","VIX3M","SKEW")
BLS = {"CPI": "CUUR0000SA0", "Unemployment": "LNS14000000",
       "Payrolls": "CES0000000001", "PPI": "WPUFD4", "Openings": "JTS000000000000000JOL"}


def urls(end):
    sources = {s:f"https://cdn-api.cboe.com/api/global/us_indices/daily_prices/{s}_History.csv"
               for s in CBOE}
    for year in (end.year-1,end.year):
        sources[f"Treasury {year}"] = (
            "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
            f"pages/xml?data=daily_treasury_yield_curve&field_tdr_date_value={year}")
    for name,code in BLS.items():
        sources[name] = "https://api.bls.gov/publicAPI/v1/timeseries/data/"+code
    return sources


def parse(name, raw, start, end):
    result = {}
    def put(key, day, value):
        if start <= day <= end and value not in (None,"","-","."):
            number = float(value)
            if not isfinite(number) or (key in CBOE and number<=0):
                raise ValueError("Bad observation")
            if (key,str(day)) in result:
                raise ValueError("Duplicate observation")
            result[key,str(day)] = number

    if name in CBOE:
        for row in csv.DictReader(io.StringIO(raw)):
            put(name,datetime.strptime(row["DATE"],"%m/%d/%Y").date(),row.get("CLOSE",row.get(name)))
    elif name in BLS:
        obj = json.loads(raw)
        series, = obj["Results"]["series"]
        if obj["status"]!="REQUEST_SUCCEEDED" or series["seriesID"]!=BLS[name]:
            raise ValueError("Invalid series")
        for row in series["data"]:
            if row["period"] in {f"M{n:02}" for n in range(1,13)}:
                put(name,date(int(row["year"]),int(row["period"][1:]),1),row["value"])
    elif name.startswith("Treasury "):
        if "<!" in raw:
            raise ValueError("Unexpected XML declarations")
        for item in ElementTree.fromstring(raw).findall(".//{*}properties"):
            day = date.fromisoformat(item.findtext("{*}NEW_DATE")[:10])
            if str(day.year)!=name.split()[1]:
                raise ValueError("Wrong curve year")
            for years in (2,5,10,30):
                put(f"{years}Y",day,item.findtext(f"{{*}}BC_{years}YEAR"))
    if not result:
        raise ValueError("No observations")
    return result


def fetch(name,start,end):
    with httpx.stream("GET",urls(end)[name],timeout=10,trust_env=False,
                      headers={"User-Agent":"PXMX-T research/1.0"}) as response:
        response.raise_for_status()
        raw = bytearray()
        for chunk in response.iter_bytes():
            raw.extend(chunk)
            if len(raw)>4_000_000:
                raise ValueError("Size limit")
    return parse(name,raw.decode("utf-8-sig"),start,end)
