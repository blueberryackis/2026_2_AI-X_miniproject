from last_train_routing import load_schedule

df = load_schedule(2)

train = df[
    (df["request_day_type"] == "1")
    & (df["TRAIN_NO"] == "2492")
].sort_values("event_seq")

print(
    train[[
        "event_seq",
        "graph_station_name",
        "ARRIVETIME",
        "LEFTTIME",
        "INOUT_TAG",
        "SUBWAYSNAME",
        "SUBWAYENAME"
    ]].to_string(index=False)
)