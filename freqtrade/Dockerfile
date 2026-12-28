FROM freqtradeorg/freqtrade:2026.11

# Freqtrade keeps PostgreSQL drivers optional. Install the supported psycopg v3
# driver in the image so trade state can persist in the existing Neon database.
USER ftuser
RUN pip install --user --no-cache-dir "psycopg[binary]"
