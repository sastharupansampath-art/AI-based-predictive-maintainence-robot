def matches_station(x, y, clearance, station_face=0.89, tolerance=0.09):
    """Check the single straight lane in lab.sdf using simulated wheel feedback."""
    return (
        abs(y) < tolerance
        and clearance >= 0.35
        and abs(x + clearance - station_face) < tolerance
    )
