"""Model training is intentionally paused in government-only mode.

The previous trainer generated synthetic station-level targets from
Open-Meteo regional estimates. Those are not KSPCB measurements and must
never be used to create artifacts presented as trained station models.

Training will be re-enabled only after a verified historical dataset
containing genuine observations from the 11 allowlisted KSPCB CAAQMS
stations has been added and a station-wise validation protocol is defined.
"""


def main():
    raise SystemExit(
        "Model training is disabled: the old pipeline used synthetic "
        "station targets. Supply verified historical KSPCB observations "
        "for the 11 approved stations before implementing training."
    )


if __name__ == "__main__":
    main()
