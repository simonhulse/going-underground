from enum import Enum
from importlib.resources import files
import time
from typing import cast

from google.transit.gtfs_realtime_pb2 import FeedMessage
import pandas as pd
import requests


_CACHED_STOPS_DF: pd.DataFrame | None = None
_CACHED_ROUTES_DF: pd.DataFrame | None = None


class Direction(Enum):

    NORTH = "N"
    SOUTH = "S"


def get_stops() -> pd.DataFrame:
    global _CACHED_STOPS_DF
    if _CACHED_STOPS_DF is None:
        t = files("underground.nyc.data").joinpath("stops.csv")
        with t.open("r", encoding="utf-8") as fh:
            _CACHED_STOPS_DF = pd.read_csv(fh)
    return _CACHED_STOPS_DF


def get_routes() -> pd.DataFrame:
    global _CACHED_ROUTES_DF
    if _CACHED_ROUTES_DF is None:
        t = files("underground.nyc.data").joinpath("routes.csv")
        with t.open("r", encoding="utf-8") as fh:
            _CACHED_ROUTES_DF = pd.read_csv(fh)
    return _CACHED_ROUTES_DF


def get_route_status(route_ids: list[str] | None) -> pd.DataFrame:
    routes = get_routes()
    if route_ids is None:
        route_ids = cast(list[str], routes["route_id"].to_list())
    endpoints = set(routes[routes["route_id"].isin(route_ids)]["endpoint"])

    data = {
        "trip_id": [],
        "route_id": [],
        "stop_id": [],
        "time_to_station": [],
    }

    for endpoint in endpoints:
        response = requests.get(endpoint)
        if response.status_code != 200:
            raise RuntimeError("API request returned a non-200 status code.")
        feed = FeedMessage()
        feed.ParseFromString(response.content)
        for entity in feed.entity:
            if not entity.HasField("trip_update"):
                continue
            trip_update = entity.trip_update
            trip = trip_update.trip
            if trip.route_id not in route_ids:
                continue
            for stop in trip_update.stop_time_update:
                now = time.time()
                data["trip_id"].append(trip.trip_id)
                data["route_id"].append(trip.route_id)
                data["stop_id"].append(stop.stop_id)
                data["time_to_station"].append(int(round(stop.arrival.time - now)))

    return pd.DataFrame(data)


def get_arrivals(stop_id: str, line_ids: list[str] | None) -> pd.DataFrame:
    route_status = get_route_status(line_ids)
    stops = get_stops()[["stop_id", "stop_name"]]
    route_status = route_status.merge(stops, how="inner", on="stop_id")
    termini = route_status.groupby("trip_id")[["trip_id", "stop_id"]].last().merge(stops, how="inner", on="stop_id")
    termini = termini.rename(columns={"stop_id": "destination_id", "stop_name": "destination_name"})
    route_status = route_status.merge(termini, how="inner", on="trip_id")
    route_status = cast(
        pd.DataFrame,
        route_status[
            (route_status["stop_id"].isin([f"{stop_id}N", f"{stop_id}S"])) &
            (route_status["time_to_station"] >= 0)
        ]
    )
    route_status = route_status.sort_values(["route_id", "stop_id", "time_to_station"])
    return route_status


def main():
    pd.set_option("display.max_rows", 50)
    pd.set_option("display.max_columns", None)
    pd.set_option("display.max_colwidth", None)
    stop_id = "127"
    route_ids = ["3"]
    arrivals = get_arrivals(stop_id, route_ids)
    print(arrivals)
