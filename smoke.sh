#!/bin/sh
# Run from repository root. Keep provider files temporary.
set -eu
dir=$(mktemp -d)
trap 'rm -rf "$dir"' EXIT
for pair in BTCUSDT TAOUSDT ZECUSDT; do
    for day in 2024-12-31 2025-01-01; do
        archive="$pair-1m-$day.zip"
        for file in "$archive.CHECKSUM" "$archive"; do
            curl -fsS --retry 2 --max-time 30 --max-filesize 8000000 \
                "https://data.binance.vision/data/spot/daily/klines/$pair/1m/$file" \
                -o "$dir/$file"
        done
        python3 audit.py "$dir/$archive"
    done
done
